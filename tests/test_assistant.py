import unittest
from unittest.mock import Mock, patch

from PIL import Image

from craft.automatic import STATES, QueuePlayer, matches, planned
from craft.model import route
from craft.planning import battle, cleanup, materials


class AssistantTests(unittest.TestCase):
    def test_frontier(self):
        keys = list(route())
        self.assertEqual(planned(keys, set(keys[:31])), keys[31:])
        self.assertEqual(planned(keys, set(keys)), [])
        with self.assertRaises(ValueError):
            planned(["0.2"], set())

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
