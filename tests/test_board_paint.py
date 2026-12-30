"""离屏核对轮廓、移动预览和格级警示，不需要游戏或实机截图。"""

import unittest
from math import sqrt
from unittest.mock import patch

from PySide6.QtCore import QPointF
from PySide6.QtGui import QImage, QPainter
from PySide6.QtWidgets import QApplication

from craft import board_paint
from craft.board import Board
from craft.model import DIRS, SHAPES, cells


class Labels(QPainter):
    def drawText(self, rect, flags, text):
        self.labels.append((rect, text))
        return super().drawText(rect, flags, text)


class BoardPaintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(
            ["tests", "-platform", "offscreen"]
        )

    def test_only_cells_of_the_same_piece_share_a_seam(self):
        def pos(q, r):
            return QPointF(q, -(2 * r + q) / sqrt(3))

        for key in SHAPES:
            with self.subTest(key=key):
                path = board_paint.footprint(key)
                points = cells((key, 0, 0))
                for q, r in points:
                    self.assertTrue(path.contains(pos(q, r)))
                    for a, b in DIRS:
                        edge = pos(q + a / 2, r + b / 2)
                        self.assertEqual(path.contains(edge), (q + a, r + b) in points)
        self.assertFalse(board_paint.footprint("b8").contains(QPointF()))

    def render(self, plan, preview=None, moving=None, hover=None, hint=None, dark=True):
        board = {"map": [(0, 0, "r"), (1, -1, "")], "zones": [([(0, 0)], {})]}
        image = QImage(280, 200, QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(0)
        p = Labels(image)
        p.labels = []
        try:
            with patch(
                "craft.board_paint._warning", wraps=board_paint._warning
            ) as warn:
                board_paint.paint_editor(
                    p, board, plan, 40, (140, 100), dark, hint, preview, moving, hover
                )
        finally:
            p.end()
        self.assertEqual(len(p.labels), 1)
        box, count = p.labels[0]
        flags = []
        for call in warn.call_args_list:
            _, at, _, outside, overlap = call.args
            self.assertFalse(box.contains(at))
            flags.append((round(at.x()), round(at.y()), outside, overlap))
        return image, sorted(flags), count

    def test_preview_and_placement_flag_only_the_affected_cells(self):
        placed = [("r1", 0, 0), ("b1", 0, -1)]
        candidate = ("b2", 0, 0)
        for dark in (False, True):
            with self.subTest(dark=dark):
                before = self.render(placed, preview=candidate, dark=dark)
                after = self.render([*placed, candidate], dark=dark)
                self.assertEqual(before[1:], after[1:])
                self.assertEqual(
                    after[1], [(140, 100, False, True), (140, 146, True, True)]
                )
                self.assertEqual(after[2], "1/1")
                self.assertNotEqual(before[0], after[0])

    def test_moving_drops_just_one_copy_and_hint_is_not_a_move(self):
        move = ("r2", 0, 0)
        single = self.render([move], preview=move, moving=0, hint=move)
        self.assertEqual(single[1:], ([], "1/1"))
        copies = self.render([move, move], preview=move, moving=0)
        self.assertEqual(len(copies[1]), 2)
        shifted = self.render([move], preview=("r2", 1, -1), moving=0)
        self.assertEqual(shifted[1:], ([(220, 146, True, False)], "0/1"))
        self.assertEqual(self.render([move], moving=0)[1:], ([], "1/1"))
        self.assertEqual(self.render([], hint=move)[1:], ([], "0/1"))
        self.assertNotEqual(self.render([move])[0], self.render([move], hover=0)[0])

    def test_board_uses_drag_preview_only_in_the_editor(self):
        with patch("craft.board.paint_editor", wraps=board_paint.paint_editor) as paint:
            for editable in (False, True):
                b = Board(editable)
                b.load(39, [("b8", 0, 0)])
                b.resize(400, 300)
                b.cursor_hex = (1, 0)
                b.moving_index = 0
                b.grab_hex = (0, 0)
                self.assertFalse(b.grab().isNull())
                b.deleteLater()
            paint.assert_called_once()
            self.assertEqual(paint.call_args.args[-3:], (("b8", 1, 0), 0, None))
