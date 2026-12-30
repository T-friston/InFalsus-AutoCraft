"""用合成配方行、棋盘和翻页动作验证找卡，全程不调用桌面接口。"""

import unittest
from unittest.mock import Mock, patch

from PIL import Image

from craft.automatic import STATES, QueuePlayer, recipe_order, recipe_row
from craft.model import BOARDS, TASKS, index, project, route, skills_ready

# 角色图标区域的平均颜色，覆盖普通蓝卡与容易被当作绿卡的亮蓝卡。
ICONS = {
    "r": (184, 95, 108),
    "y": (155, 153, 102),
    "g": (69, 141, 130),
    "b": (64, 131, 155),
    "p": (140, 94, 154),
}


def recipe(cards):
    im = Image.new("RGB", (1280, 720))
    im.paste((234, 234, 234), (307, 16, 396, 42))
    im.paste("white", (35, 505, 121, 532))
    im.paste("red", (350, 501, 385, 534))
    im.paste("white", (909, 390, 1097, 445))
    for slot, i in enumerate(cards):
        x = 135 + slot * 100
        icon = (100, 173, 196) if i == 5 else ICONS[BOARDS[i]["color"]]
        im.paste(icon, (x - 38, 587, x - 25, 604))
        im.paste((5 * i, 90, 120), (x - 24, 570, x + 38, 665))
    return im


def board(i):
    im = Image.new("RGB", (1280, 720))
    im.paste("white", (266, 16, 298, 40))
    palette = {
        "r": "#c71838",
        "y": "#bfab04",
        "g": "#08a481",
        "b": "#0876cb",
        "p": "#9521cb",
    }
    for q, r, c in BOARDS[i]["map"]:
        if c:
            x, y = project(q, r)
            im.paste(palette[c], (x - 6, y - 6, x + 7, y + 7))
    return im


class OfflinePlayer(QueuePlayer):
    def __init__(self, cards, pg=0):
        self.pages = [cards[n : n + 11] for n in range(0, len(cards), 11)]
        self.images = [recipe(page) for page in self.pages]
        self.pg = pg
        self.cache = {}
        self.moves = []
        self.opened = []
        self.current = None
        self.zoom_out = Mock()
        self.wait = Mock()

    def capture(self):
        return self.current or self.images[self.pg]

    def _press(self, x, y, delay):
        if (x, y) in ((48, 630), (1231, 631)):
            step = 1 if x == 1231 else -1
            self.moves.append(step)
            self.pg = min(len(self.pages) - 1, max(0, self.pg + step))
        elif y == 618 and x in range(135, 1140, 100):
            self.selected = self.pages[self.pg][(x - 135) // 100]
        else:
            raise AssertionError((x, y))

    def open_board(self):
        self.opened.append(self.selected)
        self.current = board(self.selected)

    def leave_board(self):
        self.current = None


class LocateTests(unittest.TestCase):
    def test_all_boards_from_every_page(self):
        cards = list(range(len(BOARDS)))
        p = OfflinePlayer(cards)
        for start in range(len(p.pages)):
            for i in cards:
                p.pg = start
                p.moves.clear()
                p.opened.clear()
                p.cache.clear()
                with self.subTest(i=i, start=start):
                    p.locate(i)
                    self.assertEqual(p.opened, [i])
                    self.assertEqual(len(p.moves), abs(i // 11 - start))
                p.leave_board()

    def test_last_page_with_overlap(self):
        p = OfflinePlayer(list(range(42)), pg=2)
        p.pages[-1] = list(range(31, 42))
        p.images[-1] = recipe(p.pages[-1])
        p.locate(41)
        self.assertEqual(p.opened, [41])
        self.assertEqual(p.moves, [1])

    def test_role_filter(self):
        cards = [2, 6, 8, 16, 19, 20, 31, 36, 37]
        p = OfflinePlayer(cards)
        p.locate(19)
        self.assertEqual(p.opened, [19])
        self.assertEqual(p.moves, [])

    def test_partial_unlocks_and_unknown_icon(self):
        p = OfflinePlayer([4, 0, 3, 2])
        p.images[0].paste("white", (397, 587, 410, 604))
        self.assertEqual(recipe_order(recipe_row(p.capture())), ())
        p.locate(2)
        self.assertEqual(p.opened, [2])

    def test_reordered_cards_with_identical_colors_and_stale_cache(self):
        cards = list(range(11))
        p = OfflinePlayer(cards)
        p.locate(0)
        p.leave_board()
        # 同色卡换位，整行颜色和缓存均无法区分，必须核对实际棋盘。
        p.pages[0][:2] = [1, 0]
        p.locate(0)
        self.assertEqual(p.opened, [0, 1, 0])
        self.assertEqual(p.cache[0][1], 235)

    def test_filter_change_does_not_skip_earlier_page(self):
        p = OfflinePlayer([19, 13, 7])
        p.cache[19] = (recipe_row(recipe(range(11, 22))), 935)
        p.locate(19)
        self.assertEqual(p.opened, [19])

    def test_non_default_sort_across_pages(self):
        p = OfflinePlayer(list(reversed(range(20))), pg=1)
        p.locate(3)
        self.assertEqual(p.opened[-1], 3)
        self.assertEqual(p.pg, 1)
        self.assertTrue(all(BOARDS[j]["color"] == "y" for j in p.opened))

    def test_unavailable_or_unexplored(self):
        for hidden in (False, True):
            with self.subTest(hidden=hidden):
                p = OfflinePlayer([0, 4, 1] if hidden else [0, 4])
                if hidden:
                    p.images[0].paste("black", (909, 390, 1097, 445))
                with self.assertRaises(InterruptedError):
                    p.locate(1)
                self.assertEqual(p.cache, {})
                self.assertIsNone(p.current)

    def test_strict_board_score_and_empty_board_check(self):
        p = OfflinePlayer(list(range(11)))
        with (
            patch("craft.automatic.board_score", return_value=0.82),
            self.assertRaises(InterruptedError),
        ):
            p.locate(2)
        self.assertEqual(p.cache, {})
        self.assertIsNone(p.current)
        with (
            patch("craft.automatic.check_board", side_effect=ValueError("未清空")),
            self.assertRaisesRegex(ValueError, "未清空"),
        ):
            p.locate(2)
        self.assertEqual(p.cache, {})
        self.assertIsNotNone(p.current)

    def test_full_queue_with_simulated_crafting_and_progress(self):
        # 配方、翻页和制成前检查走真实代码。游戏画面和精通进度均在内存中模拟。
        player = OfflinePlayer(list(range(len(BOARDS))))
        done = set()
        order = list(route())
        player.log = Mock()

        def placed(i, plan, center):
            key = order[len(done)]
            self.assertEqual(i, player.selected)
            self.assertTrue(skills_ready(key, done))
            self.assertEqual(plan, TASKS[key]["plan"])
            self.assertEqual(center, TASKS[key]["center"])
            box, _, ref = STATES["棋盘"]
            tag = Image.frombytes("L", (16, 4), bytes.fromhex(ref))
            im = player.current
            im.paste(tag.resize((61, 23)), box)
            im.paste("white", (1089, 505, 1250, 539))
            im.paste("white", (1052, 513, 1072, 532))
            x = 157 + 20 * (int(key.split(".")[1]) - 1)
            im.paste("white", (x - 7, 172, x + 7, 187))

        def submitted():
            done.add(order[len(done)])
            player.leave_board()

        player.run = placed
        player.confirm = Mock(side_effect=submitted)

        def action(name, *args):
            if name not in ("已获得", "精通完成"):
                QueuePlayer.action(player, name, *args)

        player.action = action
        player.until = Mock(
            side_effect=lambda *names: (
                ("精通完成", None)
                if names == ("精通完成",)
                else QueuePlayer.until(player, *names)
            )
        )
        with (
            patch("craft.automatic.read_progress", side_effect=lambda file: set(done)),
            patch(
                "craft.automatic.read_fog",
                return_value=dict.fromkeys(range(len(BOARDS)), frozenset()),
            ),
        ):
            player.execute(order, None)
            player.execute(order, None)
        self.assertEqual(done, set(TASKS))
        self.assertEqual(player.confirm.call_count, 85)
        self.assertEqual(player.opened, [index(k) for k in order])
