"""分享码和旧版草稿的兼容性，使用离屏 Qt 的独立剪贴板。"""

import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from craft.model import TASKS, index, load_draft, load_plan, share
from craft.share_dialog import ShareDialog
from craft.sharing import read_share, share_code
from craft.workbench import Studio


class ShareTests(unittest.TestCase):
    def test_all_masteries_and_partial_boards(self):
        for key, task in TASKS.items():
            with self.subTest(key=key):
                moves = list(map(tuple, task["plan"]))
                for plan in (moves, moves[:1], [moves[-1]] * 60):
                    code = share_code(key, plan)
                    self.assertLess(len(code), 300)
                    self.assertEqual(
                        read_share(code[:11] + "\r\n" + code[11:]), (key, plan)
                    )
                    text = share(index(key), plan, task=key)
                    self.assertEqual(read_share(text), (key, plan))
                    self.assertEqual(load_plan(text), (index(key), plan))

    def test_legacy_files(self):
        plan = list(map(tuple, TASKS["0.3"]["plan"]))
        self.assertEqual(load_draft(share(0, plan)), ("0.3", plan))
        self.assertEqual(load_draft(share(0, [])), ("0.1", []))

    def test_invalid_and_corrupt(self):
        code = share_code("0.3", TASKS["0.3"]["plan"])
        obj = json.loads(share(0, []))
        for text in (
            code[:-1],
            code + "=",
            code[:11] + "!" + code[11:],
            code[:7] + ("X" if code[7] != "X" else "Y") + code[8:],
            "IFAC1-🙂",
            "IFAC1-",
            "IFAC2-ab",
            "0" * 16001,
            "{" * 2000,
            json.dumps({**obj, "task": "1.1"}),
            json.dumps({**obj, "task": []}),
            json.dumps({**obj, "pieces": [["r1", 1000, 0]]}),
        ):
            with self.subTest(text=text[:30]), self.assertRaises(ValueError):
                read_share(text)


class ShareUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(
            ["tests", "-platform", "offscreen"]
        )
        if cls.app.platformName() != "offscreen":
            raise unittest.SkipTest("仅使用离屏剪贴板")

    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        with patch.object(Studio, "ping"):
            self.w = Studio(Path(folder.name) / "workbench.json")
        self.w.timer.stop()
        self.addCleanup(self.w.close)
        self.w.tab(1)
        self.w.select("0.3")
        self.draft = [tuple(TASKS["0.3"]["plan"][0])]
        self.w.change(self.draft)

    def test_clipboard_preview_import_and_undo(self):
        w = self.w
        copy = ShareDialog(w)
        copy.copy.click()
        copy.close()
        self.assertEqual(read_share(self.app.clipboard().text()), ("0.3", self.draft))
        w.answer()
        old = w.plan.copy()
        w.select("1.1")

        def choose(d):
            d.paste()
            self.assertEqual(d.preview.plan, self.draft)
            self.assertEqual(w.key, "1.1")
            self.assertEqual(w.drafts["0.3"], old)
            d.apply.click()
            return d.result()

        with patch.object(ShareDialog, "exec", choose):
            w.share_draft()
        self.assertEqual(w.key, "0.3")
        self.assertEqual(w.plan, self.draft)
        w.undo()
        self.assertEqual(w.plan, old)

    def test_invalid_input_disables_previous_preview(self):
        d = ShareDialog(self.w)
        d.entry.setText(share_code("0.1", TASKS["0.1"]["plan"]))
        self.assertTrue(d.apply.isEnabled())
        d.entry.setText("IFAC1-xxxx")
        self.assertIsNone(d.selected)
        self.assertFalse(d.apply.isEnabled())
        self.assertFalse(d.copy.isEnabled())
        d.reject()
        self.assertEqual(self.w.plan, self.draft)

    def test_save_and_open_resume_challenge_and_clear_old_hints(self):
        w = self.w
        file = str(w.workspace.parent / "plan.json")
        with patch(
            "craft.workbench.QFileDialog.getSaveFileName", return_value=(file, "")
        ):
            w.save()
        w.solve_hints["0.3"] = TASKS["0.3"]["plan"]
        w.change([])
        w.select("0.1")
        with patch(
            "craft.workbench.QFileDialog.getOpenFileName", return_value=(file, "")
        ):
            w.load()
        self.assertEqual((w.key, w.plan), ("0.3", self.draft))
        self.assertNotIn(w.key, w.solve_hints)
