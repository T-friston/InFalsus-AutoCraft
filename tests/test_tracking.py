"""离线合成的棋盘和窗口事件，不依赖存档、桌面或游戏素材。"""

import unittest
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

from craft.model import BOARDS, TASKS, project
from craft.tracking import Frame, Pose, Tracker, locate, watch

COLORS = {
    "r": "#c71838",
    "y": "#bfab04",
    "g": "#08a481",
    "b": "#0876cb",
    "p": "#9521cb",
}
BOUNDS = (0, 0, 2560, 1440)


def screen(i, unit=19.2, center=(640, 360), pin=False):
    im = Image.new("RGB", (1280, 720), "#111519")
    d = ImageDraw.Draw(im)
    board = BOARDS[i]
    d.rectangle((29, 72, 39, 81), fill=COLORS[board["color"]])
    if pin:
        d.rectangle((46, 98, 265, 110), fill="#284555")
    else:
        d.rectangle((44, 97, 42 + int(len(board["name"]) * 13.3), 104), fill="white")
    for q, r, c in board["map"]:
        if c:
            x, y = project(q, r, unit, center)
            radius = unit * 0.50
            d.ellipse((x - radius, y - radius, x + radius, y + radius), fill=COLORS[c])
    return im


class TrackingTests(unittest.TestCase):
    def test_boards_at_default_zoom(self):
        for i, b in enumerate(BOARDS):
            with self.subTest(board=b["name"]):
                center = TASKS[f"{i}.1"]["center"]
                pose = locate(screen(i, center=center))
                self.assertIsNotNone(pose)
                self.assertEqual(pose.board, i)
                self.assertAlmostEqual(pose.unit, 19.2, places=3)

    def test_recognize_partially_explored_board(self):
        if __package__:
            from .fog_fixture import FOG
        else:
            from fog_fixture import FOG

        i = 23
        im = screen(i)
        d = ImageDraw.Draw(im)
        for q, r in FOG[i]:
            x, y = project(q, r, 19.2, (640, 360))
            d.ellipse((x - 10, y - 10, x + 10, y + 10), fill="#111519")
        pose = locate(im, fog=FOG)
        self.assertIsNotNone(pose)
        self.assertEqual(pose.board, i)

    def test_pin_and_zoom(self):
        im = screen(1, 26.6, (610, 216), True)
        pose = locate(im)
        self.assertIsNotNone(pose)
        self.assertEqual(pose.board, 1)
        self.assertAlmostEqual(pose.unit, 26.6, delta=1.2)
        self.assertAlmostEqual(pose.x, 610, delta=10)
        self.assertAlmostEqual(pose.y, 216, delta=10)
        self.assertIsNone(locate(Image.new("RGB", im.size)))
        im.paste("black", (285, 0, 1050, 720))
        self.assertIsNone(locate(im, pose))

    @patch("craft.tracking.matches", side_effect=lambda im, name: name == "棋盘")
    def test_follow_and_locked_draft(self, _):
        im = screen(1)
        done = {"0.1", "0.2", "0.3", "4.1", "4.2"}
        tracker = Tracker("0.2", [], True, done, None)
        f = tracker.inspect(im, BOUNDS, Image.new("RGB", (2560, 1440)))
        self.assertEqual(f.card.size, (330, 536))
        self.assertEqual(f.key, "1.1")
        self.assertEqual(list(f.plan), TASKS["1.1"]["plan"])
        self.assertIsNotNone(f.card)
        self.assertIsNone(tracker.inspect(im, BOUNDS).card)
        locked = Tracker("0.2", [("r1", 0, 0)], False, done, None)
        self.assertFalse(locked.inspect(im, BOUNDS).plan)
        own = locked.inspect(screen(0), BOUNDS)
        self.assertEqual(own.plan, (("r1", 0, 0),))
        self.assertEqual(own.key, "0.2")

    @patch("craft.tracking.matches", side_effect=lambda im, name: name == "配方")
    @patch("craft.tracking.inventory_page", return_value=False)
    def test_missing_recipe_not_completion(self, _page, _):
        tracker = Tracker("0.1", [], True, set(TASKS) - {"0.1"}, None)
        tracker.fog = {1: frozenset()}
        tracker.update_route()
        f = tracker.inspect(None, BOUNDS)
        self.assertIn("配方", f.text)
        self.assertNotIn("已完成", f.text)

    def test_reconnect_without_clicks(self):
        ok = Mock(bounds=BOUNDS)
        ok.capture_pair.return_value = (None, None)
        connect = Mock(
            side_effect=[
                ValueError("未检测到 In Falsus"),
                ok,
                InterruptedError("游戏不在前台"),
                ok,
            ]
        )
        tracker = Mock(done={"0.1"})
        tracker.inspect.side_effect = lambda *args: Frame(
            "棋盘", BOUNDS, Pose(0, 640, 360, 19.2)
        )
        frames = []
        stop = Mock()
        stop.is_set.side_effect = lambda: len(frames) == 4
        watch(stop, tracker, frames.append, connect)
        self.assertEqual([bool(f.bounds) for f in frames], [False, True, False, True])
        self.assertEqual(frames[0].progress, {"0.1"})
        self.assertEqual(ok.guard.call_count, 2)
        ok.click.assert_not_called()
        ok.move.assert_not_called()

    @patch("craft.tracking.matches", side_effect=lambda im, name: name == "配方")
    @patch("craft.tracking.inventory_page", return_value=False)
    def test_progress_changes_after_craft(self, _page, _):
        t = Tracker("0.1", [], True, set(), "sample.sav")
        with (
            patch("craft.tracking.read_fog", return_value={0: frozenset()}),
            patch.object(
                type(t.file),
                "stat",
                side_effect=[Mock(st_mtime_ns=i) for i in (1, 2, 2)],
            ),
            patch(
                "craft.tracking.read_progress",
                side_effect=[{"0.1"}, ValueError(), set(TASKS)],
            ) as read,
        ):
            f = t.inspect(None, BOUNDS)
            self.assertEqual(t.done, {"0.1"})
            self.assertIn("建议", f.text)
            t.inspect(None, BOUNDS)
            self.assertEqual(t.done, {"0.1"})
            self.assertIn("精通已全部完成", t.inspect(None, BOUNDS).text)
            self.assertEqual(read.call_count, 3)


if __name__ == "__main__":
    unittest.main()
