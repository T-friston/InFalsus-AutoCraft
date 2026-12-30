"""用 Qt 离屏事件测试拼豆工坊，不连接游戏。"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from craft.model import project
from craft.workbench import Studio

LEFT = Qt.MouseButton.LeftButton
RIGHT = Qt.MouseButton.RightButton


class BoardDragTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(
            ["tests", "-platform", "offscreen"]
        )
        if cls.app.platformName() != "offscreen":
            raise unittest.SkipTest("需要 Qt 离屏平台")

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        with patch.object(Studio, "ping"):
            self.win = Studio(Path(folder.name) / "draft.json")
        self.win.timer.stop()
        self.win.tab(1)
        # 离屏窗口也要获得焦点，才能触发 Studio 的 Esc 快捷键。
        self.win.show()
        self.app.processEvents()
        self.board = self.win.board

    def tearDown(self):
        self.win.close()
        self.win.guide.panel.deleteLater()
        self.win.guide.deleteLater()
        self.win.deleteLater()
        self.app.processEvents()

    def at(self, q, r):
        return QPoint(*project(q, r, *self.board.coords()))

    def place(self, key, q=0, r=0):
        self.win.choose(key)
        QTest.mouseClick(self.board, LEFT, pos=self.at(q, r))

    def drag(self, start, end, escape=False):
        before = self.win.plan.copy()
        QTest.mousePress(self.board, LEFT, pos=start)
        try:
            QTest.mouseMove(self.board, end)
            self.assertEqual(self.win.plan, before)
            self.assertEqual(self.board.plan, before)
            if escape:
                QTest.keyClick(self.board, Qt.Key.Key_Escape)
        finally:
            QTest.mouseRelease(self.board, LEFT, pos=end)

    def test_hover_click_overlap_and_remove_topmost(self):
        self.place("r3")
        QTest.mouseMove(self.board, self.at(1, 0))
        self.assertEqual(self.win.plan, [("r3", 0, 0)])
        self.place("b1", 1, 0)
        self.assertEqual(self.win.plan, [("r3", 0, 0), ("b1", 1, 0)])
        QTest.mouseClick(self.board, RIGHT, pos=self.at(1, 0))
        self.assertEqual(self.win.plan, [("r3", 0, 0)])

    def test_drag_noncentral_cell_preserves_offset_and_undo(self):
        self.place("r3")
        self.win.choose("g1")
        self.drag(self.at(1, 0), self.at(2, -4))
        self.assertEqual(self.win.plan, [("r3", 1, -4)])
        self.win.undo()
        self.assertEqual(self.win.plan, [("r3", 0, 0)])
        self.win.undo()
        self.assertEqual(self.win.plan, [])

    def test_cancel_by_leaving_board_or_escape(self):
        self.place("r1")
        self.drag(self.at(0, 0), QPoint(-20, -20))
        self.assertEqual(self.win.plan, [("r1", 0, 0)])
        self.drag(self.at(0, 0), self.at(1, -4), escape=True)
        self.assertEqual(self.win.plan, [("r1", 0, 0)])
        self.win.undo()
        self.assertEqual(self.win.plan, [])

    def test_hollow_center_does_not_grab_or_delete_blue_eight(self):
        self.place("r1")
        self.place("b8")
        self.drag(self.at(0, 0), self.at(1, -4))
        self.assertCountEqual(self.win.plan, [("r1", 1, -4), ("b8", 0, 0)])
        QTest.mouseClick(self.board, RIGHT, pos=self.at(0, 0))
        self.assertCountEqual(self.win.plan, [("r1", 1, -4), ("b8", 0, 0)])

    def test_drag_from_palette_uses_pressed_shape(self):
        self.win.choose("b1")
        tile = self.win.tiles[2]
        target = tile.mapFromGlobal(self.board.mapToGlobal(self.at(1, -4)))
        QTest.mousePress(tile, LEFT)
        try:
            QTest.mouseMove(tile, target)
            self.assertEqual(self.win.plan, [])
            self.assertEqual(self.board.plan, [])
        finally:
            QTest.mouseRelease(tile, LEFT, pos=target)
        self.assertEqual(self.win.plan, [("b3", 1, -4)])
        self.win.undo()
        self.assertEqual(self.win.plan, [])
