"""离线复算参考方案和小棋盘，不依赖游戏进度或实际库存。"""

import unittest
from collections import Counter
from dataclasses import replace
from threading import Event

from craft.model import (
    BOARDS,
    TASKS,
    cells,
    evaluate,
    index,
    infusion_level,
    levels,
    passes,
    required_infusion,
    route,
    shortage,
)
from craft.planning import materials
from craft.solver import Request, efficiency, estimated_values, orphan_count, solve
from craft.stock import Stock


class SolverTests(unittest.TestCase):
    def check_solutions(self, request, result):
        self.assertTrue(result.plans, result.note)
        i = index(request.key)
        role = BOARDS[i]["role"]
        seen = set()
        for plan in result.plans:
            self.assertEqual(plan[: len(request.fixed)], request.fixed)
            self.assertNotIn(tuple(sorted(plan)), seen)
            seen.add(tuple(sorted(plan)))
            need = Counter(k for k, _, _ in plan)
            if request.counts is not None:
                self.assertFalse(need - Counter(request.counts))
            if not request.rare:
                self.assertTrue(all(int(k[1:]) < 7 for k in need))
            self.assertLessEqual(
                required_infusion(role, plan), infusion_level(role, request.done)
            )
            self.assertFalse(any(cells(m) & request.hidden for m in plan))
            self.assertEqual(orphan_count(i, plan, request.hidden), 0)
            stats, req, _ = evaluate(i, plan)
            self.assertFalse(any(shortage(req, levels(i, request.done))))
            self.assertGreater(min(stats["atk"], stats["def"]), 0)
            if request.goal == "mastery":
                self.assertTrue(passes(request.key, stats))

    def test_reference_route_with_exact_stock_and_skills_before_reward(self):
        done = set()
        for key in route():
            with self.subTest(key=key):
                request = Request(key, done=frozenset(done), counts=materials([key]))
                result = solve(request, seconds=0)
                self.check_solutions(request, result)
                self.assertIn(tuple(map(tuple, TASKS[key]["plan"])), result.plans)
            done.add(key)
        self.assertEqual(done, set(TASKS))
        self.assertEqual(len(done), 85)

    def test_search_replaces_unavailable_shape_without_moving_fixed_pieces(self):
        # 参考方案用红 2 覆盖 (0, 2) 和 (1, 1)。只开放前一格，改用红 1。
        fixed = (("r6", -1, 1), ("r3", 1, 0))
        stock = Counter(r1=1, r3=1, r6=1)
        request = Request(
            "0.1",
            done=frozenset(),
            counts=stock.copy(),
            fixed=fixed,
            hidden=frozenset({(1, 1)}),
            rare=False,
        )
        self.assertFalse(solve(request, seconds=0).plans)
        result = solve(request, seconds=2)
        self.check_solutions(request, result)
        self.assertIn((*fixed, ("r1", 0, 2)), result.plans)
        self.assertEqual(request.counts, stock)

    def test_search_on_only_one_known_tile_for_balance(self):
        # 中心单格有攻防，能制成，但达不到精通要求。
        hidden = frozenset((q, r) for q, r, _ in BOARDS[22]["map"] if (q, r) != (0, 0))
        request = Request("22.1", goal="balance", counts={"y1": 1}, hidden=hidden)
        self.assertFalse(solve(request, seconds=0).plans)
        result = solve(request, seconds=2)
        self.check_solutions(request, result)
        self.assertEqual(result.plans, ((("y1", 0, 0),),))
        self.assertFalse(passes(request.key, evaluate(22, result.plans[0])[0]))

    def test_excluded_shapes_do_not_return_from_seeds_or_search(self):
        req = Request(
            "0.1",
            counts={"r1": 1, "r2": 1, "r3": 1, "r6": 1},
            done=frozenset(),
            excluded=frozenset({"r2"}),
            fixed=(("r6", -1, 1), ("r3", 1, 0)),
        )
        self.assertFalse(solve(req, seconds=0).plans)
        result = solve(req, seconds=2)
        self.check_solutions(req, result)
        self.assertTrue(all(m[0] != "r2" for p in result.plans for m in p))

    def test_bridge_may_cross_empty_color_cells(self):
        req = Request(
            "0.1",
            goal="attack",
            done=frozenset({"0.1"}),
            counts={"r1": 1, "p1": 3},
            fixed=(("r1", 0, -7), ("p1", 0, -6), ("p1", 1, -5)),
        )
        result = solve(req, seconds=2)
        self.check_solutions(req, result)
        self.assertIn(("p1", 0, -5), result.plans[0])

    def test_estimates_match_crafting_screens(self):
        for atk, defense, avg, bad, pair in [
            (1000, 2400, 945 / 6, 0, (1576, 3781)),
            (2700, 0, 808.5, 0, (21830, 0)),
            (1100, 3300, 1289 / 8, 0, (1773, 5318)),
            (3800, 1000, 1171 / 11, 1, (3596, 947)),
            (400, 2000, 1422 / 8, 2, (396, 1976)),
            (9000, 9000, 999, 3, (0, 0)),
        ]:
            self.assertEqual(
                estimated_values({"atk": atk, "def": defense}, avg, bad), pair
            )

    def test_partial_reference_is_completed_once_and_in_order(self):
        plan = tuple(map(tuple, TASKS["0.1"]["plan"]))
        fixed = (plan[2], plan[0])
        request = Request("0.1", fixed=fixed, counts=materials(["0.1"]))
        result = solve(request, seconds=0)
        self.assertIn((*fixed, plan[1]), result.plans)
        self.assertFalse(
            solve(replace(request, hidden=frozenset({(-2, 2)})), seconds=0).plans
        )
        self.assertFalse(
            solve(replace(request, fixed=(plan[0], plan[0])), seconds=0).plans
        )

    def test_shape_count_and_mastery_maximum(self):
        request = Request("8.1", counts={"y5": 1, "y1": 20})
        self.assertFalse(solve(request, seconds=0).plans)
        exact = replace(request, counts={"y5": 2})
        self.check_solutions(exact, solve(exact, seconds=0))
        fixed = (*map(tuple, TASKS["8.1"]["plan"]), ("y1", 0, 0))
        over = replace(request, fixed=fixed, counts={"y5": 2, "y1": 1})
        self.assertFalse(solve(over, seconds=0).plans)
        self.assertIn(fixed, solve(replace(over, goal="attack"), seconds=0).plans)

    def test_capacity_and_role_specific_infusion(self):
        for key, locked, unlock in [
            ("0.2", frozenset(), "0.1"),
            ("13.1", frozenset({"7.1"}), "10.1"),
            ("41.1", frozenset(TASKS) - {"41.1", "39.3"}, "39.3"),
        ]:
            with self.subTest(key=key):
                req = Request(key, done=locked, counts=materials([key]))
                self.assertFalse(solve(req, seconds=0).plans)
                unlocked = replace(req, done=locked | {unlock})
                self.check_solutions(unlocked, solve(unlocked, seconds=0))
        self.assertFalse(solve(Request("41.1", rare=False), seconds=0).plans)

    def test_combat_objectives_rank_recomputed_stats(self):
        for goal in ("attack", "defense", "balance"):
            with self.subTest(goal=goal):
                request = Request("10.1", goal=goal)
                result = solve(request, seconds=0)
                self.check_solutions(request, result)
                values = []
                for plan in result.plans:
                    stats = evaluate(10, plan)[0]
                    a, d = stats["atk"], stats["def"]
                    values.append(
                        {"attack": a, "defense": d, "balance": min(a, d)}[goal]
                    )
                self.assertGreater(len(set(values)), 1)
                self.assertEqual(values, sorted(values, reverse=True))

    def test_cancel_discards_even_available_reference_solutions(self):
        stop = Event()
        stop.set()
        result = solve(Request("0.1"), stop=stop)
        self.assertFalse(result.plans)
        self.assertIn("停止", result.note)

    def test_orphans_are_disconnected_groups_not_individual_tiles(self):
        outside = [("r1", 3, 0), ("r1", 4, 0), ("r1", -3, 0)]
        self.assertEqual(orphan_count(0, outside), 2)
        joined = [*outside, ("r1", 2, 0)]
        self.assertEqual(orphan_count(0, joined), 1)
        self.assertEqual(orphan_count(0, joined, {(2, 0)}), 2)

    def test_efficiency_consumes_stacks_by_shape_and_direction(self):
        stock = Stock(
            (("r1", 900, 2, False), ("b1", 300, 1, False), ("r1", 100, 1, False))
        )
        plan = [("r1", 0, 0), ("r1", 1, 0), ("b1", 2, 0)]
        self.assertAlmostEqual(efficiency(stock, plan), (100 + 900 + 300) / 3)
        self.assertEqual(efficiency(stock, plan, high=True), 700)
        self.assertIsNone(efficiency(stock, [*plan, ("b1", 3, 0)]))
        self.assertIsNone(efficiency(None, plan))
        self.assertIsNone(efficiency(stock, []))
