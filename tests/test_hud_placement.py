"""只用生成的画面回放自动拼完，不调用游戏窗口或系统输入。"""

import unittest
from unittest.mock import Mock

from PIL import Image, ImageDraw

from craft.automatic import STATES
from craft.desktop import targets
from craft.hud_placement import place_tracked
from craft.model import TASKS, cells, index, project
from craft.tracking import Frame, Pose, locate
from craft.vision import check_board

if __package__:
    from .fog_fixture import FOG
    from .test_identity import screen as label_screen
    from .test_tracking import screen
else:
    from fog_fixture import FOG
    from test_identity import screen as label_screen
    from test_tracking import screen


def board(i, center, unit=19.2, hidden=()):
    im = screen(i, unit, center)
    for q, r in hidden:
        a, b = project(q, r, unit, center)
        radius = unit * 0.54
        ImageDraw.Draw(im).ellipse(
            (a - radius, b - radius, a + radius, b + radius), fill="#111519"
        )
    # 真实游戏还有六边形边线，用于区分放大后局部看起来相似的色块。
    d = ImageDraw.Draw(im)
    for q in range(-48, 49):
        for r0 in range(-32, 64):
            px, py = project(q, r0, unit, center)
            if 240 < px < 1060 and 64 < py < 540:
                y1 = py + round(unit / 3**0.5)
                d.line((px - 4, y1, px + 4, y1), fill="#43494e", width=2)
    labels, _ = label_screen(i, 0)
    for area in ((40, 92, 225, 111), (1091, 125, 1108, 143)):
        im.paste(labels.crop(area), area)
    (x, y, r, b), _, ref = STATES["棋盘"]
    title = Image.frombytes("L", (16, 4), bytes.fromhex(ref))
    im.paste(title.resize((r - x, b - y)), (x, y))
    im.paste("white", (266, 16, 298, 40))
    ImageDraw.Draw(im).rectangle((185, 333, 189, 339), outline="white")
    return im


def request(key, center, bounds=(0, 0, 2560, 1440)):
    plan = tuple(map(tuple, TASKS[key]["plan"]))
    return Frame("拼豆", bounds, Pose(index(key), *center, 19.2), key, plan)


class HudPlacementTests(unittest.TestCase):
    def test_panned_shame_board_reuses_measured_center(self):
        center = (607, 375)
        im = board(31, center)
        with self.assertRaisesRegex(ValueError, "棋盘与方案不符"):
            check_board(im, 31, (640, 360))
        for width, height in [(1280, 720), (1920, 1080), (2560, 1440), (3840, 2160)]:
            with self.subTest(width=width):
                image = im.resize((width, height)).resize(
                    im.size, Image.Resampling.BILINEAR
                )
                f = request("31.1", center, (0, 0, width, height))
                f.pose = locate(image, fog={31: frozenset()})
                self.assertIsNotNone(f.pose)
                p = Mock(bounds=f.bounds)
                p.capture.return_value = image
                place_tracked(p, f, list(f.plan), {31: frozenset()})
                p.pan.assert_not_called()
                p.place.assert_called_once()
                i, plan, origin, _, _ = p.place.call_args.args
                self.assertEqual(i, 31)
                self.assertEqual(plan, list(f.plan))
                self.assertEqual(len(plan), 14)
                for (_, x, y), (_, a, b) in zip(
                    targets(i, plan, origin), targets(31, list(f.plan), center)
                ):
                    self.assertLessEqual(max(abs(x - a), abs(y - b)), 3)

    def test_all_reference_plans_at_requested_origin(self):
        for key, task in TASKS.items():
            with self.subTest(key=key):
                i = index(key)
                center = tuple(task["center"])
                f = request(key, center)
                p = Mock(bounds=f.bounds)
                p.capture.return_value = board(i, center)
                place_tracked(p, f, list(f.plan), {i: frozenset()})
                p.place.assert_called_once_with(i, list(f.plan), center, False, False)
                p.pan.assert_not_called()

    def test_actual_delta_and_final_check_for_long_board(self):
        start = (620, 377)
        f = request("1.1", start)
        p = Mock(bounds=f.bounds)
        goal = tuple(TASKS[f.key]["center"])
        with self.assertRaises(ValueError):
            targets(1, list(f.plan), start)
        initial, moved = board(1, start), board(1, goal)
        p.capture.side_effect = [initial, initial, moved, moved]
        place_tracked(p, f, list(f.plan), {1: frozenset()})
        p.pan.assert_called_once_with(goal[0] - start[0], goal[1] - start[1])
        p.place.assert_called_once()
        p.place.reset_mock()
        p.capture.side_effect = [initial, initial, moved, board(31, goal)]
        with self.assertRaises((ValueError, InterruptedError)):
            place_tracked(p, f, list(f.plan), {1: frozenset()})
        p.place.assert_not_called()

    def test_partial_and_long_boards_with_drag_loss(self):
        # 除实际落点外不再额外开图。模拟每段拖动有 7 像素没有生效。
        for key in ("15.1", "16.1", "22.1", "30.1", "39.1", "39.2", "39.3"):
            with self.subTest(key=key):
                self._check_drag(key)

    def _check_drag(self, key):
        i = index(key)
        start = (607, 375)
        f = request(key, start)
        f.pose = None
        hidden = FOG[i] - {xy for move in f.plan for xy in cells(move)}
        p = Mock(bounds=f.bounds)
        current = start

        def pan(x, y):
            nonlocal current
            current = tuple(
                round(a + d - max(-7, min(d, 7))) for a, d in zip(current, (x, y))
            )

        p.pan.side_effect = pan
        p.capture.side_effect = lambda: board(i, current, hidden=hidden)
        place_tracked(p, f, list(f.plan), {i: hidden})
        p.place.assert_called_once()
        center = p.place.call_args.args[2]
        self.assertLessEqual(max(abs(x - y) for x, y in zip(current, center)), 3)
        self.assertEqual(len(targets(i, list(f.plan), current)), len(f.plan))
        if key in ("39.1", "39.3"):
            self.assertGreaterEqual(p.pan.call_count, 3)

    def test_sparse_board_needs_matching_title_and_grid(self):
        center = (607, 375)
        for key, unit in (("15.1", 19.2), ("39.3", 24)):
            with self.subTest(key=key):
                i = index(key)
                f = request(key, center)
                hidden = FOG[i] - {xy for move in f.plan for xy in cells(move)}
                im = board(i, center, unit, hidden)
                if i == 15:
                    # 同色、同字数的另一张卡
                    box = (40, 92, 225, 111)
                    im.paste(board(3, center).crop(box), box)
                p = Mock(bounds=f.bounds)
                p.capture.return_value = im
                with self.assertRaises((ValueError, InterruptedError)):
                    place_tracked(p, f, list(f.plan), {i: hidden})
                p.pan.assert_not_called()
                p.place.assert_not_called()

    def test_main_window_without_tracked_pose_preserves_options(self):
        center = (607, 375)
        f = request("31.1", center)
        f.pose = None
        p = Mock(bounds=f.bounds)
        p.capture.return_value = board(31, center)
        place_tracked(p, f, list(f.plan), None, high=True, inspect=True)
        actual = p.place.call_args.args[2]
        self.assertLessEqual(max(abs(x - y) for x, y in zip(actual, center)), 1)
        p.place.assert_called_once_with(31, list(f.plan), actual, True, True)

    def test_position_changed_wrong_card_zoom_nonempty_or_hidden_stops(self):
        start = (607, 375)
        f = request("31.1", start)
        im = board(31, start)
        used = im.copy()
        used.paste("white", (184, 333, 190, 339))
        for title, second, hidden in (
            ("moving", board(31, (645, 345)), set()),
            ("wrong", board(13, start), set()),
            ("zoom", board(31, start, 30), set()),
            ("nonempty", used, set()),
            ("fog", im, cells(f.plan[0])),
            ("covered", Image.new("RGB", im.size), set()),
        ):
            with self.subTest(case=title):
                p = Mock(bounds=f.bounds)
                p.capture.side_effect = [im, second]
                with self.assertRaises((InterruptedError, ValueError)):
                    place_tracked(p, f, list(f.plan), {31: frozenset(hidden)})
                p.place.assert_not_called()
                p.pan.assert_not_called()
