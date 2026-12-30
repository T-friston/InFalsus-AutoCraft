import struct
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from craft.areas import AREA_KEYS
from craft.model import BOARDS, read_fog, read_progress


def board_points(i):
    return [(q, r) for q, r, color in BOARDS[i]["map"]]


def hexes(points):
    return struct.pack("<I", len(points)) + b"".join(
        struct.pack("<hhhh", q, r, -q - r, 0) for q, r in points
    )


def header(i):
    code = BOARDS[i]["code"].encode()
    return b"\x11\xfa\xff\xff\xff" + struct.pack("<I", len(code)) + code


def record(i, safe, fog):
    return header(i) + hexes(safe) + hexes(safe) + bytes(4) + hexes(fog)


def progress(mask):
    return b"11111111-1111-1111-1111-111111111111" + bytes(20) + struct.pack("<I", mask)


class FogTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "savestate_V6.sav"

    def test_sparse_reordered_records_and_read_only(self):
        pts = board_points(39)
        data = (
            record(39, pts[:7], pts[7:])
            + progress(2)
            + record(0, board_points(0), [])
            + progress(5)
        )
        self.path.write_bytes(data)
        fog = read_fog(self.path)
        self.assertEqual(fog, {39: frozenset(pts[7:]), 0: frozenset()})
        self.assertIsInstance(fog[39], frozenset)
        self.assertEqual(read_progress(self.path), {"0.1", "0.3", "39.2"})
        self.assertEqual(self.path.read_bytes(), data)

    def test_invalid_record_is_unknown_and_preserves_other_boards(self):
        pts = board_points(5)
        good = record(0, board_points(0), [])
        for invalid in (
            record(5, pts[:-1], []),
            record(5, pts[:-1], pts[-1:])[:-1],
            record(5, pts, pts[:1]),
            record(5, pts[2:], [pts[0], pts[1], pts[0]]),
            record(5, pts[:-1], [(300, 300)]),
            header(5) + b"\xff" * 4,
            header(5) + bytes(4) + b"\xff" * 4,
            record(5, pts, [])[:-4] + b"\xff" * 4,
            header(5),
        ):
            with self.subTest(size=len(invalid)):
                self.path.write_bytes(invalid + good)
                self.assertEqual(read_fog(self.path), {0: frozenset()})

    def test_visible_but_unactivated_zone(self):
        for i in (17, 20, 23, 27):
            with self.subTest(board=i):
                code = AREA_KEYS[i][0].encode() + b"-0000-0000-0000-000000000000"
                board = record(i, board_points(i), [])
                self.path.write_bytes(board + code + progress(1))
                self.assertFalse(read_fog(self.path, tiles_only=True)[i])
                self.assertEqual(
                    read_fog(self.path)[i],
                    frozenset(map(tuple, BOARDS[i]["zones"][0][0])),
                )
                self.path.write_bytes(board + code + code + progress(1))
                self.assertFalse(read_fog(self.path)[i])

    def test_duplicate_code_is_ambiguous(self):
        first = record(5, board_points(5), []) + progress(1)
        other = record(5, [], board_points(5)) + progress(0)
        self.path.write_bytes(first + other)
        self.assertEqual(read_fog(self.path), {})
        with self.assertRaises(ValueError):
            read_progress(self.path)

    def test_progress_does_not_depend_on_fog_layout(self):
        self.path.write_bytes(header(0) + progress(1))
        self.assertEqual(read_fog(self.path), {})
        self.assertEqual(read_progress(self.path), {"0.1"})

    def test_missing_or_unknown_recipe(self):
        self.path.write_bytes(b"")
        self.assertEqual(read_fog(self.path), {})
        unknown = header(0).replace(b"1-1-n", b"1-3-n") + progress(1)
        self.path.write_bytes(unknown + record(5, [], board_points(5)) + progress(0))
        self.assertEqual(read_fog(self.path), {5: frozenset(board_points(5))})
        with self.assertRaises(ValueError):
            read_progress(self.path)

    def test_wrong_save_version(self):
        with self.assertRaises(ValueError):
            read_fog(self.path.with_name("savestate_V5.sav"))
