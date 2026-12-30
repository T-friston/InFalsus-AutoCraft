import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import Mock, patch

from PIL import Image

from craft.desktop import Player, arrange, can_repick, targets
from craft.model import (
    BOARDS,
    DATA,
    SHAPES,
    TASKS,
    evaluate,
    index,
    levels,
    load_plan,
    passes,
    read_progress,
    route,
    share,
    shortage,
    validate,
)
from craft.vision import check_board, color, page


class WorkshopTests(unittest.TestCase):
    def test_progression(self):
        path = list(route())
        self.assertEqual(path[0], "0.1")
        self.assertEqual(len(set(path)), 85)
        self.assertEqual({index(k) for k in path}, set(range(42)))
        self.assertEqual(len(SHAPES), 40)
        done = set()
        for k in path:
            with self.subTest(key=k):
                i = index(k)
                t = TASKS[k]
                plan = validate(i, t["plan"])
                stats, need, active = evaluate(i, plan)
                self.assertTrue(active)
                self.assertTrue(passes(k, stats))
                self.assertFalse(any(shortage(need, levels(i, done))))
                self.assertEqual(len(targets(i, plan, t["center"])), len(plan))
                self.assertEqual(load_plan(share(i, plan)), (i, plan))
                done.add(k)
        self.assertFalse(list(route(done)))

    def test_extras(self):
        for key, plan in DATA["extras"].items():
            self.assertTrue(targets(int(key), plan, TASKS[key + ".1"]["center"]))

    def test_limits(self):
        for bad in (
            [["x0", 0, 0]],
            [["r1", False, 0]],
            [["r1", 1000, 0]],
            [["r1", 0, 0]] * 61,
        ):
            with self.assertRaises(ValueError):
                validate(0, bad)
        for text in ("{}", '{"format":"ifac-1","board":true,"pieces":[]}', "x" * 16001):
            with self.assertRaises(ValueError):
                load_plan(text)
        with self.assertRaises(ValueError):
            targets(0, TASKS["0.1"]["plan"], (100, 100))

    def test_save(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "savestate_V6.sav"
            code = BOARDS[0]["code"].encode()
            raw = (
                b"\x11\x05\xff\xff\xff"
                + len(code).to_bytes(4, "little")
                + code
                + b"11111111-1111-1111-1111-111111111111"
                + bytes(20)
                + (5).to_bytes(4, "little")
            )
            p.write_bytes(raw)
            self.assertEqual(read_progress(p), {"0.1", "0.3"})
            self.assertEqual(p.read_bytes(), raw)
            for invalid in (b"", raw[:-2], raw + raw, raw[:-4] + bytes([9, 0, 0, 0])):
                p.write_bytes(invalid)
                with self.assertRaises(ValueError):
                    read_progress(p)

    def test_inventory(self):
        self.assertEqual(color((6, 45, 46), 18), "g")
        self.assertEqual(color((12, 44, 59), 18), "b")
        empty = Image.new("RGB", (1280, 720))
        self.assertFalse(any(page(empty)))
        with self.assertRaises(ValueError):
            check_board(empty, 0, (640, 360))
        for rows in ([["g1"]], [["r1", "r1"]]):
            with self.assertRaises(ValueError):
                arrange([("r1", 500, 300)], rows)

    def test_stop(self):
        player = Player.__new__(Player)
        player.stop = Event()
        player.stop.set()
        player.u = Mock()
        with self.assertRaises(InterruptedError):
            player.rect()
        with self.assertRaises(ValueError):
            player.click(1170, 520)
        player.u.mouse_event.assert_not_called()

    def test_repeat_picker_unchanged_only(self):
        from craft.desktop import same_picker

        before = Image.new("RGB", (1280, 720))
        before.paste("white", (26, 557, 50, 565))
        self.assertTrue(same_picker(before, before.copy(), 0, False))
        for box in ((118, 660, 160, 695), (182, 331, 210, 350), (620, 342, 633, 364)):
            after = before.copy()
            after.paste("white", box)
            self.assertFalse(same_picker(before, after, 0, False))
        self.assertFalse(same_picker(before, after, 3, False))

    def test_repick_guard(self):
        before = Image.new("RGB", (1280, 720))
        after = before.copy()
        with patch("craft.desktop.page", return_value=["r1"]):
            self.assertFalse(can_repick(before, after, 0, "r2"))
            self.assertTrue(can_repick(before, after, 0, "r1"))
            for box in ((26, 557, 50, 565), (178, 331, 210, 350), (600, 300, 630, 350)):
                after = before.copy()
                after.paste("white", box)
                self.assertFalse(can_repick(before, after, 0, "r1"))

    def test_verify_slot_before_hover(self):
        # 鼠标靠近粒子会触发蓝色光晕，导致第一次复核失效。
        im = Image.new("RGB", (1280, 720))
        im.paste("white", (446, 557, 470, 565))
        player = Player.__new__(Player)
        player.capture = Mock(return_value=im)
        player.click = Mock()
        player.move = Mock()

        def current_page(frame):
            _, y = player.move.call_args.args
            return [None] * 6 + ["g1" if y < 640 else None]

        with patch("craft.desktop.page", side_effect=current_page):
            player.choose(6, "g1", False, False)
        player.click.assert_called_once_with(555, 682, 0.18)

    def test_picker_retries_only_if_unchanged(self):
        im = Image.new("RGB", (1280, 720))
        ready = im.copy()
        ready.paste("white", (26, 557, 50, 565))
        player = Player.__new__(Player)
        player.move = player.wait = player.log = Mock()
        player.click = Mock()
        player.capture = Mock(side_effect=[im, im, im, ready])
        with patch("craft.desktop.page", return_value=["r1"]):
            self.assertEqual(player.choose(0, "r1", False, False)[1], 65)
        self.assertEqual(player.click.call_count, 2)
        player.click.reset_mock()
        player.capture = Mock(return_value=im)
        with (
            patch("craft.desktop.page", side_effect=[["r1"], ["p2"]]),
            self.assertRaises(InterruptedError),
        ):
            player.choose(0, "r1", False, False)
        player.click.assert_called_once()

    def test_penalties(self):
        move = TASKS["0.1"]["plan"][0]
        self.assertEqual(evaluate(0, [move, move])[1][2], len(SHAPES[move[0]]))
        self.assertEqual(
            evaluate(0, [("r1", -100, 0), ("r1", 100, 0)])[1], (2, 2, 0, 1)
        )
