"""不连接游戏，验证求解、只提示和应用到草稿的操作。"""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog

from craft.solve_dialog import SolveDialog
from craft.stock import Stock
from craft.workbench import Studio


class SolveDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(
            ["tests", "-platform", "offscreen"]
        )
        if cls.app.platformName() != "offscreen":
            raise unittest.SkipTest("仅离屏测试")

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        with patch.object(Studio, "ping"):
            w = Studio(Path(folder.name) / "workbench.json")
        self.w = w
        w.timer.stop()
        self.addCleanup(w.close)
        w.tab(1)
        w.select("0.1")
        w.full.setChecked(False)
        w.fog = {0: frozenset({(1, 1)})}
        w.stock = {"r1": 1, "r3": 1, "r6": 1}
        w.change([("r6", -1, 1), ("r3", 1, 0)])
        self.original = w.plan.copy()

    def start(self, apply=False):
        d = SolveDialog(self.w)
        d.show()
        d.run_button.click()
        self.wait(d)
        self.assertTrue(d.plans, d.status.text())
        self.assertEqual(self.original, self.w.plan)
        self.assertEqual(d.preview.plan, [*self.original, ("r1", 0, 2)])
        self.assertEqual(d.preview.hidden_tiles, self.w.fog[0])
        if apply:
            d.apply.click()
            self.assertTrue(d.selected)
        return d

    def wait(self, d):
        for _ in range(600):
            if not d.job:
                return
            QTest.qWait(10)
        self.fail("求解线程未退出")

    def test_apply_then_undo(self):
        def choose(d):
            d.start_or_stop()
            self.wait(d)
            d.apply.click()
            return d.result()

        with patch.object(SolveDialog, "exec", choose):
            self.w.solve_draft()
        self.assertEqual(self.w.plan, [*self.original, ("r1", 0, 2)])
        self.w.undo()
        self.assertEqual(self.w.plan, self.original)

    def test_hint_does_not_add_or_consume(self):
        def choose(d):
            d.start_or_stop()
            self.wait(d)
            d.tip.click()
            return d.result()

        with patch.object(SolveDialog, "exec", choose):
            self.w.solve_draft()
        self.assertEqual(self.w.plan, self.original)
        self.assertEqual(self.w.board.hint, ("r1", 0, 2))
        self.assertEqual(self.w.stock["r1"], 1)

    def test_inventory_changed_invalidates_old_preview(self):
        d = self.start()
        self.w.stock["r1"] = 0
        d.apply.click()
        self.assertFalse(d.selected)
        self.assertFalse(d.apply.isEnabled())
        self.assertIn("重新求解", d.status.text())
        d.close()

    def test_reject_waits_for_worker(self):
        d = SolveDialog(self.w)
        d.show()
        d.run_button.click()
        d.reject()
        self.wait(d)
        self.assertFalse(d.isVisible())
        self.assertEqual(d.result(), QDialog.DialogCode.Rejected)
        self.assertEqual(self.w.plan, self.original)

    def test_overlap_and_orphan_do_not_fake_completion(self):
        self.w.change([("r1", 0, 0)] * 2)
        self.assertEqual(self.w.metrics.stats[2][2], 1)
        self.w.full.setChecked(True)
        self.w.change([("r1", 0, 0), ("r1", 4, 2)])
        self.assertTrue(self.w.metrics.detail[1])
        self.assertFalse(self.w.metrics.stats[-1])

    def test_estimate_switch_only_affects_preview(self):
        w = self.w
        w.guide.panel.stock = Stock((("r1", 100, 1, False), ("r1", 750, 2, False)))
        w.change([("r1", 0, 2)])
        self.assertEqual(w.portrait.estimate, (300, 300))
        w.quality.click()
        self.assertEqual(w.portrait.estimate, (2250, 2250))
        self.assertFalse(w.high.isChecked())
        self.assertEqual(w.plan, [("r1", 0, 2)])
