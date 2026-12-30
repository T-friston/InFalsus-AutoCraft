"""探索、精通和补图的离线回放。不启动桌面驱动，不读写存档。"""

import unittest
from collections import Counter
from types import SimpleNamespace
from unittest.mock import Mock, patch

from craft import exploration as ex
from craft.budget import estimate_exploration
from craft.cardstock import Card
from craft.desktop import targets
from craft.hero import HERO
from craft.model import (
    BOARDS,
    SHAPES,
    TASKS,
    cells,
    evaluate,
    index,
    levels,
    route,
    shortage,
    skills_ready,
)
from craft.planning import materials

if __package__:
    from .fog_fixture import FOG
else:
    from fog_fixture import FOG


def board(i):
    return {(x, y) for x, y, _ in BOARDS[i]["map"]}


def occupied(plan):
    return {pt for m in plan for pt in cells(m)}


def supply():
    # 只额外提供普通粒子和《英雄》跨越空白需要的两颗稀有粒子。
    return Counter({k: 128 for k in SHAPES if int(k[1]) <= 6}) + Counter(g7=1, p8=1)


def revealed(i, hidden, plan):
    # 独立用六边形距离验证开雾。已经亮起的攻防格不会带动附近的雾格。
    outside = occupied(plan) - (board(i) - hidden)
    return {
        (x, y)
        for x, y in hidden
        if any(max(abs(x - q), abs(y - r), abs(x + y - q - r)) <= 2 for q, r in outside)
    }


class ExplorationTests(unittest.TestCase):
    def test_activate_isolated_areas_from_connected_tiles(self):
        for i, hidden, start in (
            (
                31,
                {
                    (-9, 4),
                    (-11, 5),
                    (-12, 5),
                    (-11, 6),
                    (-13, 6),
                    (-10, 5),
                    (-9, 5),
                    (-14, 7),
                    (-13, 7),
                    (-11, 4),
                    (-12, 6),
                    (-11, 7),
                    (-9, 3),
                    (-10, 6),
                    (-9, 6),
                    (-12, 7),
                    (-10, 4),
                },
                (-5, 4),
            ),
            (35, {(-3, 6), (-2, 5), (5, -2), (6, -2)}, (-2, 3)),
        ):
            plan, center = ex.choose_reveal(i, hidden, set(TASKS), supply())
            targets(i, plan, center)
            self.assertEqual(revealed(i, hidden, plan), hidden)
            self.assertIn(start, occupied(plan))
            if i == 31:
                self.assertTrue(ex.anchored(occupied(plan), {start}))
            else:
                self.assertTrue(hidden <= occupied(plan))

    def test_hero_outermost_slots_correct_drag_drift(self):
        for key in ("39.1", "39.3"):
            task = TASKS[key]
            player = Mock()
            with patch.object(
                ex, "aligned_center", side_effect=[(370, 726), (353, 726)]
            ):
                center = ex.Explorer.align_reveal(player, 39, task["center"])
            player.pan.assert_called_with(-18, 0)
            self.assertEqual(len(targets(39, task["plan"], center)), len(task["plan"]))

    def test_graduation_waits_for_last_infusion(self):
        before = set(TASKS) - {"39.3", "41.1"}
        self.assertTrue(skills_ready("39.3", before))
        self.assertFalse(skills_ready("41.1", before))
        self.assertTrue(skills_ready("41.1", before | {"39.3"}))
        self.assertEqual(list(route(before)), ["39.3", "41.1"])

    def test_schedule_rechecks_capacity_rewards_and_skips_unreadable_boards(self):
        done = {"0.1"}
        keys = ["2.3", "2.2", "2.1", "2.1", "0.1", "3.1"]
        fog = {2: frozenset(board(2))}
        queue, skipped = ex.schedule(keys, done, fog)
        self.assertEqual(queue, ["2.1", "2.3", "2.2"])
        self.assertEqual(set(skipped), {"3.1"})
        self.assertEqual(done, {"0.1"})
        self.assertEqual(fog[2], board(2))

    def test_each_component_needs_a_known_tile(self):
        line = {(0, 0), (1, -1), (2, -2), (6, 0)}
        self.assertFalse(ex.anchored(line, {(0, 0), (5, 0)}))
        self.assertTrue(ex.anchored(line, {(0, 0), (6, 0)}))
        self.assertEqual(len(ex.nearby({(0, 0)})), 19)
        self.assertNotIn((2, 1), ex.nearby({(0, 0)}))

    def test_sparse_board_needs_identity_and_all_placements(self):
        player = object.__new__(ex.Explorer)
        player.capture = Mock()
        need = occupied(TASKS["0.1"]["plan"])
        player.hidden = board(0) - need
        with patch.object(ex, "matches_identity", return_value=False) as identity:
            self.assertFalse(player.sufficient("0.1"))
            identity.return_value = True
            self.assertTrue(player.sufficient("0.1"))
            player.hidden.add(next(iter(need)))
            self.assertFalse(player.sufficient("0.1"))
            player.hidden = board(0)
            self.assertFalse(player.sparse_ready(0, (640, 360)))

    def test_verify_open_only_falls_back_to_title_for_fog(self):
        player = object.__new__(ex.Explorer)
        player.capture = Mock()
        with (
            patch.object(ex.QueuePlayer, "verify_open", return_value=False),
            patch.object(ex, "matches_identity", return_value=True) as match,
        ):
            player.hidden = frozenset()
            self.assertFalse(player.verify_open(39))
            match.assert_not_called()
            player.hidden = FOG[39]
            self.assertTrue(player.verify_open(39))
            match.return_value = False
            self.assertFalse(player.verify_open(39))

    def test_two_visible_grey_regions_use_an_active_anchor(self):
        hidden = {(4, -12), (16, -20)}
        grey = hidden | {(4, -11), (5, -12), (15, -19)}
        key = "36.1"
        current = set(TASKS) - {key}
        plan, center = ex.choose_reveal(
            36, hidden, current, supply() + materials([key]), key
        )
        targets(36, plan, center)
        self.assertTrue(hidden <= occupied(plan))
        for move in plan:
            self.assertTrue(cells(move) & (board(36) - grey))

    def test_placement_miss_only_retries_owned_empty_board(self):
        for auto, empty, changed, expected in (
            (True, True, False, 2),
            (False, True, False, 1),
            (True, False, False, 1),
            (True, True, True, 1),
        ):
            player = object.__new__(ex.Explorer)
            player.automatic_queue = auto
            for name in ("capture", "wait", "move", "_press", "log"):
                setattr(player, name, Mock())
            with (
                patch.object(
                    ex.QueuePlayer, "place", side_effect=ex.PlacementMiss()
                ) as place,
                patch.object(ex, "is_exploring", return_value=True),
                patch.object(ex, "changed", return_value=changed),
                patch("craft.identity._empty", return_value=empty),
                self.assertRaises(ex.PlacementMiss),
            ):
                player.place(38, [], (640, 360))
            self.assertEqual(place.call_count, expected)
            self.assertEqual(player._press.call_count, expected - 1)

    def test_no_endless_retry_on_grey_tiles(self):
        player = object.__new__(ex.Explorer)
        player.hidden = {(4, -12)}
        player.reveal_once = Mock()
        with (
            patch.object(
                ex, "read_stock", return_value=SimpleNamespace(counts=supply())
            ),
            patch.object(
                ex, "choose_reveal", return_value=([("p1", 2, -6)], (640, 360))
            ),
            self.assertRaises(ex.Unavailable),
        ):
            player.explore_board(None, 36, None, set(TASKS))
        self.assertEqual(player.reveal_once.call_count, 3)

    def test_reopen_after_pan_only_when_same_empty_board(self):
        player = object.__new__(ex.Explorer)
        for name in (
            "capture",
            "wait",
            "move",
            "until",
            "zoom_out",
            "log",
            "leave_board",
        ):
            setattr(player, name, Mock())
        player.verify_open = Mock(return_value=False)
        with (
            patch.object(ex, "is_result", return_value=False),
            patch.object(ex, "is_exploring", return_value=False),
            patch.object(ex, "matches", return_value=True),
            patch("craft.identity._empty", return_value=True) as empty,
            patch("craft.identity._title_distance", return_value=15) as distance,
            patch.object(ex.QueuePlayer, "locate") as locate,
        ):
            player.return_to_board(36, moved=True)
            locate.assert_called_once_with(36)
            for seen, score in ((False, 15), (True, 128), (True, None)):
                empty.return_value = seen
                distance.return_value = score
                with self.assertRaises(InterruptedError):
                    player.return_to_board(36, moved=True)
            player.leave_board.assert_called_once()

    def test_alignment_recovers_a_drag_offset_or_refuses(self):
        def score(im, i, pos, hidden):
            return 1 - max(abs(pos[0] - 588), abs(pos[1] - 415)) / 20

        with patch.object(ex, "visible_score", side_effect=score):
            self.assertEqual(
                ex.aligned_center(None, 39, (560, 394), FOG[39]), (588, 415)
            )
        with (
            patch.object(ex, "visible_score", return_value=0.7),
            self.assertRaises(InterruptedError),
        ):
            ex.aligned_center(None, 39, (560, 394), FOG[39])

    def test_materials_reserve_every_remaining_mastery(self):
        reserve = materials(TASKS)
        plan = [("y1", 0, 0), ("y1", 1, 0)]
        with self.assertRaisesRegex(ex.Unavailable, "y1 × 1"):
            ex.check_materials(plan, reserve + Counter(y1=1), set())
        ex.check_materials(plan, reserve + Counter(y1=2), set())
        with self.assertRaisesRegex(ex.Unavailable, "预留"):
            ex.choose_reveal(
                39, FOG[39], set(TASKS) - {"39.1"}, materials(["39.1"]), "39.1"
            )

    def test_probe_uses_only_surplus_and_ignores_known_attack_tiles(self):
        # 手里只有点亮中心的黄 1 和一颗红 2。必须找出连接雾格的普通粒子。
        done = set(TASKS)
        hidden = {(7, -9)}
        with (
            patch.dict(ex.START, {22: [("y1", 0, 0)]}),
            patch.object(ex, "probes", wraps=ex.probes) as probe,
        ):
            plan, center = ex.choose_reveal(
                22, hidden, done, Counter(y1=1, r2=1, r8=100)
            )
            self.assertTrue(probe.called)
            self.assertEqual(Counter(m[0] for m in plan), Counter(y1=1, r2=1))
            self.assertTrue(hidden <= occupied(plan))
            targets(22, plan, center)
            with self.assertRaises(ex.Unavailable):
                ex.choose_reveal(22, hidden, done, Counter(y1=1, r8=100))

    def test_known_tiles_alone_cannot_clear_adjacent_fog(self):
        # 即使红 1 能单独点亮攻防，已亮的 (0, 0) 也不能用于开雾。
        i = 28
        hidden = (board(i) & ex.nearby({(0, 0)})) - {(0, 0)}
        self.assertTrue(hidden)
        with (
            patch.dict(ex.START, {i: [("r1", 0, 0)]}),
            patch.object(ex, "probes", return_value=()),
            self.assertRaises(ex.Unavailable),
        ):
            ex.choose_reveal(i, hidden, set(TASKS), Counter(r1=1))

    def test_mastery_corners_have_static_plans(self):
        cases = {
            "20.2": {(9, 0)},
            "23.1": {(19, -7)},
            "25.1": {(10, -4)},
            "26.2": {(-6, -7), (-5, -8), (5, -13)},
            "37.1": {(-1, 11)},
        }
        for key, hidden in cases.items():
            with self.subTest(key=key), patch.object(ex, "probes", return_value=()):
                i = index(key)
                done = set(TASKS) - {key}
                stock = materials([key]) + supply()
                plan, center = ex.choose_reveal(i, hidden, done, stock, key)
                targets(i, plan, center)
                self.assertEqual(revealed(i, hidden, plan), hidden)
                self.assertTrue(all(int(m[0][1]) <= 6 for m in plan))

    def test_hero_has_a_path_with_only_one_extra_purple_five(self):
        keys = ["39.1", "39.2", "39.3"]
        done = set(TASKS) - set(keys)
        spare = supply()
        spare["p5"] = 1
        stock = materials(keys) + spare
        hidden = FOG[39]
        used = set()
        for key in [*keys, None]:
            while hidden and (not key or ex.exploration_issue(key, {39: hidden})):
                plan, center = ex.choose_reveal(39, hidden, done, stock, key, used)
                self.assertNotIn(tuple(plan), used)
                used.add(tuple(plan))
                targets(39, plan, center)
                hit = revealed(39, hidden, plan)
                self.assertTrue(hit)
                hidden -= hit
                cost = Counter(m[0] for m in plan)
                self.assertFalse(cost - stock)
                stock -= cost
                self.assertFalse(materials(TASKS.keys() - done) - stock)
            if key:
                self.assertFalse(occupied(TASKS[key]["plan"]) & hidden)
                self.assertTrue(skills_ready(key, done))
                done.add(key)
                stock -= materials([key])
        self.assertFalse(hidden)
        self.assertLessEqual(len(used), 20)

    def test_inventory_change_before_confirmation_aborts_submission(self):
        player = Mock()
        player.hidden = FOG[39]
        plan, center = HERO[0]
        snapshots = [
            SimpleNamespace(counts=supply()),
            SimpleNamespace(counts=supply() + Counter(r1=1)),
        ]
        with (
            patch.multiple(
                ex,
                read_progress=lambda _: set(TASKS),
                read_fog=lambda _: FOG,
                read_stock=Mock(side_effect=snapshots),
                is_exploring=lambda _: True,
                is_confirm=lambda _: True,
                bright=lambda *_: 255,
            ),
            self.assertRaisesRegex(InterruptedError, "未确认"),
        ):
            ex.Explorer.reveal_once(player, 39, None, None, plan, center)
        self.assertEqual(player._press.call_count, 1)
        player.return_to_board.assert_not_called()


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.fog = FOG.copy()
        self.stock = materials(TASKS) + supply()
        self.done = set()
        self.cards = []
        self.player = object.__new__(ex.Explorer)
        self.player.log = Mock()
        self.player.capture = Mock()
        self.player.locate = Mock()
        self.player.leave_board = Mock()
        self.player.run = Mock()
        self.player.finish = self.finish
        self.player.reveal_once = self.reveal
        self.whole_zone = False
        self.swept = set()
        io = patch.multiple(
            ex,
            read_progress=lambda _: self.done.copy(),
            read_stock=lambda _: SimpleNamespace(counts=self.stock.copy()),
            read_fog=lambda _: self.fog.copy(),
            read_cards=lambda _: tuple(self.cards),
            matches_identity=lambda *_: False,
        )
        io.start()
        self.addCleanup(io.stop)

    def finish(self, key, file):
        i = index(key)
        task = TASKS[key]
        self.player.run.assert_called_with(i, task["plan"], task["center"])
        self.assertTrue(skills_ready(key, self.done))
        self.assertNotIn(key, self.done)
        self.assertFalse(occupied(task["plan"]) & self.fog[i])
        self.assertFalse(materials([key]) - self.stock)
        self.stock -= materials([key])
        self.done.add(key)
        self.cards.append(Card(len(self.cards) + 1, i, 1, 1, "r", b""))

    def reveal(self, i, key, file, plan, center):
        if key is None:
            self.assertEqual(self.done, set(TASKS))
            self.swept.add(i)
        targets(i, plan, center)
        hidden = self.fog[i]
        safe = board(i) - hidden
        self.assertEqual(self.player.hidden, hidden)
        self.assertTrue(ex.anchored(occupied(plan), safe))
        _, req, active = evaluate(i, plan)
        outside = sum(bool(cells(m) - safe) for m in plan)
        self.assertLessEqual(
            sum(shortage((req[0], outside, *req[2:]), levels(i, self.done))),
            4 if i == 39 and 10 in active else 2,
        )
        bonuses = [
            b
            for n, (pts, b) in enumerate(BOARDS[i]["zones"])
            if n in active and all(tuple(p) in safe for p in pts)
        ]
        for stat in ("atk", "def"):
            self.assertTrue(any(b.get(stat) for b in bonuses))
        hit = revealed(i, hidden, plan)
        self.assertTrue(hit, (i, key, plan))
        if self.whole_zone:
            for pts, _ in BOARDS[i]["zones"]:
                area = set(map(tuple, pts))
                if hit & area:
                    hit |= area
        cost = Counter(k for k, _, _ in plan)
        self.assertFalse(cost - (self.stock - materials(TASKS.keys() - self.done)))
        self.stock -= cost
        self.fog[i] = self.player.hidden = hidden - hit

    def replay(self):
        keys, skipped = ex.schedule(list(route()), set(), self.fog)
        self.assertFalse(skipped)
        self.assertEqual(set(keys), set(TASKS))
        result = self.player.execute_with_exploration(keys, None, finish_map=True)
        self.assertIn("精通 85/85，完全探索 42/42", result)
        self.assertEqual(self.done, set(TASKS))
        self.assertEqual(len(self.cards), len(TASKS))
        self.assertEqual(set(self.fog), set(range(len(BOARDS))))
        self.assertFalse(any(self.fog.values()))
        self.assertTrue(self.swept)

    def test_budget_matches_replay_without_final_cleanup(self):
        before = self.stock.copy()
        forecast = estimate_exploration(self.done, self.fog, self.stock)
        self.assertFalse(forecast.pending)
        self.assertGreater(forecast.rounds, 0)
        self.assertFalse(self.done)
        self.assertEqual(self.fog, FOG)
        self.assertEqual(self.stock, before)
        keys, _ = ex.schedule(list(route()), set(), self.fog)
        self.player.execute_with_exploration(keys, None, finish_map=False)
        self.assertEqual(self.done, set(TASKS))
        self.assertFalse(self.swept)
        self.assertEqual(before - self.stock, materials(TASKS) + forecast.extra)

    def test_budget_partial_and_already_finished(self):
        forecast = estimate_exploration(set(TASKS) - {"39.1"}, {}, Counter())
        self.assertEqual(forecast.pending, {"39.1"})
        self.assertEqual(forecast.extra, Counter())
        finished = estimate_exploration(set(TASKS), FOG, self.stock)
        self.assertEqual(finished.rounds, 0)
        self.assertFalse(finished.pending)
        opened = estimate_exploration(set(), dict.fromkeys(FOG, frozenset()), {})
        self.assertFalse(opened.extra)
        self.assertFalse(opened.pending)

    def test_full_mastery_then_exploration(self):
        self.replay()

    def test_whole_zones_can_open_early(self):
        self.whole_zone = True
        self.replay()

    def test_explore_only_deduplicates_selected_boards(self):
        self.done = set(TASKS)
        self.player.execute_with_exploration(["22.1", "22.2"], None, explore_only=True)
        self.player.locate.assert_called_once_with(22)
        self.assertFalse(self.fog[22])
        self.assertEqual(self.fog[39], FOG[39])
        self.player.run.assert_not_called()
        self.assertFalse(self.cards)

    def test_no_progress_stops_before_map_cleanup(self):
        self.stock.clear()
        self.player.execute_with_exploration(["0.1"], None, finish_map=True)
        self.player.locate.assert_not_called()
        self.assertFalse(self.done)
        self.assertEqual(self.fog, FOG)

    def test_retry_deferred_once_prerequisite_is_done(self):
        self.player.execute_with_exploration(["2.3", "2.1", "2.1"], None)
        self.assertEqual(self.done, {"2.1", "2.3"})
        self.assertEqual(len(self.cards), 2)
