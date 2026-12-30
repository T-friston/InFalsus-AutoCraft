"""用离屏 Qt 点击小窗，不启动游戏，也不发送系统鼠标事件。"""

import unittest
from unittest.mock import patch

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from craft.board import Guide
from craft.encounter import Loadout
from craft.model import TASKS
from craft.stock import Stock
from craft.tracking import Frame


class CompanionUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(
            ["tests", "-platform", "offscreen"]
        )

    def setUp(self):
        self.guide = Guide()
        self.hud = self.guide.panel
        self.hud.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.hud.sync(Stock((("r1", 20, 150, False),)), set())
        self.area = QRect(90, 120, 1280, 720)
        self.present("游戏")

    def tearDown(self):
        self.hud.close()
        self.guide.close()
        self.hud.deleteLater()
        self.guide.deleteLater()
        self.app.processEvents()

    def present(self, scene, text="", **kw):
        frame = Frame(text, scene=scene, **kw)
        self.guide.plan = frame.plan
        with patch("craft.companion.os.name", "test"):
            self.hud.present(frame, self.area, self.app.primaryScreen())
        self.app.processEvents()

    def click(self, name):
        btn = next(
            b
            for b in self.hud.findChildren(QPushButton)
            if b.text() == name and b.isVisible()
        )
        QTest.mouseClick(btn, Qt.MouseButton.LeftButton)
        self.app.processEvents()

    def labels(self):
        return " ".join(
            w.text() for w in self.hud.findChildren(QLabel) if w.isVisible()
        )

    def test_resize_move_and_fold(self):
        width = self.hud.width()
        self.click("＋")
        self.assertGreater(self.hud.width(), width)
        self.click("−")
        self.assertEqual(self.hud.width(), width)
        self.hud.relocate(QPoint(9999, 9999))
        self.assertTrue(self.area.contains(self.hud.geometry()))
        state = self.hud.settings()
        self.click("▴")
        self.assertLessEqual(self.hud.height(), 45)
        self.click("▾")
        self.present("演奏")
        self.assertTrue(self.hud.is_folded)
        self.present("游戏")
        self.assertFalse(self.hud.is_folded)
        self.assertEqual(self.hud.settings(), state)

    def test_switching_and_clearing_results(self):
        self.present("配卡", loadout=Loadout(32047, 15561, 3150, 3225, notes=1246))
        self.assertIn("1,120", self.labels())
        self.click("5%")
        self.assertIn("1,089", self.labels())
        self.present("配卡")
        self.assertNotIn("1,089", self.labels())
        self.click("库存")
        self.click("整理")
        self.click("+10")
        self.assertEqual(self.hud.quantity, 60)
        self.click("缺口")
        self.assertIn("第三章", self.labels())
        self.present("选曲", "当前曲目  ·  当前回想")
        self.assertEqual(self.hud.active, "库存")
        self.click("跟随")
        self.click("点选回想，核对掉落")
        self.click("第3章")
        self.click("受众神玩弄的男人")
        self.assertIn("1–562", self.labels())
        self.present("拼豆", key="0.2", plan=TASKS["0.2"]["plan"])
        self.assertFalse(self.hud.which)
        self.click("下一步")
        self.assertEqual(self.guide.step, 1)
        self.click("全部落点")
        self.assertTrue(self.guide.full)
        self.click("隐藏标记")
        self.assertFalse(self.guide.markers)
