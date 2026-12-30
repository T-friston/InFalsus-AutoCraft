"""只用模拟窗口、合成图像和数字笔画，不访问实际桌面、游戏或存档。"""

import ctypes as ct
import unittest
from ctypes import wintypes as wt
from threading import Event
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image, ImageDraw

from craft.automatic import STATES, challenge_lit
from craft.binview import number
from craft.desktop import Player, placed, targets
from craft.encounter import GLYPHS
from craft.model import BOARDS, TASKS, index, project
from craft.tracking import locate
from craft.vision import check_board, page

SIZES = ((1280, 720), (1920, 1080), (2560, 1440), (3840, 2160))


def window(width, height, left=-1980, top=37):
    """虚拟桌面的左上角和客户区的左上角不同，覆盖副屏负坐标。"""
    player = Player.__new__(Player)
    player.stop = Event()
    player.wait = Mock()
    player.h = 7
    u = player.u = Mock()
    u.GetAsyncKeyState.return_value = 0
    u.GetForegroundWindow.return_value = player.h
    u.IsIconic.return_value = False
    u.GetAncestor.return_value = player.h

    def client_rect(hwnd, pointer):
        rect = ct.cast(pointer, ct.POINTER(wt.RECT)).contents
        rect.right, rect.bottom = width, height
        return True

    def client_origin(hwnd, pointer):
        point = ct.cast(pointer, ct.POINTER(wt.POINT)).contents
        point.x, point.y = left, top
        return True

    u.GetClientRect.side_effect = client_rect
    u.ClientToScreen.side_effect = client_origin
    player.bounds = (left, top, left + width, top + height)
    return player


def synthetic_board():
    im = Image.new("RGB", (1280, 720), "#111519")
    # 用低分辨率特征模拟标签，其余位置由简化的色块组成。
    box, _, ref = STATES["棋盘"]
    tag = Image.frombytes("L", (16, 4), bytes.fromhex(ref))
    im.paste(tag.resize((61, 23)), box)
    im.paste("white", (266, 16, 298, 40))
    im.paste("white", (44, 97, 96, 104))
    im.paste("#c71838", (29, 72, 39, 81))
    draw = ImageDraw.Draw(im)
    palette = {"r": "#c71838", "p": "#9521cb"}
    for q, r, c in BOARDS[0]["map"]:
        if c:
            x, y = project(q, r)
            draw.ellipse((x - 9, y - 9, x + 9, y + 9), fill=palette[c])
    for x, c in ((135, "r"), (1115, "p")):
        draw.ellipse((x - 5, 677, x + 5, 687), fill=palette[c])
    return im


def glyph(d, width, height=13, ink=206):
    block = Image.new("L", (6, 7))
    block.putdata([ink if v == "#" else 26 for row in GLYPHS[d] for v in row])
    return block.resize((width, height))


class ResolutionTests(unittest.TestCase):
    def test_last_piece_disappears_and_next_page_moves_left(self):
        player = Mock()
        with patch(
            "craft.desktop.page",
            side_effect=[["r7", "y7", "y8"], ["r7", "y8"], ["r7", "y8"], ["b5", "b7"]],
        ):
            self.assertEqual(Player.find_piece(player, "y7", 0, 0), (0, 1))
            self.assertEqual(Player.find_piece(player, "y8", 0, 1), (0, 1))
            player.click.assert_not_called()
            self.assertEqual(Player.find_piece(player, "b5", 0, 1), (1, 0))
            player.click.assert_called_once()

    def test_ambiguous_or_missing_piece_aborts(self):
        for row in [["p7", "p7"], ["p6", None]]:
            player = Mock()
            with (
                patch("craft.desktop.page", return_value=row),
                self.assertRaises(InterruptedError),
            ):
                Player.find_piece(player, "p7", 0, 0)
            player.click.assert_not_called()

    def test_hover_is_not_a_placement(self):
        empty = Image.new("RGB", (1280, 720))
        after = empty.copy()
        ImageDraw.Draw(after).ellipse((631, 351, 649, 369), fill="purple")
        self.assertFalse(placed(empty, after, 640, 360))
        ImageDraw.Draw(after).rectangle((184, 333, 187, 339), fill="white")
        self.assertTrue(placed(empty, after, 640, 360))
        self.assertFalse(placed(empty, after, 480, 320))

    def test_reject_small_window_before_input(self):
        for size in ((1279, 720), (1280, 719), (1024, 576)):
            with self.subTest(size=size):
                p = window(*size)
                with self.assertRaises(ValueError):
                    p.move(640, 360)
                p.u.mouse_event.assert_not_called()

    def test_centered_game_area(self):
        for size, expected in [
            ((2400, 1080), (240, 0, 2160, 1080)),
            ((1920, 1200), (0, 60, 1920, 1140)),
            ((3440, 1440), (440, 0, 3000, 1440)),
        ]:
            with self.subTest(size=size):
                self.assertEqual(window(*size, left=0, top=0).rect(), expected)

    def test_window_change_or_cover_aborts_before_input(self):
        p = window(1920, 1080)
        p.bounds = (-1979, 37, -59, 1117)
        with self.assertRaisesRegex(InterruptedError, "窗口变化"):
            p.move(640, 360)
        p.bounds = p.rect()
        p.u.GetAncestor.return_value = 42
        with self.assertRaisesRegex(InterruptedError, "遮挡"):
            p.move(640, 360)
        p.u.mouse_event.assert_not_called()

    def test_absolute_pointer_on_virtual_desktop(self):
        for w, h in SIZES:
            with self.subTest(size=(w, h)):
                p = window(w, h)
                self.assertEqual(p.rect(), (-1980, 37, w - 1980, h + 37))
                metrics = {76: -2560, 77: -480, 78: 6400, 79: 2880}
                p.u.GetSystemMetrics.side_effect = metrics.__getitem__

                def cursor(pointer, mouse_event=p.u.mouse_event):
                    # 按虚拟屏幕反算实际收到的像素，覆盖鼠标位置复核。
                    flags, x, y, _, _ = mouse_event.call_args.args
                    self.assertEqual(flags, 0xC001)
                    point = ct.cast(pointer, ct.POINTER(wt.POINT)).contents
                    point.x = x * 6400 // 65536 - 2560
                    point.y = y * 2880 // 65536 - 480
                    return True

                p.u.GetCursorPos.side_effect = cursor
                # 实际发送到虚拟桌面的坐标要落回同一格，包含需要平移的大棋盘。
                points = [(135, 682), (640, 360), (1171, 522)]
                for key, task in TASKS.items():
                    points.extend(
                        (x, y)
                        for _, x, y in targets(index(key), task["plan"], task["center"])
                    )
                for x, y in points:
                    p.move(x, y)
                    pt = wt.POINT()
                    cursor(ct.byref(pt))
                    self.assertEqual(pt.x, -1980 + round(x * w / 1280))
                    self.assertEqual(pt.y, 37 + round(y * h / 720))

    def test_capture_and_recognition(self):
        base = synthetic_board()
        for size in SIZES:
            with self.subTest(size=size):
                player = window(*size)
                source = base.resize(size, Image.Resampling.BILINEAR)
                with patch("craft.desktop.ImageGrab.grab", return_value=source) as grab:
                    im, raw = player.capture_pair()
                grab.assert_called_once_with(player.bounds, all_screens=True)
                self.assertEqual(raw.size, size)
                self.assertEqual(im.size, (1280, 720))
                self.assertEqual(locate(im).board, 0)
                check_board(im, 0, (640, 360))
                self.assertEqual(page(im), ["r1", *([None] * 13), "p1"])
                self.assertFalse(challenge_lit(im, "0.2"))

    def test_occupied_board_and_mastery_number(self):
        im = synthetic_board()
        im.paste((135, 135, 135), (195, 352, 199, 359))
        im.paste("white", (1089, 505, 1250, 539))
        im.paste("white", (1052, 513, 1072, 532))
        im.paste("white", (173, 175, 181, 184))
        for size in SIZES:
            with self.subTest(size=size):
                src = im.resize(size, Image.Resampling.BILINEAR)
                frame = src.resize(im.size, Image.Resampling.BILINEAR)
                with self.assertRaisesRegex(ValueError, "清空棋盘"):
                    check_board(frame, 0, (640, 360))
                self.assertTrue(challenge_lit(frame, "0.2"))
                self.assertFalse(challenge_lit(frame, "0.1"))
                self.assertFalse(challenge_lit(frame, "0.3"))

    def test_small_inventory_digits(self):
        # 独立使用手绘字形，模拟 1080p 原图再放大到库存数字检查尺寸。
        for value in (60, 61, 63, 68, 76, 81, 89, 96):
            with self.subTest(value=value):
                panel = Image.new("L", (47, 19), 26)
                for i, char in enumerate(str(value)):
                    width = 5 if char == "1" else 10
                    panel.paste(glyph(int(char), width), (4 + 12 * i, 3))
                small = panel.resize((35, 14), Image.Resampling.BILINEAR)
                self.assertEqual(
                    number(np.asarray(small.resize(panel.size)), "value"), value
                )
        self.assertIsNone(number(np.zeros((19, 47), dtype=np.uint8), "value"))

    def test_quantity_and_faint_middle_digit(self):
        for count in (6, 8, 9):
            with self.subTest(count=count):
                panel = Image.new("L", (66, 19), 26)
                panel.paste(glyph(count, 11, 15, 149), (51, 2))
                self.assertIsNone(number(np.asarray(panel), "count"))
                draw = ImageDraw.Draw(panel)
                draw.line((38, 6, 47, 15), fill=149, width=2)
                draw.line((47, 6, 38, 15), fill=149, width=2)
                small = panel.resize((50, 14), Image.Resampling.BILINEAR)
                self.assertEqual(
                    number(np.asarray(small.resize(panel.size)), "count"), count
                )
        panel = Image.new("L", (47, 19), 26)
        panel.paste(glyph(1, 5), (4, 3))
        panel.paste(glyph(1, 5, ink=131), (16, 3))
        panel.paste(glyph(4, 10), (28, 3))
        self.assertEqual(number(np.asarray(panel), "value"), 114)
