"""仅用合成记录和公开机制测试，不包含存档或游戏画面。"""

import struct
import unittest

from PIL import Image

from craft.companion import FARMS
from craft.encounter import Loadout, advice, analyze, forecast, recommend, song_screen
from craft.model import TASKS
from craft.planning import materials
from craft.recall import POOLS, drops, gives, match_recall
from craft.stock import KINDS, Stock, parse_stock


def sample(rows):
    header = b"\x02\x02" + struct.pack("<I", 16)
    body = b"".join(
        struct.pack("<IIII", (kind << 12) + (potency << 2) + flags, tag, 0, count)
        for kind, potency, count, flags, tag in rows
    )
    return header + body.ljust(256, b"\x00") + struct.pack("<I", len(rows))


class InventoryTests(unittest.TestCase):
    def test_slots(self):
        data = sample(
            [
                (1, 13, 3, 3, 0),
                (16, 865, 2, 3, 0),
                (32, 998, 3, 3, 0),
                (40, 65, 5, 0, 0),
                (30, 22, 1, 3, 6),
            ]
        )
        s = parse_stock(data)
        self.assertEqual(len(s.counts), 40)
        self.assertEqual(sum(s.counts.values()), 14)
        self.assertEqual([r[0] for r in s.rows], ["r1", "r4", "r8", "p8", "p6"])
        self.assertEqual([r[3] for r in s.rows], [False, False, False, True, True])

    def test_ambiguous_and_truncated(self):
        row = (1, 1, 1, 3, 0)
        data = sample([row])
        for invalid in (
            data[:-1],
            data + data,
            sample([row, row]),
            sample([(41, 9, 1, 3, 0)]),
            sample([(1, 3, 10000, 3, 0)]),
            sample([(1, 0, 3, 3, 0)]),
        ):
            with self.assertRaises(ValueError):
                parse_stock(invalid)

    def test_spare_only(self):
        count = materials(TASKS)["r1"]
        s = Stock(
            (
                ("r1", 4, 13 + count, False),
                ("r1", 2, 9, True),
                ("r8", 1, 99, False),
                ("g2", 750, 40, False),
            )
        )
        self.assertEqual(s.organize(TASKS, 50), {("r1", 4): 3})
        self.assertEqual(s.organize(TASKS, 2), {("r1", 4): 2})
        self.assertEqual(s.organize(TASKS, 0), {})
        self.assertEqual(s.summary(TASKS)[2]["r1"], 0)
        self.assertEqual(s.summary(TASKS)[2]["g3"], materials(TASKS)["g3"])

    def test_recall_ranges(self):
        self.assertEqual(len(POOLS), 31)
        for k in KINDS:
            self.assertTrue(gives(FARMS[k[0]], k))
        self.assertFalse(gives("欠缺热情的漫步", "r8"))
        self.assertTrue(gives("欠缺热情的漫步", "b6"))
        self.assertFalse(gives("无常的风暴", "r4"))
        self.assertIn("1–999", drops("无常的风暴"))
        self.assertIn("黄 1–3", drops("内心的光芒"))


class ForecastTests(unittest.TestCase):
    def test_connect(self):
        cfg = Loadout(32047, 15561, 3150, 3225, notes=1246)
        z = forecast(cfg)
        self.assertEqual((z.score, z.limit, z.misses), (10063345, 1227, 1120))
        self.assertEqual(forecast(cfg, 5).misses, 1089)
        self.assertLess(forecast(cfg, 10).misses, forecast(cfg, 5).misses)

    def test_plain_advice(self):
        v = Loadout(32047, 15561, 3150, 3225, notes=1246)
        a = advice(v)
        self.assertEqual(a.title, "预计轻松获胜")
        self.assertIn("不用换卡", a.action)
        self.assertEqual((a.target_attack, a.target_defense), (3585, 4415))
        self.assertGreater(advice(v, break_pct=20).target_defense, a.target_defense)
        self.assertIn("保留", recommend(v, a))
        weak = Loadout(
            700,
            120,
            100,
            500,
            slots=((100, 20), (130, 30), (210, 10), (150, 30), (110, 30)),
        )
        self.assertIn("第 3 张防御最低", recommend(weak, advice(weak)))
        no_slots = Loadout(300, 700, 100, 500)
        self.assertIn("攻击更高", recommend(no_slots, advice(no_slots)))
        self.assertNotIn("第", recommend(no_slots, advice(no_slots)))
        self.assertEqual(advice(Loadout(300, 100, 100, 500)).title, "攻防都需要加强")
        self.assertEqual(advice(Loadout(700, 100, 100, 500)).defense, "不足")

    def test_strict_survival(self):
        self.assertEqual(forecast(Loadout(100, 200, 100, 50, notes=100)).misses, 24)
        self.assertLess(forecast(Loadout(100, 100, 100, 50)).misses, 0)
        self.assertEqual(forecast(Loadout(100, 200, 100, 100)).misses, 0)
        self.assertLess(forecast(Loadout(100, 200, 100, 101)).misses, 0)
        self.assertRaises(ValueError, forecast, Loadout(0, 1, 1, 1))

    def test_unknown_song_and_empty_screen(self):
        self.assertEqual(forecast(Loadout(80, 400, 50, 40)).misses, 5000)
        im = Image.new("RGB", (1280, 720))
        self.assertIsNone(analyze(im))
        self.assertIsNone(song_screen(im))
        self.assertFalse(match_recall(im))
