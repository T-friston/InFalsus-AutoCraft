"""只用合成文字、网格和色块测试，不读取游戏画面或存档。"""

import unittest

from PIL import Image, ImageDraw

from craft.automatic import STATES
from craft.desktop import viewport
from craft.identity import (
    _TITLES,
    _empty,
    _minimum_zoom,
    matches_identity,
    visible_score,
)
from craft.model import BOARDS, project
from craft.vision import colored_points

PALETTE = {
    "r": "#c71838",
    "y": "#bfab04",
    "g": "#08a481",
    "b": "#0876cb",
    "p": "#9521cb",
}


def screen(i, n, unit=19.2):
    b = BOARDS[i]
    im = Image.new("RGB", (1280, 720), "#111519")
    (x, y, right, bottom), _, ref = STATES["棋盘"]
    title = Image.frombytes("L", (16, 4), bytes.fromhex(ref))
    im.paste(title.resize((right - x, bottom - y)), (x, y))
    im.paste("white", (266, 16, 298, 40))
    im.paste(PALETTE[b["color"]], (28, 71, 62, 82))
    im.paste(PALETTE[b["color"]], (1091, 125, 1108, 143))
    # 用明暗特征构造测试条，独立验证宽度、行偏移和匹配阈值。
    bits = _TITLES.get(b["name"], 0x33332222222222223333333322223333)
    width = round(40 * len(b["name"]) / 3)
    glyph = Image.frombytes("1", (16, 8), bits.to_bytes(16, "big"))
    im.paste(glyph.resize((width, 12)), (43, 96))
    im.paste("white", (43, 95, 45, 96))
    im.paste("white", (41 + width, 95, 43 + width, 96))
    pen = ImageDraw.Draw(im)
    pen.rectangle((185, 333, 189, 339), outline="white")
    for q in range(-21, 22):
        for r in range(-24, 26):
            x, y = project(q, r, unit)
            if 240 < x < 1060 and 64 < y < 540:
                y1 = y + round(unit / 3**0.5)
                pen.line((x - 4, y1, x + 4, y1), fill="#607381", width=2)
    shown = []
    for q, r, c in sorted(colored_points(i), key=lambda p: (abs(p[0]) + abs(p[1]), p)):
        x, y = project(q, r, unit)
        if 240 < x < 1060 and 64 < y < 540 and len(shown) < n:
            pen.rectangle((x - 6, y - 6, x + 6, y + 6), fill=PALETTE[c])
            shown.append((q, r))
    return im, shown


class IdentityTests(unittest.TestCase):
    def test_cursor_glow_is_not_a_blue_hex(self):
        # 蓝色光晕比蓝格偏紫。即使只露出一格，也不能把光晕当作冲突色格。
        im, _ = screen(28, 1)
        x, y = project(19, -12)
        for shade in ((16, 34, 47), (30, 60, 100)):
            with self.subTest(shade=shade):
                im.paste(shade, (x - 6, y - 6, x + 7, y + 7))
                self.assertTrue(matches_identity(im, 28))
        # 同样亮度的真实蓝格在错误位置仍应拒绝，移到正确位置才能通过。
        blue = (12, 40, 57)
        im.paste(blue, (x - 6, y - 6, x + 7, y + 7))
        self.assertFalse(matches_identity(im, 28))
        im, _ = screen(28, 0)
        x, y = project(-10, 4)
        im.paste(blue, (x - 6, y - 6, x + 7, y + 7))
        self.assertTrue(matches_identity(im, 28))

    def test_zero_stroke_offset_and_zoom_after_viewport_resize(self):
        im, _ = screen(11, 40)
        # 1080p 缩小后的 0 较宽，左竖落在 x=184，x=185 只剩灰色边缘。
        pen = ImageDraw.Draw(im)
        pen.rectangle((184, 333, 189, 339), fill="#242424", outline="#b7b7b7")
        pen.line((185, 334, 185, 338), fill="#606060")
        pen.line((188, 334, 188, 338), fill="#8c8c8c")
        zoomed, _ = screen(11, 40, unit=25.0)
        for size in ((1280, 720), (2400, 1080), (2560, 1440), (3840, 2160)):
            with self.subTest(size=size):
                box = viewport(0, 0, *size)
                w, h = box[2] - box[0], box[3] - box[1]
                frame = Image.new("RGB", size)
                frame.paste(im.resize((w, h)), box)
                view = frame.crop(box).resize(im.size, Image.Resampling.BILINEAR)
                self.assertTrue(_empty(view))
                self.assertTrue(_minimum_zoom(view))
                self.assertTrue(matches_identity(view, 11))
                enlarged = zoomed.resize((w, h)).resize(
                    im.size, Image.Resampling.BILINEAR
                )
                self.assertFalse(_minimum_zoom(enlarged))

    def test_zero_requires_hollow_center_and_no_tens_digit(self):
        im, _ = screen(11, 40)
        # 即使平均效能一栏没有亮字，8、10、20 也不应误判为空盘。
        for stroke in (
            (185, 336, 189, 336),
            (181, 333, 181, 339),
            (178, 333, 182, 333, 182, 336, 178, 336, 178, 339, 182, 339),
        ):
            with self.subTest(stroke=stroke):
                occupied = im.copy()
                ImageDraw.Draw(occupied).line(stroke, fill="#aaaaaa")
                self.assertFalse(_empty(occupied))
                self.assertFalse(matches_identity(occupied, 11))

    def test_sparse_titles_exclude_every_other_recipe(self):
        for i, n in ((22, 1), (15, 4), (39, 6), (20, 40), (10, 20), (34, 40)):
            with self.subTest(card=i):
                im, shown = screen(i, n)
                self.assertEqual(len(shown), n)
                self.assertEqual(
                    [j for j in range(len(BOARDS)) if matches_identity(im, j)], [i]
                )

    def test_sparse_requires_intact_title_and_no_conflicts(self):
        im, shown = screen(15, 1)
        other, _ = screen(21, 1)  # 同色、同字数，实际卡名不同。
        im.paste(other.crop((40, 92, 225, 111)), (40, 92))
        self.assertFalse(matches_identity(im, 15))
        im, _ = screen(15, 1)
        x, y = project(*shown[0])
        im.paste("white", (x - 6, y - 6, x + 7, y + 7))
        self.assertFalse(matches_identity(im, 15))
        im, _ = screen(15, 1)
        im.paste(PALETTE["p"], (300, 100, 330, 130))
        self.assertFalse(matches_identity(im, 15))

    def test_missing_glyph_requires_board_evidence(self):
        from unittest.mock import patch

        with patch.dict(_TITLES):
            _TITLES.pop(BOARDS[29]["name"], None)
            im, _ = screen(29, 1)
            self.assertFalse(matches_identity(im, 29))
            im, _ = screen(29, 30)
            self.assertTrue(matches_identity(im, 29))

    def test_wrong_panel_moved_camera_or_used_piece(self):
        for box in (
            (369, 15, 430, 38),
            (1091, 125, 1108, 143),
            (28, 71, 62, 82),
            (183, 332, 192, 341),
            (170, 349, 203, 362),
        ):
            with self.subTest(box=box):
                im, _ = screen(22, 1)
                im.paste("white", box)
                self.assertFalse(matches_identity(im, 22))
        im, _ = screen(22, 1, unit=25.0)
        self.assertFalse(matches_identity(im, 22))
        im, _ = screen(22, 1)
        self.assertFalse(matches_identity(im.resize((1920, 1080)), 22))
        self.assertFalse(matches_identity(im.convert("L"), 22))
        self.assertFalse(matches_identity(im, -1))

    def test_visible_score_follows_moved_center_and_hidden_cells(self):
        im, shown = screen(15, 4)
        hidden = {(q, r) for q, r, _ in colored_points(15)} - set(shown)
        self.assertEqual(visible_score(im, 15, (640, 360), hidden), 1)
        self.assertEqual(visible_score(im, 15, (640, 360), hidden | set(shown)), 0)
        self.assertLess(visible_score(im, 15, (640, 360), set()), 0.5)
        shift = Image.new("RGB", im.size)
        shift.paste(im, (73, 42))
        self.assertEqual(visible_score(shift, 15, (713, 402), hidden), 1)
        self.assertLess(visible_score(shift, 15, (640, 360), hidden), 0.5)
        best = max(
            (visible_score(shift, 15, (x, y), hidden), x, y)
            for x in range(703, 724, 2)
            for y in range(392, 413, 2)
        )
        self.assertEqual(best, (1, 713, 402))
