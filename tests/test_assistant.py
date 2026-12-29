import unittest
from unittest.mock import Mock, patch

from PIL import Image

from craft.automatic import STATES, QueuePlayer, matches, planned
from craft.model import TASKS, evaluate, route
from craft.planning import battle, cleanup, materials


class AssistantTests(unittest.TestCase):
    def test_early_mastery(self):
        done = {"0.1", "4.1", "4.2"}
        self.assertEqual(
            planned(["0.1", "0.2", "0.3", "1.1"], done), ["0.2", "0.3", "1.1"]
        )
        with self.assertRaises(ValueError):
            planned(["1.1"], done)
        stats, need, _ = evaluate(1, TASKS["1.1"]["plan"])
        self.assertEqual((stats["atk"], stats["def"], stats["slots"]), (300, 300, 1))
        self.assertEqual(need, (4, 0, 0, 1))

    def test_recipe_layouts(self):
        im = Image.new("RGB", (1280, 720))
        im.paste((234, 234, 234), (307, 16, 396, 42))
        im.paste("white", (35, 81, 121, 108))
        self.assertFalse(matches(im, "大卡片"))
        im.paste("white", (726, 619, 774, 665))
        self.assertTrue(matches(im, "大卡片"))
        self.assertFalse(matches(im, "配方"))
        im.paste("black", (35, 81, 121, 108))
        im.paste("white", (35, 505, 121, 532))
        im.paste("red", (350, 501, 385, 534))
        self.assertTrue(matches(im, "配方"))
        self.assertFalse(matches(im, "大卡片"))

    def test_tutorial_does_not_confirm_card(self):
        im = Image.new("RGB", (1280, 720))
        im.paste("white", (160, 313, 1120, 436))
        im.paste("white", (1052, 634, 1242, 680))
        im.paste("white", (1199, 28, 1255, 76))
        player = QueuePlayer.__new__(QueuePlayer)
        player.capture = Mock(return_value=im)
        player._press = Mock()
        player.u = Mock()
        player.log = player.guard = player.wait = Mock()
        with self.assertRaises(InterruptedError):
            player.confirm_card()
        player.u.keybd_event.assert_not_called()
        with patch(
            "craft.automatic.title_matches",
            side_effect=lambda im, name: name == "最终确认",
        ):
            self.assertFalse(matches(im, "最终确认"))
            with self.assertRaises(InterruptedError):
                player.confirm_card()
        self.assertEqual(player.u.keybd_event.call_count, 8)
        player._press.assert_not_called()

    def test_frontier(self):
        keys = list(route())
        self.assertEqual(planned(keys, set(keys[:31])), keys[31:])
        self.assertEqual(planned(keys, set(keys)), [])
        with self.assertRaises(ValueError):
            planned(["0.2"], set())

    def test_board_entry_retry(self):
        im = Image.new("RGB", (1280, 720))
        im.paste((234, 234, 234), (307, 16, 396, 42))
        im.paste("white", (35, 505, 121, 532))
        im.paste("red", (350, 501, 385, 534))
        im.paste("white", (909, 390, 1097, 445))
        p = QueuePlayer.__new__(QueuePlayer)
        p.log = p.move = p.wait = Mock()
        p.capture = Mock(return_value=im)
        p.until = Mock(side_effect=[("配方", im), ("棋盘", None)])
        p._press = Mock()
        p.open_board()
        self.assertEqual(p._press.call_count, 2)
        p._press.reset_mock()
        p.until = Mock(side_effect=[("配方", im), InterruptedError()])
        p.capture = Mock(side_effect=[im, Image.new("RGB", im.size)])
        with self.assertRaises(InterruptedError):
            p.open_board()
        p._press.assert_called_once()

    def test_stock(self):
        self.assertEqual(sum(materials(["0.1", "0.1"]).values()), 3)
        stock = {"r1": [5, 10, 16, 888], "b1": [5, 8, 7, 750, 999], "y7": [2] * 10}
        self.assertEqual(cleanup(stock, {"r1": 1}, 1, 1), {("b1", 5): 1})
        self.assertEqual(sum(cleanup(stock, {"r1": 1}, 30, 1).values()), 5)

    def test_break(self):
        self.assertEqual(battle(100, 100, 100, 50, 100, 0, 0)["limit"], -1)
        self.assertEqual(battle(100, 104, 100, 50, 100, 0, 0)["limit"], 0)
        self.assertEqual(battle(100, 105, 100, 50, 100, 0, 1)["left"], 1)
        self.assertEqual(battle(100, 105, 100, 200, 100, 0, 0)["cap"], -1)
        self.assertEqual(battle(20000, 14000, 11500, 22000, 1000, 30, 25)["limit"], 54)
        with self.assertRaises(ValueError):
            battle(1, 2, 3, 4, 5, 4, 4)

    def test_unknown_screen(self):
        im = Image.new("RGB", (1280, 720))
        self.assertFalse(any(matches(im, k) for k in STATES))
        player = QueuePlayer.__new__(QueuePlayer)
        player.capture = Mock(return_value=im)
        player._press = Mock()
        with self.assertRaises(InterruptedError):
            player.action("最终确认", 1145, 657, 0.1)
        with (
            patch("craft.automatic.read_progress", return_value=set()),
            self.assertRaises(InterruptedError),
        ):
            player.finish("0.1", "fake")
        player._press.assert_not_called()

    def test_already_done(self):
        player = QueuePlayer.__new__(QueuePlayer)
        player.log = Mock()
        player.locate = Mock()
        with patch("craft.automatic.read_progress", return_value={"0.1"}):
            player.execute(["0.1"], "fake")
        player.locate.assert_not_called()
