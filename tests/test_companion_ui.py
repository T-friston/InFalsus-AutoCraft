"""用离屏 Qt 点击小窗，不启动游戏，也不发送系统鼠标事件。"""

import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PySide6.QtCore import QPoint, QRect, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from craft.board import Guide
from craft.encounter import Loadout
from craft.model import TASKS, index
from craft.stock import Stock
from craft.tracking import Frame, Pose
from craft.workbench import Studio


class CompanionUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication(
            ["tests", "-platform", "offscreen"]
        )

    def setUp(self):
        self.guide = Guide()
        self.hud = self.guide.panel
        self.hud.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
        self.hud.sync(Stock((("r1", 20, 150, False),)), set())
        self.area = QRect(90, 120, 1280, 720)
        self.present("游戏")

    def tearDown(self):
        self.hud.close()
        self.guide.close()
        self.hud.deleteLater()
        self.guide.deleteLater()
        self.app.processEvents()

    def present(self, scene, text="", **kw):
        frame = Frame(text, scene=scene, **kw)
        self.guide.plan = frame.plan
        with patch("craft.companion.os.name", "test"):
            self.hud.present(frame, self.area, self.app.primaryScreen())
        self.app.processEvents()

    def click(self, name):
        btn = next(
            b
            for b in self.hud.findChildren(QPushButton)
            if b.text() == name and b.isVisible()
        )
        QTest.mouseClick(btn, Qt.MouseButton.LeftButton)
        self.app.processEvents()

    def labels(self):
        return " ".join(
            w.text() for w in self.hud.findChildren(QLabel) if w.isVisible()
        )

    def test_in_game_delete_confirm_once(self):
        stock = Stock((("r1", 7, 2, False), ("r1", 900, 20, False)))
        self.hud.sync(stock, TASKS)
        self.hud.clean_handler = Mock()
        self.present("粒子")
        self.click("整理多余豆子")
        self.click("50 颗")
        self.click("2")
        self.click("完成")
        self.click("核对删除清单")
        self.click("取消")
        self.hud.clean_handler.assert_not_called()
        self.click("核对删除清单")
        self.click("确认删除 2 颗")
        self.hud.confirm_clean()
        self.hud.clean_handler.assert_called_once_with(self.hud.frame, (stock.rows[0],))
        self.hud.render()
        self.click("核对删除清单")
        self.hud.sync(stock, TASKS)
        self.hud.confirm_clean()
        self.assertEqual(self.hud.clean_handler.call_count, 1)
        self.guide.stop = Mock()
        self.present("自动清理")
        self.assertLess(self.hud.height(), 100)
        self.assertGreater(self.hud.x(), self.area.center().x())

    def test_help_follows_context_without_starting_actions(self):
        self.present("配卡", loadout=Loadout(32047, 15561, 3150, 3225, notes=1246))
        self.click("说明")
        self.assertIn("Shiny", self.labels())
        self.click("返回当前页面")
        self.assertIn("1,120", self.labels())
        self.present("粒子")
        self.click("整理多余豆子")
        self.click("说明")
        self.assertIn("一次删掉 4 颗", self.labels())
        self.click("返回当前页面")
        self.assertFalse(self.hud.review)
        self.click("拼豆")
        self.click("说明")
        self.assertIn("棋盘", self.labels())

    def test_resize_move_and_fold(self):
        width = self.hud.width()
        self.click("＋")
        self.assertGreater(self.hud.width(), width)
        self.click("−")
        self.assertEqual(self.hud.width(), width)
        self.hud.relocate(QPoint(9999, 9999))
        self.assertTrue(self.area.contains(self.hud.geometry()))
        state = self.hud.settings()
        self.click("▴")
        self.assertLessEqual(self.hud.height(), 45)
        self.click("▾")
        self.present("演奏")
        self.assertTrue(self.hud.is_folded)
        self.present("游戏")
        self.assertFalse(self.hud.is_folded)
        self.assertEqual(self.hud.settings(), state)

    def test_hints_only_on_request_and_reset_on_task_change(self):
        self.hud.place_handler = Mock()
        self.present("配方")
        self.assertIn("推荐先做", self.labels())
        self.present("拼豆", key="0.2", plan=TASKS["0.2"]["plan"])
        self.click("提示一颗")
        self.assertTrue(self.guide.markers)
        self.assertFalse(self.guide.full)
        self.click("下一步")
        self.click("自己拼")
        self.assertFalse(self.guide.markers)
        self.assertNotIn("第 2 步", self.labels())
        self.click("提示一颗")
        self.assertEqual(self.guide.step, 1)
        self.present("拼豆", key="0.3", plan=TASKS["0.3"]["plan"])
        self.assertFalse(self.guide.markers)
        self.assertEqual(self.guide.step, 0)
        self.hud.place_handler.assert_not_called()

    def test_placement_confirmation_and_cancel(self):
        self.hud.place_handler = Mock()
        self.present("拼豆", key="0.2", plan=TASKS["0.2"]["plan"])
        self.click("自动拼完")
        self.hud.place_handler.assert_not_called()
        self.click("返回")
        self.hud.place_handler.assert_not_called()
        self.click("自动拼完")
        self.click("开始摆放")
        self.hud.place_handler.assert_called_once_with(self.hud.frame)
        self.guide.stop = Mock()
        self.present("自动摆放")
        self.assertLess(self.hud.height(), 100)
        self.click("停止摆放")
        self.guide.stop.set.assert_called_once()
        self.hud.notice = "已摆完，核对好后再点「制成」。"
        self.present("拼豆", key="0.2", plan=TASKS["0.2"]["plan"])
        self.assertGreaterEqual(self.hud.height(), self.hud.minimumSizeHint().height())
        self.click("知道了")
        self.assertFalse(self.hud.notice)

    def test_all_reference_plans_enter_placement_only(self):
        guide = SimpleNamespace(foreground=lambda: True, panel=self.hud)
        host = SimpleNamespace(guide=guide, busy=False, closing=False, launch=Mock())
        for key, task in TASKS.items():
            host.i = index(key)
            host.key = key
            host.active_plan = lambda t=task: t["plan"]
            f = Frame(
                "拼豆",
                key=key,
                plan=tuple(task["plan"]),
                pose=Pose(host.i, 640, 360, 19.2),
            )
            self.hud.frame = f
            Studio.place_from_hud(host, f)
            host.launch.assert_called_once_with(
                "小窗摆放", plan=list(map(tuple, task["plan"])), request=f
            )
            host.launch.reset_mock()
        f.pose = Pose(host.i, 640, 360, 32)
        Studio.place_from_hud(host, f)
        host.launch.assert_not_called()
        self.assertIn("缩到最小", self.hud.notice)

    def test_switching_and_clearing_results(self):
        self.present("配卡", loadout=Loadout(32047, 15561, 3150, 3225, notes=1246))
        self.assertIn("BREAK ≤ 1,120", self.labels())
        self.assertIn("基础分 ≥", self.labels())
        self.assertIn("预计能赢", self.labels())
        self.click("推荐配卡")
        self.assertIn("保留这套", self.labels())
        self.click("‹  返回战前建议")
        self.click("查看详细计算")
        self.assertIn("1,120", self.labels())
        self.click("5%")
        self.assertIn("1,089", self.labels())
        self.present("配卡")
        self.assertNotIn("1,089", self.labels())
        self.click("库存")
        self.assertIn("还缺", self.labels())
        self.assertIn("去第三章", self.labels())
        self.click("整理多余豆子")
        self.click("+10")
        self.assertEqual(self.hud.quantity, 60)
        self.click("缺什么")
        self.assertIn("第三章", self.labels())
        self.present("选曲", "当前曲目  ·  当前回想")
        self.assertEqual(self.hud.active, "库存")
        self.click("跟随")
        self.click("点选回想，核对掉落")
        self.click("第3章")
        self.click("受众神玩弄的男人")
        self.assertIn("1–562", self.labels())
        self.present("拼豆", key="0.2", plan=TASKS["0.2"]["plan"])
        self.assertFalse(self.hud.which)
        self.assertNotIn("第 1 步", self.labels())
        self.assertFalse(self.guide.markers)
        self.click("提示一颗")
        self.assertTrue(self.guide.markers)
        self.click("下一步")
        self.assertEqual(self.guide.step, 1)
        self.click("提示设置")
        self.click("全部落点")
        self.assertTrue(self.guide.full)
        self.click("隐藏标记")
        self.assertFalse(self.guide.markers)

    def test_enter_notes_in_panel_without_game_focus(self):
        v = Loadout(32047, 15561, 3150, 3225)
        self.present("配卡", loadout=v)
        self.assertIn("BREAK 占比", self.labels())
        self.click("填写音符数，换算 BREAK 个数")
        for d in ("1", "2", "5", "退格", "4", "6"):
            self.click(d)
        self.click("计算")
        self.assertIn("BREAK ≤ 1,120", self.labels())
        self.click("查看详细计算")
        self.click("5%")
        self.assertIn("1,089", self.labels())
        self.assertIn("94 个 EXACT", self.labels())
        self.click("‹  返回战前建议")
        self.present("配卡", loadout=Loadout(32046, 15561, 3150, 3225))
        self.assertIn("1,246 个音符", self.labels())
        self.click("手填 1,246 个音符  ·  修改")
        self.click("只看比例")
        self.assertIn("BREAK 占比", self.labels())
        self.assertEqual(self.hud.quantity, 50)

    def test_notes_reset_for_different_chart_or_automatic_read(self):
        v = Loadout(32047, 15561, 3150, 3225)
        self.present("配卡", loadout=v)
        self.click("填写音符数，换算 BREAK 个数")
        self.click("1")
        self.click("0")
        self.click("0")
        self.click("计算")
        self.assertIn("共 100 个音符", self.labels())
        self.present("选曲")
        self.present("配卡", loadout=v)
        self.assertIn("BREAK 占比", self.labels())
        self.click("填写音符数，换算 BREAK 个数")
        self.click("1")
        self.present("配卡", loadout=Loadout(32047, 15561, 3150, 3225, notes=1246))
        self.assertIn("共 1,246 个音符", self.labels())
        self.assertEqual(self.hud.note_digits, "")
