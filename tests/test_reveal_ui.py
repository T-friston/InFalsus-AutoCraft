"""用低分辨率文字特征和色块合成界面，不访问游戏或存档。"""

import unittest

from PIL import Image

from craft import reveal_ui as ui


def scene(*marks):
    im = Image.new("RGB", (1280, 720), "#111519")
    for box, width, code in marks:
        left, top, right, bottom = box
        text = Image.new("L", (width, len(code) // width))
        text.putdata([int(c, 16) * 17 for c in code])
        im.paste(text.resize((right - left, bottom - top)), box)
    return im


def scaled(im, height):
    raw = im.resize((height * 16 // 9, height), Image.Resampling.BILINEAR)
    return raw.resize(im.size, Image.Resampling.BILINEAR)


class RevealUiTests(unittest.TestCase):
    def test_five_colors_and_scale(self):
        for color in ("#fc3456", "#fad329", "#26efac", "#35caff", "#bc65f5"):
            board = scene(ui._MODE)
            board.paste(color, (313, 16, 339, 41))
            reward = scene(ui._COMPLETE)
            reward.paste(color, (627, 547, 653, 568))
            reward.paste("white", (491, 612, 551, 649))
            for height in (720, 1080, 1440, 2160):
                with self.subTest(color=color, height=height):
                    self.assertTrue(ui.is_exploring(scaled(board, height)))
                    self.assertTrue(ui.is_complete(scaled(reward, height)))
            self.assertFalse(ui.is_confirm(board))
            self.assertFalse(ui.is_confirm(reward))
            self.assertFalse(ui.is_exploring(reward))
            self.assertFalse(ui.is_complete(board))

    def test_crafting_tab_or_missing_mode_rejected(self):
        im = scene(ui._MODE)
        self.assertFalse(ui.is_exploring(im))
        im.paste("white", (310, 13, 342, 44))
        im.paste("white", (268, 18, 292, 40))
        self.assertFalse(ui.is_exploring(im))
        im.paste("black", (268, 18, 292, 40))
        im.paste("black", ui._MODE[0])
        self.assertFalse(ui.is_exploring(im))

    def test_confirmation_requires_title_question_and_both_buttons(self):
        marks = (ui._CONFIRM, ui._QUESTION, ui._BACK, ui._OK)
        im = scene(*marks)
        self.assertFalse(ui.is_confirm(im))
        im.paste("white", (714, 374, 771, 403))
        for height in (720, 1080, 1440, 2160):
            with self.subTest(height=height):
                frame = scaled(im, height)
                self.assertTrue(ui.is_confirm(frame))
                self.assertFalse(ui.is_exploring(frame))
                self.assertFalse(ui.is_complete(frame))
        for box, _, _ in marks:
            with self.subTest(missing=box):
                other = im.copy()
                other.paste("black", box)
                self.assertFalse(ui.is_confirm(other))

    def test_reward_requires_book_banner_and_title(self):
        im = scene(ui._COMPLETE)
        im.paste("white", (629, 549, 651, 565))
        self.assertFalse(ui.is_complete(im))
        im.paste("white", (495, 616, 547, 645))
        for box in ((629, 549, 651, 565), ui._COMPLETE[0]):
            other = im.copy()
            other.paste("black", box)
            self.assertFalse(ui.is_complete(other))

    def test_invalid_frame(self):
        for im in (Image.new("RGB", (1920, 1080)), Image.new("L", (1280, 720))):
            for check in (ui.is_exploring, ui.is_confirm, ui.is_complete):
                self.assertFalse(check(im))
