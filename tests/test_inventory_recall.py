"""用模拟库存点击离屏小窗，核对按形状查询回想及返回路径。"""

import unittest
from unittest.mock import patch

from PySide6.QtCore import QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from craft.board import Guide
from craft.companion import FARMS
from craft.model import NAMES, TASKS
from craft.planning import materials
from craft.recall import POOLS, gives, sources
from craft.stock import KINDS, Stock
from craft.tracking import Frame


class SourceTests(unittest.TestCase):
    def test_all_shapes_match_pool_chapters_and_caps(self):
        for key in KINDS:
            with self.subTest(key=key):
                self.assertEqual(
                    sources(key),
                    tuple(
                        (POOLS[name][0], name, POOLS[name][1])
                        for name in POOLS
                        if gives(name, key)
                    ),
                )
                self.assertIn((3, FARMS[key[0]], 562), sources(key))
        self.assertIn((1, "返校", 133), sources("g6"))
        self.assertNotIn((1, "返校", 133), sources("g7"))
        self.assertIn((4, "断绝", 999), sources("g7"))


class InventoryRecallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(
            ["tests", "-platform", "offscreen"]
        )

    def setUp(self):
        self.guide = Guide()
        self.panel = self.guide.panel
        self.panel.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.panel.size_mode = 0
        self.area = QRect(0, 0, 1280, 720)
        self.show_stock(Stock(()))

    def tearDown(self):
        for widget in (self.panel, self.guide):
            widget.close()
            widget.deleteLater()
        self.app.processEvents()

    def show_stock(self, stock, done=()):
        self.panel.sync(stock, done)
        with patch("craft.companion.os.name", "test"):
            self.panel.present(
                Frame("", scene="粒子"), self.area, self.app.primaryScreen()
            )
        self.app.processEvents()

    def buttons(self):
        return {
            w.text(): w for w in self.panel.findChildren(QPushButton) if w.isVisible()
        }

    def click(self, text):
        QTest.mouseClick(self.buttons()[text], Qt.MouseButton.LeftButton)
        self.app.processEvents()
        self.assertTrue(self.area.contains(self.panel.geometry()))

    def labels(self):
        return [
            w.text()
            for w in self.panel.page_widget.findChildren(QLabel)
            if w.isVisible()
        ]

    def test_include_opening_cost_and_discard_stale_estimates(self):
        if __package__:
            from .fog_fixture import FOG
        else:
            from fog_fixture import FOG
        need = materials(TASKS)
        stock = Stock(tuple((k, 100, n, False) for k, n in need.items()))
        self.panel.sync(stock, set(), FOG)
        self.panel.render()
        self.assertIn("精通制卡材料齐全", self.labels())
        self.click("加上探索用量（估算）")
        for _ in range(500):
            if self.panel.estimate_job is None:
                break
            QTest.qWait(20)
        extra = self.panel.budget.extra
        self.assertFalse(self.panel.budget.pending)
        self.assertGreater(extra.total(), 0)
        self.assertEqual(self.panel.demand()[2], extra)
        self.click(f"查看全部缺料（{len(extra)} 种）")
        self.assertIn("含探索估算", " ".join(self.labels()))
        self.click("‹ 概览")
        self.click("只算精通制卡")
        self.assertFalse(self.panel.demand()[2])
        self.click("加上探索用量（估算）")
        self.show_stock(stock, TASKS)
        self.assertIsNone(self.panel.estimate_job)
        self.assertIsNone(self.panel.budget)
        self.assertFalse(self.panel.demand()[2])

    def test_single_shortage_is_directly_accessible(self):
        need = materials(TASKS)
        need["g6"] -= 1
        self.show_stock(Stock(tuple((k, 100, n, False) for k, n in need.items())))
        self.click("查看绿 6 号的掉落回想")
        self.assertIn("第三章推荐「轻描淡写的操弄」", self.labels())
        self.assertIn("只掉绿色豆子  ·  效能上限 562", self.labels())
        self.assertIn("返校", self.labels())
        self.click("下一页")
        self.assertIn("断绝", self.labels())
        self.click("‹ 返回库存概览")
        self.assertIn("查看绿 6 号的掉落回想", self.buttons())

    def test_detail_all_shapes_even_with_no_shortages(self):
        self.show_stock(Stock(()), TASKS)
        self.click("查看全部库存")
        for color, label in NAMES.items():
            self.click(label)
            for j in range(1, 9):
                key = color + str(j)
                with self.subTest(key=key):
                    self.click(label + str(j))
                    expected = sources(key)
                    farm = FARMS[color]
                    self.assertIn(f"第三章推荐「{farm}」", self.labels())
                    shown = [name for name in self.labels() if name in POOLS]
                    if "下一页" in self.buttons():
                        self.click("下一页")
                        shown.extend(name for name in self.labels() if name in POOLS)
                    self.assertEqual(shown, [n for _, n, _ in expected if n != farm])
                    self.click("‹ 返回库存明细")
                    self.assertEqual(self.panel.color, color)

    def test_shortage_page_and_live_refresh(self):
        self.click("查看全部库存")
        self.click("缺什么")
        self.click("下一页")
        key = next(k for k in self.buttons() if len(k) == 2 and k[0] in NAMES.values())
        self.click(key)
        self.click("下一页")
        self.click("说明")
        self.assertIn("查掉落回想", self.labels())
        self.click("返回当前页面")
        self.assertEqual(self.panel.page, 1)
        self.click("‹ 返回缺料清单")
        self.assertEqual(self.panel.page, 1)
        self.click(key)
        self.click("下一页")
        self.show_stock(Stock(()), TASKS)
        self.assertEqual(self.panel.page, 1)
        self.assertIn("还缺 0 颗", " ".join(self.labels()))
        self.click("‹ 返回缺料清单")
        self.assertEqual(self.panel.page, 0)
        self.assertIn("库存足够", self.labels())
