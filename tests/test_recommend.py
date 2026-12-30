import unittest
from collections import Counter
from dataclasses import FrozenInstanceError, fields

from craft.model import BOARDS, TASKS, cells, index, skills_ready
from craft.planning import materials
from craft.recommend import Recommendation, recommend


def occupied(key):
    return {p for move in TASKS[key]["plan"] for p in cells(move)}


class RecommendTests(unittest.TestCase):
    def setUp(self):
        self.clear = {i: frozenset() for i in range(len(BOARDS))}
        self.stock = materials(TASKS)

    def test_graduation_unlocked_by_hero_even_on_graduation_board(self):
        done = set(TASKS) - {"39.3", "41.1"}
        tip = recommend(done, self.clear, self.stock, current=41)
        self.assertEqual(tip.key, "39.3")
        self.assertTrue(tip.ready)
        self.assertIn("1 项", tip.reason)
        done.add("39.3")
        self.assertEqual(recommend(done, self.clear, self.stock).key, "41.1")

    def test_skill_gain_then_capacity(self):
        first = recommend(set(), self.clear, self.stock)
        self.assertEqual(first.key, "2.1")
        self.assertIn("2 项", first.reason)
        self.assertTrue(first.ready)
        second = recommend({first.key}, self.clear, self.stock)
        self.assertEqual(second.key, "2.3")
        self.assertIn("扩充", second.reason)

    def test_current_board_including_zero(self):
        result = recommend({"2.1"}, self.clear, self.stock, current=0)
        self.assertEqual(result.key, "0.1")
        self.assertIn("当前棋盘", result.reason)
        self.assertIn("现在能拼", result.action)

    def test_current_never_overrides_missing_skill_or_color(self):
        # 1.1 还缺乖离耐性。14.1 数量已够，但角色尚未获得灌输。
        for board in (1, 14):
            with self.subTest(board=board):
                result = recommend({"0.1"}, self.clear, self.stock, current=board)
                self.assertNotEqual(index(result.key), board)
                self.assertTrue(skills_ready(result.key, {"0.1"}))
        blocked = recommend({"0.1"}, {14: frozenset()}, self.stock, current=14)
        self.assertIsNone(blocked.key)
        self.assertFalse(blocked.ready)
        self.assertIn("前置技能", blocked.reason)

    def test_missing_board_record_is_not_an_open_board(self):
        result = recommend(set(), {0: frozenset()}, self.stock, current=2)
        self.assertEqual(result.key, "0.1")
        for fog in ({}, {0: None}):
            result = recommend(set(), fog, self.stock)
            self.assertIsNone(result.key)
            self.assertFalse(result.ready)
            self.assertNotIn("全部完成", result.reason)

    def test_unknown_data_is_never_ready(self):
        for fog, counts, hint in (
            (None, self.stock, "探索"),
            (self.clear, None, "库存"),
            (None, None, "库存"),
        ):
            with self.subTest(hint=hint):
                result = recommend(set(), fog, counts)
                self.assertIsNotNone(result.key)
                self.assertFalse(result.ready)
                self.assertIn(hint, result.action)
                self.assertNotIn("现在能拼", result.action)
        empty = recommend(set(), self.clear, Counter())
        self.assertFalse(empty.ready)
        self.assertIn("缺", empty.action)

    def test_exploration_only_counts_needed_cells(self):
        wanted = occupied("0.1")
        other = {(x, y) for x, y, _ in BOARDS[0]["map"]} - wanted
        fog = {0: other | set(sorted(wanted)[:2])}
        result = recommend(set(), fog, self.stock)
        self.assertEqual(result.key, "0.1")
        self.assertIn("探索 2 格", result.action)
        self.assertFalse(result.ready)
        fog[0] = other
        self.assertTrue(recommend(set(), fog, self.stock).ready)

    def test_ready_beats_current_when_exploration_or_stock_is_missing(self):
        fog = self.clear | {0: occupied("0.1")}
        result = recommend(set(), fog, self.stock, current=0)
        self.assertNotEqual(index(result.key), 0)
        self.assertTrue(result.ready)
        self.stock["r2"] = 0
        result = recommend(set(), self.clear, self.stock, current=0)
        self.assertNotEqual(index(result.key), 0)
        self.assertTrue(result.ready)

    def test_only_missing_materials_and_no_placement_data(self):
        key = "39.3"
        stock = materials([key])
        stock["r8"] -= 1
        fog = {39: set(sorted(occupied(key))[:3])}
        result = recommend(TASKS.keys() - {key}, fog, stock)
        self.assertIsInstance(result, Recommendation)
        self.assertEqual(result.key, key)
        self.assertFalse(result.ready)
        self.assertIn("红8×1", result.action)
        self.assertIn("探索 3 格", result.action)
        self.assertNotIn("蓝", result.action)
        self.assertNotRegex(result.reason + result.action, r"[rygbp][1-8]|\(|\[")
        self.assertEqual(
            [f.name for f in fields(result)], ["key", "reason", "action", "ready"]
        )
        with self.assertRaises(FrozenInstanceError):
            result.ready = True

    def test_less_rare_then_lower_cost(self):
        for left, expected in (
            ({"14.2", "41.1"}, "14.2"),
            ({"0.3", "4.3"}, "4.3"),
        ):
            result = recommend(TASKS.keys() - left, self.clear, self.stock)
            self.assertEqual(result.key, expected)

    def test_repeatable_and_inputs_unchanged(self):
        done = {"0.1", "0.2"}
        fog = {0: set(), 2: set()}
        stock = self.stock.copy()
        first = recommend(done, fog, stock)
        self.assertEqual(first, recommend(done, {2: set(), 0: set()}, stock))
        self.assertEqual(done, {"0.1", "0.2"})
        self.assertEqual(fog, {0: set(), 2: set()})
        self.assertEqual(stock, self.stock)

    def test_refresh_uses_latest_stock_and_exploration(self):
        fog = {0: set()}
        counts = materials(["0.1"])
        self.assertTrue(recommend(set(), fog, counts).ready)
        counts["r2"] -= 1
        self.assertIn("红2×1", recommend(set(), fog, counts).action)
        counts["r2"] += 1
        fog[0].add(next(iter(occupied("0.1"))))
        result = recommend(set(), fog, counts)
        self.assertFalse(result.ready)
        self.assertEqual(result.action, "先探索 1 格")
        fog[0].clear()
        self.assertTrue(recommend(set(), fog, counts).ready)

    def test_complete_skill_chain_without_speculative_rewards(self):
        done = set()
        for _ in TASKS:
            result = recommend(done, self.clear, self.stock)
            self.assertTrue(result.ready, result)
            self.assertNotIn(result.key, done)
            self.assertTrue(skills_ready(result.key, done))
            done.add(result.key)
            self.stock -= materials([result.key])
        self.assertFalse(self.stock)
        final = recommend(done)
        self.assertIsNone(final.key)
        self.assertFalse(final.ready)
        self.assertIn("全部完成", final.reason)
