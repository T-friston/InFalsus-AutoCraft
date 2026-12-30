"""用合成卡片行和配方表测试快照，不读写实际存档。"""

import struct
import unittest
from pathlib import Path
from unittest.mock import patch

from craft.cardstock import confirmed_card, new_cards, parse_cards, read_cards
from craft.model import BOARDS


def record(ident, recipe=91, attack=140, defense=370, color=4, extra=0):
    return struct.pack("<iiii2d28xi", ident, recipe, 0, color, attack, defense, extra)


def snapshot(*rows, capacity=4, mapping=((91, 0), (38, 13))):
    data = b"\x0a\x03\x02" + struct.pack("<i", capacity)
    data += b"".join(rows).ljust(capacity * 64, b"\0")
    data += struct.pack("<i", len(rows))
    data += b"\0" * 16 + struct.pack("<i", len(mapping))
    for recipe, board in mapping:
        code = BOARDS[board]["code"].encode()
        data += struct.pack("<iBii", recipe, 17, ~len(code), len(code))
        data += code + bytes(32)
    return data


class CardStockTests(unittest.TestCase):
    def test_growth_reordering_and_nondefault_color(self):
        a, b = record(3), record(7, 38)
        before = parse_cards(snapshot(a, b, capacity=2))
        after = parse_cards(snapshot(b, record(8), a))
        self.assertEqual(len(before), 2)
        self.assertEqual(len(after), 3)
        self.assertEqual(before[1].board, 13)
        card = confirmed_card(before, after, 0)
        self.assertEqual((card.id, card.color), (8, "b"))
        self.assertEqual((card.attack, card.defense), (140, 370))
        self.assertEqual(new_cards(before, after), (card,))
        self.assertEqual(new_cards(before, before[::-1]), ())

    def test_only_one_matching_addition_can_be_confirmed(self):
        a = record(3)
        before = parse_cards(snapshot(a))
        for rows in ((a,), (a, record(5, 38)), (a, record(4), record(5))):
            with self.assertRaises(ValueError):
                confirmed_card(before, parse_cards(snapshot(*rows)), 0)

    def test_previous_cards_must_remain_identical(self):
        before = parse_cards(snapshot(record(3), record(6)))
        for rows in (
            (record(3), record(7)),
            (record(3, extra=1), record(6), record(7)),
            (record(3), record(6, attack=120), record(7)),
            (record(3), record(6), record(4)),
        ):
            with self.assertRaises(ValueError):
                new_cards(before, parse_cards(snapshot(*rows)))
        with self.assertRaises(ValueError):
            new_cards(before, before + before)

    def test_bad_headers_counts_and_rows(self):
        good = snapshot(record(1))
        for bad in (
            b"",
            b"bad" + good[3:],
            good[:100],
            good[:-45],
            good[:-32],
            good[:-32] + struct.pack("<I", 9999) + bytes(28),
            good[:3] + bytes(4) + good[7:],
            good[:263] + struct.pack("<i", 5) + good[267:],
            good[:263] + bytes(4) + good[267:],
            snapshot(record(1), record(1)),
            snapshot(record(0)),
            snapshot(record(1, recipe=99)),
            snapshot(record(1, color=6)),
            snapshot(record(1, attack=float("nan"))),
            snapshot(record(1, defense=float("inf"))),
            snapshot(record(1, defense=0)),
            snapshot(record(1, attack=10.5)),
            snapshot(record(1), mapping=((91, 0), (91, 13))),
            snapshot(record(1), mapping=((91, 0), (38, 0))),
        ):
            with self.assertRaises(ValueError):
                parse_cards(bad)

    def test_reject_unstable_snapshot(self):
        data = snapshot(record(1))
        with (
            patch.object(Path, "stat") as stat,
            patch.object(Path, "read_bytes", side_effect=[data, data, data, b""]),
        ):
            stat.return_value.st_size = len(data)
            self.assertEqual(read_cards("savestate_V6.sav"), parse_cards(data))
            with self.assertRaisesRegex(ValueError, "正在存盘"):
                read_cards("savestate_V6.sav")
            with self.assertRaises(ValueError):
                read_cards("other.sav")
