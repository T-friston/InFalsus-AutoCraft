"""只用模拟鼠标和合成库存测试清理，不接触本机游戏。"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from craft.cleaner import Cleaner, backup, check_page, validate_order
from craft.encounter import Loadout, battle_lines
from craft.model import TASKS
from craft.planning import materials
from craft.stock import Stock, pick_stacks


class CleanupTests(unittest.TestCase):
    def setUp(self):
        self.first = ("r1", 20, 3, False)
        self.second = ("b4", 20, 5, False)
        self.third = ("b4", 60, 1, False)
        self.keep = (("r1", 751, 10, False), ("b4", 750, 15, False))
        self.stock = Stock((self.first, self.second, self.third, *self.keep))

    def test_whole_stacks_and_surplus(self):
        self.assertEqual(pick_stacks(self.stock, [], 5), (self.second,))
        self.assertEqual(pick_stacks(self.stock, [], 4), (self.first, self.third))
        self.assertEqual(pick_stacks(self.stock, [], 7), (self.second, self.third))
        self.assertEqual(pick_stacks(self.stock, [], 2), (self.third,))
        self.assertEqual(pick_stacks(self.stock, [], 0), ())
        self.assertEqual(pick_stacks(self.stock, [], 8), (self.second, self.first))
        self.assertEqual(validate_order(self.stock, set(TASKS), (self.third,)), 1)
        for rows in [(), (self.keep[0],), (self.first, self.first)]:
            with self.assertRaises(ValueError):
                validate_order(self.stock, set(TASKS), rows)

    def test_protect_progress_and_duplicates(self):
        protected = materials(TASKS)["r1"] + 10
        s = Stock(
            (
                self.first,
                ("r1", 800, protected - 1, False),
                ("b4", 21, 40, True),
                ("r7", 1, 15, False),
            )
        )
        self.assertFalse(pick_stacks(s, TASKS, 100))
        self.assertFalse(pick_stacks(Stock((*s.rows, ("r1", 20, 5, True))), [], 3))
        self.assertFalse(
            pick_stacks(
                Stock(
                    tuple(("r1", i, 1, True) for i in range(1, 49))
                    + (("r1", 52, 1, False), *self.keep)
                ),
                [],
                1,
            )
        )

    def test_backup_rejects_stale_read(self):
        with (
            TemporaryDirectory() as td,
            patch("craft.cleaner.parse_stock", return_value=self.stock),
            patch("craft.cleaner.read_progress", return_value=set()),
        ):
            root = Path(td)
            file = root / "savestate_V6.sav"
            file.write_bytes(b"sample")
            self.assertEqual(
                backup(file, root / "save", self.stock, set()).read_bytes(), b"sample"
            )
            with self.assertRaises(ValueError):
                backup(file, root / "save", Stock(()), set())
            self.assertEqual(file.read_bytes(), b"sample")

    def test_fail_closed_and_no_retry(self):
        player = Mock()
        player.prepare.return_value = (None, None)
        player.capture_stock.return_value = (None, None)
        with (
            patch("craft.cleaner.check_slots"),
            patch("craft.cleaner.check_page"),
            patch("craft.cleaner.read_stock", return_value=self.stock),
            patch("craft.cleaner.ui") as ui,
        ):
            ui.active_color.return_value = "r"
            ui.center.return_value = (247, 100)
            for check, prompt, expected in [
                (False, True, 0),
                (True, False, 0),
                (True, True, 1),
            ]:
                player.reset_mock()
                ui.checked.return_value = check
                ui.prompt.return_value = prompt
                with self.assertRaises(InterruptedError):
                    Cleaner.one_color(player, "file", self.stock, "r", (self.first,))
                self.assertEqual(
                    sum(c.args[:2] == (786, 412) for c in player._press.call_args_list),
                    expected,
                )

    def test_extra_selection_cannot_pass(self):
        with patch("craft.cleaner.ui") as ui:
            ui.active_color.return_value = "r"
            ui.total.return_value = sum(self.stock.counts.values())
            ui.checked.side_effect = lambda im, i: i in (0, 1)
            ui.selected.return_value = 1
            with self.assertRaises(InterruptedError):
                check_page(None, None, self.stock, "r", {0})
            ui.checked.side_effect = lambda im, i: i == 0
            ui.selected.return_value = 2
            with self.assertRaises(InterruptedError):
                check_page(None, None, self.stock, "r", {0})
            ui.selected.return_value = 1
            check_page(None, None, self.stock, "r", {0})
            ui.total.return_value -= 1
            with self.assertRaises(InterruptedError):
                check_page(None, None, self.stock, "r", {0})

    def test_stop_if_save_changed_between_colors(self):
        player = Mock()
        player.bounds = (0, 0, 2560, 1440)
        after = Stock((self.first, self.third, *self.keep))
        player.one_color.return_value = after
        with (
            patch("craft.cleaner.backup"),
            patch("craft.cleaner.read_progress", return_value=set(TASKS)),
            patch("craft.cleaner.read_stock", return_value=self.stock),
            self.assertRaisesRegex(InterruptedError, "5 / 8"),
        ):
            Cleaner.execute(
                player,
                "file",
                "folder",
                self.stock,
                set(TASKS),
                (self.second, self.first),
                player.bounds,
            )
        player.one_color.assert_called_once()

    def test_wrong_stack_with_right_total_never_counts_as_success(self):
        player = Mock()
        changed = Stock((self.second, ("b4", 61, 1, False), *self.keep))
        with (
            patch("craft.cleaner.ui") as ui,
            patch(
                "craft.cleaner.read_stock",
                side_effect=[self.stock, self.stock, changed],
            ),
        ):
            ui.active_color.return_value = "r"
            ui.center.return_value = (247, 100)
            with self.assertRaisesRegex(InterruptedError, "无法核实"):
                Cleaner.one_color(player, "file", self.stock, "r", (self.first,))
            self.assertEqual(
                sum(c.args[:2] == (786, 412) for c in player._press.call_args_list), 1
            )

    def test_summary(self):
        result, score, count = battle_lines(
            Loadout(32047, 15561, 3150, 3225, notes=1246)
        )
        self.assertIn("能赢", result)
        self.assertIn("10,063,345", score)
        self.assertIn("1,120", count)
        self.assertIn("占比", battle_lines(Loadout(32047, 15561, 3150, 3225))[2])
        self.assertIn("差 1 防御", battle_lines(Loadout(300, 150, 150, 200))[2])
        self.assertIn("差 10 攻击", battle_lines(Loadout(190, 250, 150, 200))[1])
