"""离屏点击精通按钮，验证小窗、引导和确认摆放使用同一个方案。"""

import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from craft.model import TASKS, cells, index
from craft.tracking import Frame, Pose, Tracker, reference_frame
from craft.workbench import Studio

BOUNDS = (0, 0, 1280, 720)


class MasterySwitchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(
            ["test", "-platform", "offscreen"]
        )

    def setUp(self):
        for name in ("craft.board.os", "craft.companion.os"):
            self.enterContext(patch(name, SimpleNamespace(name="test")))
        self.enterContext(patch.object(Studio, "ping"))
        folder = self.enterContext(TemporaryDirectory())
        w = self.win = Studio(Path(folder) / "test.json")
        w.timer.stop()
        w.launch = Mock()
        w.done = set(TASKS)
        w.fog = dict.fromkeys(range(42), frozenset())
        w.hud_stop = threading.Event()
        g = self.guide = w.guide
        g.foreground = Mock(return_value=True)
        g.begin(w.hud_stop)
        self.panel = g.panel
        for widget in (g, self.panel):
            widget.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)

    def tearDown(self):
        self.win.close()
        self.win.deleteLater()
        self.app.processEvents()

    def show_board(self, key, x=640):
        w = self.win
        base = Frame("", BOUNDS, Pose(index(key), x, 360, 19.2))
        self.present(reference_frame(base, key, w.done, w.fog))

    def present(self, frame):
        self.win.on_frame((self.win.hud_stop, frame))
        self.app.processEvents()

    def buttons(self):
        return {
            b.text(): b
            for b in self.panel.page_widget.findChildren(QPushButton)
            if b.isVisible()
        }

    def labels(self):
        return " ".join(w.text() for w in self.panel.page_widget.findChildren(QLabel))

    def click(self, name):
        QTest.mouseClick(self.buttons()[name], Qt.MouseButton.LeftButton)
        self.app.processEvents()

    def test_manual_selection_survives_follow_refresh_until_reset_or_change(self):
        self.show_board("39.1")
        self.click("提示一颗")
        self.click("下一步")
        self.assertEqual(self.guide.step, 1)
        self.click("精通 2")
        self.assertFalse(self.guide.markers)
        self.assertEqual(self.guide.step, 0)
        self.assertEqual(self.guide.key, "39.2")
        self.assertEqual(len(self.guide.plan), 2)
        self.assertIn("粒子≤2", self.labels())
        self.assertEqual(self.buttons()["精通 2"].objectName(), "on")
        self.assertFalse(self.buttons()["精通 2"].icon().isNull())
        self.show_board("39.1", 607)
        self.assertEqual(self.guide.origin, (607, 360))
        self.assertEqual(self.win.key, "39.2")
        self.click("精通 3")
        self.assertEqual(self.panel.frame.key, "39.3")
        self.click("恢复推荐")
        self.assertEqual(self.panel.frame.key, "39.1")
        self.assertNotIn("恢复推荐", self.buttons())
        self.click("精通 2")
        self.present(Frame("定位中", BOUNDS))
        self.show_board("39.1")
        self.assertEqual(self.panel.frame.key, "39.2")
        self.show_board("31.1")
        self.assertNotIn("精通 1", self.buttons())
        self.show_board("39.1")
        self.assertEqual(self.panel.frame.key, "39.1")
        self.win.launch.assert_not_called()

    def test_confirmation_uses_chosen_plan_and_latest_pose(self):
        self.panel.select("拼豆")
        self.show_board("39.1")
        original = self.panel.frame
        self.click("精通 2")
        self.win.place_from_hud(original)
        self.click("自动拼完")
        self.assertNotIn("精通 1", self.buttons())
        self.assertIn("只摆 2 颗", self.labels())
        self.show_board("39.1", 613)
        self.win.launch.assert_not_called()
        self.click("开始摆放")
        f = self.panel.frame
        self.assertEqual((f.key, f.pose.x), ("39.2", 613))
        self.win.launch.assert_called_once_with(
            "小窗摆放", plan=list(map(tuple, TASKS["39.2"]["plan"])), request=f
        )

    def test_blocked_default_still_offers_other_choices(self):
        w = self.win
        w.done = set()
        tracker = Tracker("0.1", (), True, set(), None)
        tracker.fog = {0: frozenset(cells(TASKS["0.1"]["plan"][0]))}
        w.fog = tracker.fog
        from PIL import Image

        with (
            patch("craft.tracking.matches", return_value=True),
            patch("craft.tracking.locate", return_value=Pose(0, 640, 360, 19.2)),
        ):
            self.present(tracker.inspect(Image.new("RGB", (1280, 720)), BOUNDS))
        self.assertIn("还需探索", self.labels())
        self.assertNotIn("自动拼完", self.buttons())
        w.fog = {0: frozenset()}
        self.click("精通 2")
        self.assertIn("还缺前置技能", self.labels())
        self.assertNotIn("自动拼完", self.buttons())
        self.click("精通 1")
        self.assertIn("自动拼完", self.buttons())
        w.launch.assert_not_called()

    def test_draft_and_locked_mode_rebind_only_on_explicit_selection(self):
        w = self.win
        w.follow.setChecked(False)
        w.select("39.1")
        plan = [("r1", 0, 0)]
        w.drafts[w.key] = plan
        w.source.setCurrentIndex(1)
        frame = Frame("工坊", BOUNDS, Pose(39, 640, 360, 19.2), w.key, tuple(plan))
        self.present(frame)
        self.assertIn("工坊草稿", self.labels())
        with patch.object(w, "start_hud") as restart:
            self.click("精通 2")
            restart.assert_called_once()
            self.assertEqual(w.source.currentIndex(), 0)
            self.assertEqual(w.key, "39.2")
            self.assertFalse(w.follow.isChecked())
            self.assertEqual(w.active_plan(), TASKS["39.2"]["plan"])
            self.assertEqual(w.drafts["39.1"], plan)
            self.show_board("39.2")
            self.click("精通 3")
            self.assertEqual(w.key, "39.3")
            self.assertEqual(restart.call_count, 2)
        w.launch.assert_not_called()

    def test_reject_unrelated_stale_busy_or_unfocused_click(self):
        w = self.win
        self.show_board("39.1")
        f = self.panel.frame
        w.mastery_from_hud(f, "0.1")
        self.assertEqual(w.key, "39.1")
        self.show_board("39.1", 617)
        w.mastery_from_hud(f, "39.2")
        self.assertEqual(w.key, "39.1")
        w.busy = True
        self.click("精通 2")
        w.busy = False
        self.guide.foreground.return_value = False
        self.click("精通 2")
        self.assertEqual(w.key, "39.1")
        w.launch.assert_not_called()
