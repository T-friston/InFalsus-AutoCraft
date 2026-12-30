"""验证队列范围、二次确认和探索开关，完全不连接游戏。"""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image
from PySide6.QtWidgets import QMessageBox

from craft.model import TASKS, route
from craft.workbench import Studio


class FlowControlTests(unittest.TestCase):
    def make(self, mode=0, *, selected=(), finish=True):
        return SimpleNamespace(
            busy=False,
            file="sample.sav",
            read=Mock(return_value=True),
            runmode=Mock(currentIndex=Mock(return_value=mode)),
            fill_map=Mock(isChecked=Mock(return_value=finish)),
            order=list(route()),
            chosen=set(selected),
            done=set(TASKS) - {"0.1", "0.2"},
            fog={0: frozenset({(0, 0)}), 1: frozenset({(1, 1)})},
            launch=Mock(),
            log=Mock(),
        )

    def start(self, app, answer=QMessageBox.StandardButton.Yes):
        with patch.object(QMessageBox, "question", return_value=answer):
            Studio.run_queue(app)

    def test_complete_route_needs_no_checked_items(self):
        app = self.make()
        self.start(app)
        app.launch.assert_called_once()
        args = app.launch.call_args
        self.assertEqual(args.args[0], "探索精通")
        self.assertCountEqual(args.kwargs["keys"], ["0.1", "0.2"])
        self.assertTrue(args.kwargs["finish_map"])

    def test_mastery_only_does_not_top_up(self):
        app = self.make(finish=False)
        self.start(app)
        self.assertFalse(app.launch.call_args.kwargs["finish_map"])

    def test_only_checked_keys_when_requested(self):
        app = self.make(5, selected=["0.1", "1.1"])
        self.start(app)
        self.assertEqual(app.launch.call_args.kwargs["keys"], ["0.1"])
        self.assertFalse(app.launch.call_args.kwargs["finish_map"])

    def test_all_mastered_can_still_clean_up(self):
        app = self.make()
        app.done = set(TASKS)
        self.start(app)
        self.assertTrue(app.launch.call_args.kwargs["finish_map"])
        self.assertFalse(app.launch.call_args.kwargs["keys"])

    def test_only_explore_includes_completed_recipes(self):
        app = self.make(4, selected=["1.1"])
        self.start(app)
        self.assertEqual(app.launch.call_args.args[0], "探索")
        self.assertEqual(app.launch.call_args.kwargs["keys"], ["1.1"])

    def test_skip_finished_run(self):
        app = self.make()
        app.done = set(TASKS)
        app.fog = {i: frozenset() for i in app.fog}
        self.start(app)
        app.launch.assert_not_called()
        self.assertIn("已全部完成", app.log.call_args.args[0])

    def test_import_wide_loadout_uses_centered_viewport(self):
        app = Mock()
        im = Image.new("RGB", (2400, 1080))
        im.paste("red", (240, 0, 2160, 1080))
        with (
            patch("PIL.Image.open", return_value=im),
            patch("craft.workbench.analyze") as read,
        ):
            self.assertTrue(Studio.import_shot(app, "example.png"))
        raw = read.call_args.args[0]
        self.assertEqual(raw.size, (1920, 1080))
        self.assertEqual(raw.getcolors(), [(1920 * 1080, (255, 0, 0))])

    def test_no_operation_on_cancel(self):
        app = self.make()
        self.start(app, QMessageBox.StandardButton.No)
        app.launch.assert_not_called()
