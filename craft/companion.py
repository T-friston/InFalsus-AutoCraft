"""常驻游戏小窗。单独的可交互窗口，棋盘落点层始终穿透鼠标。"""

import ctypes
import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from PIL import ImageChops, ImageStat
from PySide6.QtCore import QPoint, QRect, QSize, Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import APP_NAME
from .board import symbol, tile_icon
from .budget import estimate_exploration
from .encounter import advice, battle_lines, forecast, recommend
from .model import BOARDS, COLORS, NAMES, SHAPES, TASKS, describe, index, title
from .recall import POOLS, drops, gives, sources
from .recommend import recommend as recommend_mastery
from .stock import pick_stacks

_ESTIMATES = ThreadPoolExecutor(max_workers=1, thread_name_prefix="estimate")

# 第三章中覆盖该颜色全部三档粒子的单色回想。
FARMS = {
    "r": "受众神玩弄的男人",
    "y": "宿命与恐惧",
    "g": "轻描淡写的操弄",
    "b": "牵制",
    "p": "高亢鼓噪的心",
}


def shape_name(k):
    count = len(SHAPES[k])
    straight = k in {"p3", "r7", "y7", "g7", "b7", "p7"}
    form = "直" if straight else "弯" if count == 3 else ""
    return f"{NAMES[k[0]]}色{'一二三四五六七八'[count - 1]}格{form}豆"


def picture(im):
    return QPixmap.fromImage(
        QImage(
            im.tobytes(), im.width, im.height, im.width * 3, QImage.Format.Format_RGB888
        ).copy()
    )


class Handle(QLabel):
    """标题栏拖动，收起状态点开。"""

    def __init__(self, panel):
        super().__init__()
        self.panel = panel
        self.setCursor(Qt.CursorShape.SizeAllCursor)
        self.start = None
        self.setToolTip("按住拖动小窗，双击收起或展开")

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.start = e.globalPosition().toPoint()
            self.origin = self.panel.pos()

    def mouseMoveEvent(self, e):
        if self.start is not None:
            delta = e.globalPosition().toPoint() - self.start
            self.panel.relocate(self.origin + delta)

    def mouseReleaseEvent(self, e):
        if (
            self.start is not None
            and self.panel.is_folded
            and (e.globalPosition().toPoint() - self.start).manhattanLength() < 4
        ):
            self.panel.fold()
        self.start = None

    def mouseDoubleClickEvent(self, e):
        self.start = None
        if not self.panel.is_folded:
            self.panel.fold()


class Companion(QWidget):
    def __init__(self, guide):
        super().__init__(
            None,
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.guide = guide
        self.setObjectName("companion")
        self.setWindowTitle(APP_NAME)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.position = (0.016, 0.18)
        self.size_mode = 1
        self.folded = False
        self.frame = None
        self.play_fold = False
        self.preview = None
        self.game = QRect()
        self.active = "跟随"
        self.which = ""
        self.chapter = 0
        self.near = 0
        self.note_digits = ""
        self.manual_notes = 0
        self.color = "r"
        self.page = 0
        self.view = "概览"
        self.drop_origin = None
        self.mastery_handler = None
        self.place_handler = None
        self.notice = ""
        self.help_open = False
        self.detail = ""
        self.tolerance = 10
        self.recall = ""
        self.recall_until = 0
        self.quantity = 50
        self.clean_handler = None
        self.review = None
        self.clean_result = ""
        self.digits = None
        self.stock = None
        self.done = frozenset()
        self.next_key = None
        self.suggestion = None
        self.fog = None
        self.budget = self.estimate_job = None
        self.estimate_failed = False
        self.estimate_timer = QTimer(self)
        self.estimate_timer.timeout.connect(self.finish_estimate)
        self.hint_visible = False
        self.last = None
        self.setStyleSheet("""
        QWidget#companion {background:#091722; border:1px solid #457985; border-radius:9px;}
        QLabel,QPushButton {font-family:'Microsoft YaHei UI';font-size:13px;color:#d7e9f0;background:transparent;border:0;}
        QLabel#title {font-size:14px;font-weight:600;color:#86ebd7;}
        QLabel#fine {font-size:12px;color:#a5beca;}
        QLabel#headline {font-size:16px;font-weight:600;color:#f6fbff;}
        QLabel#metric {font-size:17px;color:#85e8d3;font-weight:600;}
        QLabel#caution {font-size:18px;font-weight:600;color:#ffd093;}
        QLabel#good, QLabel#weak {background:#113a3b; color:#96efdc; font-size:14px; border-radius:5px; padding:6px;}
        QLabel#weak {background:#3b2b26;color:#ffd093;}
        QPushButton#link {background:transparent; border:0; font-size:12px;color:#9fc5d4;padding:2px;}
        QPushButton#link:hover {background:#162d3c;}
        QLabel#warning {color:#ffbf91;}
        QPushButton {background:#162d3c;border:1px solid #244254; border-radius:5px;padding:5px 3px;min-height:17px;}
        QPushButton:hover {background:#294b5e;border-color:#6bafbe;}
        QPushButton:pressed {background:#31687c;}
        QPushButton:disabled {color:#6e8490;}
        QPushButton#on {color:#85f4df;background:#123c40;border-color:#2c807d;font-weight:600;}
        QPushButton#primary {background:#79e2ce;color:#072029;border-color:#79e2ce;font-weight:600;}
        QPushButton#primary:hover {background:#adffed;}
        QPushButton#tool {border:0;font-size:15px;background:transparent;color:#bfe0ee;padding:1px;}
        QPushButton#tool:hover {background:#244154;}
        """)
        root = QVBoxLayout(self)
        root.setContentsMargins(10, 7, 10, 9)
        root.setSpacing(6)
        head = self.row(root)
        self.handle = Handle(self)
        self.handle.setObjectName("title")
        head.addWidget(self.handle, 1)
        self.explain = self.button(head, "说明", self.toggle_help, "link")
        self.explain.setFixedWidth(38)
        self.small = self.button(head, "−", lambda: self.scale(-1), "tool")
        self.big = self.button(head, "＋", lambda: self.scale(1), "tool")
        self.collapse = self.button(head, "▴", self.fold, "tool")
        for b, t in zip(
            (self.small, self.big, self.collapse), ("缩小", "放大", "收起或展开")
        ):
            b.setFixedSize(25, 25)
            b.setToolTip(t)
        self.content = QWidget()
        root.addWidget(self.content)
        self.body = QVBoxLayout(self.content)
        self.body.setContentsMargins(0, 0, 0, 0)
        self.body.setSpacing(7)
        self.nav = {}
        tabs = self.row(self.body)
        for tab in ("跟随", "拼豆", "库存", "战前"):
            self.nav[tab] = self.button(tabs, tab, lambda tab=tab: self.select(tab))
        self.page_widget = None

    def row(self, layout):
        box = QHBoxLayout()
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(4)
        layout.addLayout(box)
        return box

    def button(self, box, text, fn, style=""):
        btn = QPushButton(text)
        btn.setObjectName(style)
        btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        btn.clicked.connect(lambda: fn())
        box.addWidget(btn, 1)
        return btn

    def label(self, box, text, style=""):
        w = QLabel()
        w.setTextFormat(Qt.TextFormat.PlainText)
        w.setText(text)
        w.setObjectName(style)
        w.setWordWrap(True)
        box.addWidget(w)
        return w

    def select(self, key):
        self.help_open = False
        self.detail = ""
        self.review = self.digits = None
        self.chapter = 0
        self.view = "概览"
        self.active = key
        self.page = 0
        self.render()

    def restore(self, state):
        if isinstance(state, dict):
            try:
                self.position = tuple(
                    max(0, min(1, float(state[key]))) for key in ["x", "y"]
                )
                self.size_mode = max(0, min(2, int(state.get("size", 1))))
                self.folded = bool(state.get("fold", False))
            except (KeyError, ValueError, TypeError, OverflowError):
                pass

    def settings(self):
        return {
            "x": self.position[0],
            "y": self.position[1],
            "size": self.size_mode,
            "fold": self.folded,
        }

    def scale(self, delta):
        self.size_mode = max(0, min(2, self.size_mode + delta))
        self.render()

    @property
    def is_folded(self):
        return self.folded or self.play_fold

    def fold(self):
        if self.frame and self.frame.scene in ("自动摆放", "自动清理"):
            return
        self.folded = not self.is_folded
        self.play_fold = False
        self.render()

    def relocate(self, requested=None):
        if self.game.isEmpty():
            return
        dx = self.game.width()
        dy = self.game.height()
        if self.frame and self.frame.scene in ("自动摆放", "自动清理"):
            if self.frame.scene == "自动清理":
                self.move(self.game.topRight() + QPoint(-self.width() - 8, 8))
            else:
                self.move(self.game.topLeft() + QPoint(5, 5))
            return
        if requested is not None:
            offset = requested - self.game.topLeft()
            self.position = (
                max(0, min(1, offset.x() / max(1, dx))),
                max(0, min(1, offset.y() / max(1, dy))),
            )
        self.move(
            self.game.topLeft()
            + QPoint(
                max(0, min(dx - self.width(), round(dx * self.position[0]))),
                max(0, min(dy - self.height(), round(dy * self.position[1]))),
            )
        )

    def present(self, frame, rect, screen):
        if (
            not self.frame
            or self.frame.scene != frame.scene
            or self.frame.key != frame.key
            or self.frame.plan != frame.plan
            or self.frame.draft != frame.draft
        ):
            self.hint_visible = False
            self.guide.markers = self.guide.full = False
            self.guide.step = 0
            self.detail = ""
            self.near = 0
            self.help_open = False
            self.review = self.digits = None
            self.play_fold = frame.scene == "演奏"
        if frame.scene != "选曲" or not self.frame or self.frame.text != frame.text:
            self.which = ""
            self.chapter = 0
        if frame.scene == "选曲":
            name = frame.text.partition("  ·  ")[2]
            self.recall = name if name in POOLS else ""
            self.recall_until = time.monotonic() + 5
        elif frame.scene == "配卡":
            if time.monotonic() > self.recall_until:
                self.recall = ""
            self.recall_until = time.monotonic() + 5
        elif frame.scene != "游戏":
            self.recall = ""
        if not frame.loadout and frame.scene == "配卡":
            self.detail = ""
        # 手填总数只对这次配卡有效，换卡时保留，切歌或离开配卡页时清除。
        previous = self.frame.loadout if self.frame else None
        if (
            frame.scene != "配卡"
            or not frame.loadout
            or frame.loadout.notes
            or not previous
            or (previous.mode, previous.song)
            != (frame.loadout.mode, frame.loadout.song)
        ):
            self.manual_notes = 0
            self.note_digits = ""
            if self.detail == "音符":
                self.detail = ""
        self.frame = frame
        # 未收录曲目的文字可能完全一样。新图变化时再更新，避免背景动画打断点击。
        if frame.detail and self.active in ("跟随", "战前"):
            if self.preview is None or any(
                ImageStat.Stat(ImageChops.difference(a, b)).mean[0] > 3
                for a, b in zip(self.preview, frame.detail)
            ):
                if (
                    self.preview
                    and self.which
                    and ImageStat.Stat(
                        ImageChops.difference(self.preview[-1], frame.detail[-1])
                    ).mean[0]
                    > 4
                ):
                    self.which = ""
                self.last = None
                self.preview = frame.detail
        else:
            self.preview = None
        if self.screen() != screen:
            self.setScreen(screen)
        self.game = rect
        stamp = (
            frame.scene,
            frame.key,
            frame.pose.board if frame.pose else None,
            frame.auto_key,
            frame.draft,
            frame.plan,
            frame.text,
            frame.loadout,
            self.done,
            id(self.stock),
            rect,
            self.guide.step,
            self.guide.full,
            self.guide.markers,
        )
        if self.last != stamp or not self.isVisible():
            self.last = stamp
            self.render()
        if not self.isVisible():
            if os.name == "nt":
                u = ctypes.windll.user32
                handle = ctypes.c_void_p(int(self.winId()))
                u.SetWindowLongW(
                    handle, -20, u.GetWindowLongW(handle, -20) | 0x08000000
                )
                u.SetWindowDisplayAffinity(handle, 0x11)
            self.show()
            self.fit_height()

    def render(self):
        f = self.frame
        if f is None:
            return
        caption = APP_NAME + " · " + f.scene
        # 窄窗优先显示完整名称，给右侧的说明、缩放和收起按钮留出空间。
        room = [282, 326, 382][self.size_mode] - 149
        if self.handle.fontMetrics().horizontalAdvance(caption) > room:
            caption = APP_NAME
        self.handle.setText("◆  小助手" if self.is_folded else caption)
        self.handle.setAccessibleName(APP_NAME + " · " + f.scene)
        self.explain.setVisible(not self.is_folded)
        self.explain.setText("返回" if self.help_open else "说明")
        self.small.setVisible(not self.is_folded)
        self.big.setVisible(not self.is_folded)
        self.collapse.setText("▾" if self.is_folded else "▴")
        self.small.setEnabled(self.size_mode > 0)
        self.big.setEnabled(self.size_mode < 2)
        self.content.setVisible(not self.is_folded)
        self.setFixedWidth(124 if self.is_folded else [282, 326, 382][self.size_mode])
        if not self.is_folded:
            for name, b in self.nav.items():
                b.setObjectName("on" if name == self.active else "")
                b.style().unpolish(b)
                b.style().polish(b)
            if self.page_widget:
                self.body.removeWidget(self.page_widget)
                self.page_widget.hide()
                self.page_widget.deleteLater()
            self.page_widget = QWidget()
            self.body.addWidget(self.page_widget)
            box = QVBoxLayout(self.page_widget)
            box.setContentsMargins(0, 2, 0, 2)
            box.setSpacing(7)
            running = f.scene in ("自动摆放", "自动清理")
            for btn in self.nav.values():
                btn.setVisible(not running)
            for btn in (self.explain, self.small, self.big, self.collapse):
                btn.setVisible(not running)
            if running:
                self.setFixedWidth(172)
                task = "清理" if f.scene == "自动清理" else "摆放"
                self.handle.setText(f"正在{task}豆子")
                self.button(box, "停止" + task, self.guide.stop.set, "primary")
            elif self.help_open:
                self.help_page(box)
            elif self.active == "库存" or (self.active == "跟随" and f.scene == "粒子"):
                self.inventory(box)
            elif self.active == "战前" or (
                self.active == "跟随" and f.scene in ("配卡", "选曲")
            ):
                self.battle(box)
            elif self.active == "拼豆" or f.scene in ("拼豆", "配方"):
                self.crafting(box)
            else:
                self.priority(box)
                total = (
                    f"{sum(self.stock.counts.values()):,} 颗"
                    if self.stock
                    else "未读取"
                )
                self.label(
                    box, f"精通  {len(self.done)} / {len(TASKS)}      库存  {total}"
                )
                self.label(
                    box,
                    "进入棋盘后，点「提示一颗」看落点。",
                    "fine",
                )
            self.page_widget.show()
        self.fit_height()

    def toggle_help(self):
        self.review = None
        self.help_open = not self.help_open
        self.render()

    def help_page(self, box):
        scene = self.frame.scene
        tab = self.active
        if tab == "跟随":
            tab = {
                "粒子": "库存",
                "配卡": "战前",
                "选曲": "战前",
                "配方": "拼豆",
                "拼豆": "拼豆",
            }.get(scene, "跟随")
        if tab == "拼豆":
            items = [
                (
                    "从哪里开始",
                    "点卡名下的精通编号切换目标。亮色是当前项，打勾表示已完成。点「恢复推荐」让助手重新选择。",
                ),
                (
                    "自己拼",
                    "点「提示一颗」，把同色同形的豆子对准白点。放好后点「下一步」，点「自己拼」收起标记。",
                ),
                (
                    "自动拼完",
                    "先清空棋盘并缩到最小，粒子栏选全部、色彩升序、第一页。助手摆完后由你决定是否制成。",
                ),
            ]
        elif tab == "库存" and self.view == "整理":
            items = [
                (
                    "选数量",
                    "点中间的数字输入颗数。游戏按格删除，例如 ×4 就会一次删掉 4 颗。凑不齐时可改用建议数量。",
                ),
                (
                    "自动删除",
                    "在游戏里打开「配方 → 粒子」，清除筛选并回到顶部。点「核对删除清单」，再点「确认删除」。",
                ),
                (
                    "中途停止",
                    "点「停止清理」或切出游戏。已删的批次不会撤销。清理前的存档备份路径见主窗口日志。",
                ),
            ]
        elif tab == "库存":
            items = [
                (
                    "查掉落回想",
                    "在「查看全部库存」里选颜色，或打开「缺什么」。点形状看所有掉落回想，点「下一页」继续看。",
                ),
                (
                    "看缺口和效能",
                    "默认只算精通制卡。点「加上探索用量」估算开格花费，精通后补图另算。第三章推荐的回想只掉该颜色。",
                ),
                (
                    "腾出空间",
                    "点「整理多余豆子」选数量。要执行删除，请到游戏的「粒子」页。",
                ),
            ]
        elif tab == "战前" and scene == "选曲":
            items = [
                (
                    "查掉落",
                    "小窗列出当前回想能掉的粒子。缺料时会标出能在这里补齐的种类。",
                ),
                ("校对回想", "识别有误时按章节选回想。校对只改变小窗里的掉落说明。"),
                (
                    "看能否打赢",
                    "在游戏里点「装备配置」，让上下两组总攻防完整显示。换卡后会重新计算。",
                ),
            ]
        elif tab == "战前":
            items = [
                (
                    "基础分",
                    "选曲后点「装备配置」。达到这个分数，预计伤害就够击败对手。基础分不含 Shiny 额外加分。",
                ),
                (
                    "BREAK 上限",
                    "要同时达到基础分和漏键要求。只显示比例时，点「填写音符数」换算成个数。演奏血条另算。",
                ),
                (
                    "调整预期",
                    "点「查看详细计算」修改 NEAR 比例。点「推荐配卡」选平时的漏键比例，查看攻击或防御还差多少。",
                ),
            ]
        else:
            items = [
                (
                    "跟随游戏",
                    "进入制成页看摆法，进入粒子页看库存，进入配卡页看胜负。点其他标签可固定页面。",
                ),
                (
                    "找下一项精通",
                    "按小窗推荐的卡名和挑战编号去「配方」选卡。若进度不对，在主窗口点「读取进度」。",
                ),
                ("移动小窗", "拖动标题栏换位置。点 − 或 ＋ 调宽度，点右侧三角收起。"),
            ]
        for title_, description in items:
            self.label(box, title_, "title")
            self.label(box, description)
        self.button(box, "返回当前页面", self.toggle_help, "primary")

    def fit_height(self):
        # 隐藏时 Qt 不计算折行和按钮的大小。窗口首次显示后按实际宽度再量一次。
        layout = self.layout()
        self.body.invalidate()
        layout.invalidate()
        layout.activate()
        if self.is_folded:
            height = 41
        elif self.frame and self.frame.scene in ("自动摆放", "自动清理"):
            height = 87
        else:
            height = max(
                layout.minimumSize().height(),
                layout.totalHeightForWidth(self.width()),
                layout.sizeHint().height(),
            )
        self.setFixedHeight(height)
        self.relocate()

    def step(self, delta):
        g = self.guide
        g.step = min(max(0, g.step + delta), max(0, len(g.plan) - 1))
        g.update()
        self.render()

    def toggle(self, name):
        g = self.guide
        setattr(g, name, not getattr(g, name))
        g.update()
        self.render()

    def priority(self, box):
        tip = self.suggestion
        if not tip or not tip.key:
            self.label(
                box,
                "精通已全部完成"
                if len(self.done) == len(TASKS)
                else "暂无可推荐的精通",
                "headline",
            )
            if tip and len(self.done) < len(TASKS):
                self.label(box, tip.reason)
                self.label(box, tip.action, "fine")
            return
        self.label(box, "推荐先做", "fine")
        self.label(box, title(tip.key), "headline")
        self.label(box, tip.reason)
        if tip.action:
            self.label(box, tip.action, "title" if tip.ready else "fine")

    def hints(self, show):
        self.hint_visible = show
        self.detail = ""
        self.guide.markers = show
        self.guide.full = False
        self.guide.update()
        self.render()

    def mastery_row(self, box):
        f = self.frame
        i = f.pose.board
        keys = sorted(
            (k for k in TASKS if index(k) == i), key=lambda k: int(k.split(".")[1])
        )
        if len(keys) == 1 and f.key and not f.draft:
            return
        if f.draft:
            self.label(box, "点精通改用参考摆法，工坊草稿会保留。", "fine")
        row = self.row(box)
        for key in keys:
            number = key.split(".")[1]
            done = key in self.done
            selected = key == f.key and not f.draft
            # 画面刷新可能只更新坐标，不重建按钮。点击时使用最新一帧。
            button = self.button(
                row,
                f"精通 {number}",
                lambda k=key: self.mastery_handler(self.frame, k),
                "on" if selected else "",
            )
            if done:
                button.setIcon(symbol("done", "#79e2ce"))
                button.setIconSize(QSize(14, 14))
            button.setAccessibleName(
                title(key)
                + ("，已完成" if done else "")
                + ("，当前项" if selected else "")
            )

    def crafting(self, box):
        f, g = self.frame, self.guide
        if self.notice:
            self.label(box, self.notice, "title")
            self.button(box, "知道了", self.clear_notice)
            return
        can_choose = f.scene == "拼豆" and f.pose and self.mastery_handler is not None
        if not f.plan and not can_choose:
            if f.scene == "拼豆" and f.text:
                self.label(box, f.text, "warning")
            if f.scene == "配方" and f.key and f.key != self.next_key:
                self.label(box, "已锁定  " + title(f.key), "title")
            self.priority(box)
            return
        name = BOARDS[index(f.key) if f.key else f.pose.board]["name"]
        if f.key:
            name += "  ·  精通 " + f.key.split(".")[1]
        if f.draft and f.key:
            name += "   ·   工坊草稿"
        elif f.key in self.done:
            name += "   ·   练习"
        header = self.row(box)
        self.label(header, name, "title")
        if can_choose and self.detail != "确认摆放":
            if f.auto_key:
                self.button(
                    header,
                    "恢复推荐",
                    lambda: self.mastery_handler(self.frame, ""),
                    "link",
                ).setFixedWidth(68)
            self.mastery_row(box)
        if not f.key:
            self.label(box, f.text, "warning")
            return
        if self.detail == "确认摆放":
            self.label(box, "从空棋盘自动拼完？", "headline")
            self.label(
                box, "先把棋盘缩到最小，粒子栏选「全部」，按色彩升序翻到第一页。"
            )
            self.label(
                box,
                f"只摆 {len(f.plan)} 颗豆子，停在「制成」前。已经摆过的棋盘不能接着拼。",
                "fine",
            )
            row = self.row(box)
            self.button(row, "返回", self.show_detail)
            self.button(row, "开始摆放", self.place, "primary")
            return
        if not self.hint_visible or not f.plan:
            self.label(box, "挑战目标", "fine")
            goal = (
                describe(f.key)
                .replace("槽", "特性槽")
                .replace("防", "防御")
                .replace("攻", "攻击")
            )
            self.label(box, "总惩罚为 0" + ("，" + goal if goal else ""))
            if not f.plan:
                self.label(box, f.text.removeprefix(title(f.key) + "，"), "warning")
                return
            tip = recommend_mastery(
                self.done,
                self.fog,
                self.stock.counts if self.stock else None,
                index(f.key),
            )
            if tip.key == f.key:
                self.label(box, tip.reason, "fine")
                if tip.action:
                    self.label(box, tip.action)
            elif tip.key and not f.auto_key and not f.draft:
                self.label(box, "推荐先做  " + title(tip.key), "fine")
                self.label(box, tip.reason, "fine")
            row = self.row(box)
            self.button(row, "提示一颗", lambda: self.hints(True), "primary")
            self.button(
                row, "自动拼完", lambda: self.show_detail("确认摆放")
            ).setEnabled(self.place_handler is not None)
            return
        row = self.row(box)
        k = f.plan[g.step][0]
        icon = self.label(row, "")
        icon.setFixedWidth(79)
        icon.setPixmap(tile_icon(k).pixmap(QSize(74, 60)))
        desc = shape_name(k)
        self.label(
            row, f"第 {g.step + 1} 步，共 {len(f.plan)} 步\n放{desc}", "headline"
        )
        if self.stock and not self.stock.counts[k]:
            self.label(
                box, f"存档里没有这颗豆子。去第三章刷「{FARMS[k[0]]}」。", "warning"
            )
        elif g.markers:
            self.label(box, "把这颗豆子的中心对准棋盘上的白点。")
        else:
            self.label(box, "点「显示标记」就能看到放哪儿。", "fine")
        row = self.row(box)
        self.button(row, "上一步", lambda: self.step(-1)).setEnabled(g.step > 0)
        if g.step + 1 < len(g.plan):
            self.button(row, "下一步", lambda: self.step(1), "primary")
        else:
            self.button(row, "从头看", lambda: self.step(-len(g.plan)), "primary")
        self.button(row, "自己拼", lambda: self.hints(False))
        if self.detail == "提示":
            row = self.row(box)
            self.button(
                row, "单步" if g.full else "全部落点", lambda: self.toggle("full")
            )
            self.button(
                row,
                "隐藏标记" if g.markers else "显示标记",
                lambda: self.toggle("markers"),
            )
            if self.stock:
                self.label(
                    box,
                    f"{NAMES[k[0]]}色 {k[1]} 号还剩 {self.stock.counts[k]} 颗。",
                    "fine",
                )
        self.button(
            box,
            "收起提示设置" if self.detail == "提示" else "提示设置",
            lambda: self.show_detail("" if self.detail == "提示" else "提示"),
            "link",
        )

    def place(self):
        f = self.frame
        if (
            self.detail == "确认摆放"
            and f
            and f.plan
            and self.place_handler is not None
        ):
            self.detail = ""
            self.place_handler(f)

    def clear_notice(self):
        self.notice = ""
        self.render()

    def pick_recall(self, chapter=0, name=""):
        self.chapter = chapter
        self.which = name
        self.render()

    def song(self, box):
        f = self.frame
        song, _, name = f.text.partition("  ·  ")
        if self.chapter:
            self.label(box, "校对回想   ·   只更改小窗显示", "headline")
            row = self.row(box)
            for ch in range(1, 5):
                self.button(
                    row,
                    f"第{ch}章",
                    lambda ch=ch: self.pick_recall(ch),
                    "on" if ch == self.chapter else "",
                )
            choices = [t for t in POOLS if POOLS[t][0] == self.chapter]
            for t in choices:
                self.button(box, t, lambda t=t: self.pick_recall(name=t))
            self.button(box, "返回自动识别", self.pick_recall, "primary")
            return
        self.label(box, song, "headline")
        if f.detail:
            for i, im in enumerate(f.detail):
                if (i == 0 and "当前曲目" not in song) or (i == 1 and name in POOLS):
                    continue
                pic = self.label(box, "")
                pic.setPixmap(
                    picture(im).scaledToWidth(
                        min(self.width() - 32, im.width),
                        Qt.TransformationMode.SmoothTransformation,
                    )
                )
        chosen = self.which or name
        if chosen in POOLS:
            row = self.row(box)
            self.label(row, ("手选  " if self.which else "回想  ") + chosen)
            self.button(
                row, "校对", lambda: self.pick_recall(POOLS[chosen][0])
            ).setFixedWidth(53)
            self.label(box, drops(chosen), "fine")
            if self.stock:
                short = self.demand()[2]
                useful = [
                    f"{NAMES[k[0]]}{k[1]}（缺 {n}）"
                    for k, n in short.items()
                    if gives(chosen, k)
                ]
                if useful:
                    self.label(
                        box,
                        ("含探索估算，可补  " if self.budget else "可补  ")
                        + "、".join(useful[:4]),
                        "title",
                    )
                elif short:
                    k = next(iter(short))
                    self.label(
                        box,
                        f"这里不掉{NAMES[k[0]]} {k[1]} 号。建议刷第三章「{FARMS[k[0]]}」。",
                        "warning",
                    )
        else:
            self.button(box, "点选回想，核对掉落", lambda: self.pick_recall(1))
        self.label(box, "点「装备配置」查看胜负预测和 BREAK 上限。")

    def show_detail(self, kind=""):
        self.detail = kind
        self.render()

    def number_pad(self, box, action):
        for group in ("123", "456", "789", ("清空", "0", "退格")):
            row = self.row(box)
            for d in group:
                self.button(row, d, lambda d=d: action(d))

    def edit_notes(self):
        self.note_digits = ""
        self.show_detail("音符")

    def note_digit(self, d):
        if d == "清空":
            self.note_digits = ""
        elif d == "退格":
            self.note_digits = self.note_digits[:-1]
        else:
            self.note_digits = (self.note_digits + d).lstrip("0")[:5]
        self.render()

    def apply_notes(self, total):
        self.manual_notes = total
        self.show_detail()

    def battle(self, box):
        f = self.frame
        if not f.loadout:
            if f.scene == "选曲":
                self.song(box)
            elif f.scene == "配卡":
                self.label(box, "正在读取双方攻防", "headline")
                self.label(box, "请让上下两组总攻防都露出来。", "fine")
            else:
                self.label(box, "战前预测", "headline")
                self.label(box, "选好歌和回想，点右下角的「装备配置」。")
            return
        if self.detail == "音符":
            total = int(self.note_digits or 0)
            self.label(box, "这张谱面共有多少个音符？", "headline")
            self.label(box, "填总判定数，换歌后需重新填写。", "fine")
            self.label(box, f"{total:,} 个" if total else "待输入", "metric")
            self.number_pad(box, self.note_digit)
            row = self.row(box)
            self.button(row, "取消", self.show_detail)
            if self.manual_notes:
                self.button(row, "只看比例", lambda: self.apply_notes(0))
            self.button(
                row, "计算", lambda: self.apply_notes(total), "primary"
            ).setEnabled(total >= 2)
            return
        v = f.loadout
        if self.manual_notes and not v.notes:
            v = replace(v, notes=self.manual_notes)
        z = forecast(v, self.near)
        if self.detail == "计算":
            self.button(box, "‹  返回战前建议", self.show_detail)
            self.label(box, "双方总攻防", "headline")
            self.label(
                box,
                f"我方    攻 {v.attack:,}    防 {v.defense:,}\n对手    攻 {v.enemy_attack:,}    防 {v.enemy_defense:,}",
            )
            if z.output <= 1:
                self.label(box, f"打倒对手需要约 {z.score:,} 基础分")
            else:
                self.label(box, "全打准也要靠共鸣或技能补伤害。", "warning")
            self.label(box, "预计有多少音符只打到 NEAR？", "fine")
            row = self.row(box)
            for n in (0, 5, 10, 20):
                self.button(
                    row,
                    f"{n}%",
                    lambda n=n: self.set_near(n),
                    "on" if n == self.near else "",
                )
            if z.misses >= 0:
                if v.notes:
                    near = (v.notes * self.near + 99) // 100
                    self.label(box, f"遭遇最多漏 {z.misses:,} 个音符", "metric")
                    self.label(
                        box,
                        f"共 {z.notes:,} 个音符。按 {near} 个 NEAR 算，至少要有 {z.notes - near - z.misses} 个 EXACT。",
                    )
                else:
                    self.label(
                        box, f"遭遇最多漏 {z.misses / 100:.2f}% 的音符", "metric"
                    )
            elif z.limit < 0:
                self.label(box, "即使不漏键，防御也不够。", "warning")
            elif z.output <= 1:
                self.label(box, "这时攻击不够。要打得更准，或换卡。", "warning")
            self.label(
                box, "基础分不含额外加分。这里算的是遭遇胜负，演奏血条另算。", "fine"
            )
            return
        if self.detail == "换卡":
            a = advice(v, self.near, self.tolerance)
            self.button(box, "‹  返回战前建议", self.show_detail)
            self.label(box, "推荐配卡", "headline")
            self.label(box, "选预计 BREAK 比例，查看所需攻防。", "fine")
            row = self.row(box)
            for n in (5, 10, 20):
                self.button(
                    row,
                    f"{n}%",
                    lambda n=n: self.set_tolerance(n),
                    "on" if n == self.tolerance else "",
                )
            self.label(box, recommend(v, a), "title")
            for name, actual, target in (
                ("攻击", v.attack, a.target_attack),
                ("防御", v.defense, a.target_defense),
            ):
                gap = target - actual
                line = self.row(box)
                self.label(line, f"{name}目标   {target:,}")
                self.label(
                    line,
                    f"还差 {gap:,}" if gap > 0 else "已达到",
                    "warning" if gap > 0 else "fine",
                )
            self.label(
                box,
                f"按 {self.near}% NEAR 估算。换卡后会自动重算。",
                "fine",
            )
            return
        result, score, limit = battle_lines(v, self.near)
        self.label(
            box, "遭遇 · " + result, "metric" if z.misses * 20 >= z.notes else "caution"
        )
        if v.song or self.recall:
            self.label(box, "  ·  ".join(filter(None, (v.song, self.recall))), "fine")
        self.label(box, score, "headline")
        self.label(box, limit, "good" if z.misses >= 0 else "weak")
        if not f.loadout.notes:
            self.button(
                box,
                f"手填 {self.manual_notes:,} 个音符  ·  修改"
                if self.manual_notes
                else "填写音符数，换算 BREAK 个数",
                self.edit_notes,
            )
        self.label(box, f"按 {self.near}% NEAR 估算，未计技能和共鸣。", "fine")
        row = self.row(box)
        self.button(row, "推荐配卡", lambda: self.show_detail("换卡"), "primary")
        self.button(row, "查看详细计算", lambda: self.show_detail("计算"))

    def set_tolerance(self, n):
        self.tolerance = n
        self.render()

    def set_near(self, n):
        self.near = n
        self.render()

    def source_button(self, row, key):
        text = f"{NAMES[key[0]]}{key[1]}"
        btn = self.button(row, text, lambda: self.open_sources(key))
        btn.setFixedWidth(62)
        btn.setIcon(tile_icon(key))
        btn.setIconSize(QSize(27, 22))
        btn.setToolTip(f"查看{text}号豆的掉落回想")
        btn.setAccessibleName(btn.toolTip())

    def open_sources(self, key):
        self.drop_origin = key, self.view, self.page
        self.switch("掉落")

    def back_to_stock(self):
        _, self.view, self.page = self.drop_origin
        self.drop_origin = None
        self.render()

    def drop_list(self, box, counts, need, short):
        key, origin, _ = self.drop_origin
        color = NAMES[key[0]]
        matches = sources(key)
        row = self.row(box)
        icon = self.label(row, "")
        icon.setPixmap(tile_icon(key).pixmap(QSize(52, 42)))
        icon.setFixedWidth(58)
        self.label(row, f"{color}色 {key[1]} 号  ·  {len(matches)} 个回想", "headline")
        self.label(
            box,
            f"库存 {counts[key]} 颗    需要 {need[key]} 颗    还缺 {short[key]} 颗",
            "warning" if short[key] else "fine",
        )
        if self.budget:
            n = self.budget.extra[key]
            self.label(box, f"制卡 {need[key] - n} 颗，探索预计另用 {n} 颗。", "fine")
        farm = FARMS[key[0]]
        self.label(box, f"第三章推荐「{farm}」", "title")
        self.label(box, f"只掉{color}色豆子  ·  效能上限 {POOLS[farm][1]}", "fine")
        others = [entry for entry in matches if entry[1] != farm]
        rows = [
            ("章节", "其他回想", "效能上限"),
            *others[self.page * 6 : self.page * 6 + 6],
        ]
        for j, (chapter, name, cap) in enumerate(rows):
            row = self.row(box)
            style = "" if j else "fine"
            chapter = f"第{chapter}章" if j else chapter
            self.label(row, chapter, style).setFixedWidth(43)
            self.label(row, name, style)
            limit = self.label(row, str(cap), style)
            limit.setFixedWidth(53)
            limit.setAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
        self.pager(box, len(others))
        back = {"概览": "库存概览", "明细": "库存明细", "缺口": "缺料清单"}[origin]
        self.button(box, "‹ 返回" + back, self.back_to_stock, "primary")

    def demand(self):
        counts, need, short = self.stock.summary(set(TASKS) - self.done)
        if self.budget:
            need += self.budget.extra
            short = need - counts
        return counts, need, short

    def toggle_estimate(self):
        if self.budget:
            self.budget = None
        elif self.stock is not None and self.fog is not None and not self.estimate_job:
            self.estimate_failed = False
            self.estimate_job = _ESTIMATES.submit(
                estimate_exploration, self.done, dict(self.fog), self.stock.counts
            )
            self.estimate_timer.start(50)
        self.render()

    def finish_estimate(self):
        job = self.estimate_job
        if job is None or not job.done():
            return
        self.estimate_timer.stop()
        self.estimate_job = None
        if job.exception() is not None:
            self.estimate_failed = True
        else:
            self.budget = job.result()
        self.render()

    def inventory(self, box):
        if self.clean_result:
            self.label(box, self.clean_result, "headline")
            self.button(box, "返回库存", lambda: self.switch("概览"), "primary")
            return
        if self.stock is None:
            self.label(box, "等待读取粒子库存", "headline")
            self.label(
                box, "需要可识别的 V6 存档。多个存档时请先到主窗口点「读取进度」。"
            )
            return
        keys = set(TASKS) - self.done
        counts, need, short = self.demand()
        scope = "含探索估算" if self.budget else "只算精通制卡"
        partial = self.budget and self.budget.pending
        if partial:
            scope = f"含探索估算，{len(partial)} 项未估"
        if self.view == "掉落":
            self.drop_list(box, counts, need, short)
            return
        ordered = sorted(short, key=lambda k: (-short[k], k))
        if self.view == "概览":
            if (
                keys
                and self.fog is not None
                and any(self.fog.get(index(k), True) for k in keys)
            ):
                if self.budget:
                    extra = self.budget.extra.total()
                    self.label(
                        box,
                        f"精通制卡 {need.total() - extra} 颗，探索约 {extra} 颗。",
                        "title",
                    )
                    if partial:
                        self.label(
                            box,
                            f"还有 {len(partial)} 项的探索用量未能估算。",
                            "warning",
                        )
                    self.button(box, "只算精通制卡", self.toggle_estimate)
                elif self.estimate_job:
                    self.label(box, "正在估算探索用量…", "fine")
                else:
                    if self.estimate_failed:
                        self.label(box, "探索用量暂时算不出，当前只算制卡。", "warning")
                    self.button(box, "加上探索用量（估算）", self.toggle_estimate)
            if short:
                first = ordered[0]
                c = first[0]
                row = self.row(box)
                icon = self.label(row, "")
                icon.setPixmap(tile_icon(first).pixmap(QSize(60, 49)))
                icon.setFixedWidth(64)
                self.label(
                    row,
                    f"还缺 {short[first]} 颗{NAMES[c]}色 {first[1]} 号豆",
                    "headline",
                )
                self.label(box, f"去第三章刷「{FARMS[c]}」", "title")
                self.label(
                    box,
                    f"{scope}，需 {need[first]} 颗，手上有 {counts[first]} 颗。",
                    "fine",
                )
                self.button(
                    box,
                    f"查看{NAMES[c]} {first[1]} 号的掉落回想",
                    lambda: self.open_sources(first),
                )
                if len(short) > 1:
                    self.button(
                        box,
                        f"查看全部缺料（{len(short)} 种）",
                        lambda: self.switch("缺口"),
                    )
            else:
                status = "精通制卡材料齐全" if keys else "精通已全部完成"
                if self.budget:
                    status = "已估算的材料够用" if partial else "预计材料够用"
                self.label(box, status, "metric")
            self.label(
                box,
                f"库存共 {sum(counts.values()):,} 颗，还能装 {9999 - sum(counts.values()):,} 颗。",
                "fine",
            )
            row = self.row(box)
            self.button(row, "查看全部库存", lambda: self.switch("明细"), "primary")
            self.button(row, "整理多余豆子", lambda: self.switch("整理"))
            return
        row = self.row(box)
        self.button(row, "‹ 概览", lambda: self.switch("概览"))
        for v in ["明细", "缺口", "整理"]:
            self.button(
                row,
                {"明细": "全部", "缺口": "缺什么", "整理": "整理"}[v],
                lambda v=v: self.switch(v),
                "on" if v == self.view else "",
            )
        if self.view == "明细":
            row = self.row(box)
            for c in COLORS:
                self.button(
                    row,
                    NAMES[c],
                    lambda c=c: self.filter(c),
                    "on" if self.color == c else "",
                )
            self.label(box, f"点形状查掉落回想。{scope}。", "fine")
            header = self.row(box)
            self.label(header, "形状", "fine").setFixedWidth(62)
            for t in ("库存", "最高效能", "余下所需"):
                self.label(header, t, "fine")
            for j in range(1, 9):
                key = self.color + str(j)
                row = self.row(box)
                self.source_button(row, key)
                self.label(row, str(counts[key]))
                self.label(
                    row,
                    str(
                        max(
                            (v for k, v, n, _ in self.stock.rows if k == key),
                            default="—",
                        )
                    ),
                )
                self.label(row, str(need[key]), "warning" if short[key] else "fine")
        elif self.view == "缺口":
            self.label(box, f"点形状查掉落回想。{scope}。", "fine")
            if not short:
                self.label(box, "已估算的材料够用" if partial else "库存足够", "metric")
            self.page = min(self.page, max(0, (len(short) - 1) // 6))
            shown = ordered[self.page * 6 : self.page * 6 + 6]
            for k in shown:
                row = self.row(box)
                self.source_button(row, k)
                self.label(
                    row,
                    f"有 {counts[k]}    需 {need[k]}    缺 {short[k]}",
                    "warning",
                )
            if shown:
                self.label(box, "第三章可刷的回想", "fine")
                for c in dict.fromkeys(k[0] for k in shown):
                    self.label(box, f"{NAMES[c]}    {FARMS[c]}")
            self.pager(box, len(short))
        else:
            self.cleanup(box, keys)
            return
        self.label(box, "本机存档  ·  游戏存盘后更新", "fine")

    def cleanup(self, box, keys):
        if self.budget and not self.review and self.digits is None:
            self.label(
                box,
                "清理只预留精通制卡用量和每种 10 颗，探索估算不参与删除。",
                "warning",
            )
        if self.digits is not None:
            self.label(box, "输入要删除的颗数", "fine")
            self.label(box, (self.digits or "0") + " 颗", "metric")
            self.number_pad(box, self.type_digit)
            row = self.row(box)
            self.button(row, "取消", lambda: self.switch("整理"))
            self.button(
                row,
                "完成",
                lambda: self.amount(int(self.digits or 0) - self.quantity),
                "primary",
            ).setEnabled(int(self.digits or 0) > 0)
            return
        picks = pick_stacks(self.stock, keys, self.quantity)
        n = sum(t[2] for t in picks)
        ready = self.frame.scene == "粒子" and self.clean_handler is not None
        if self.review and (not ready or self.review != picks):
            self.review = None
        if self.review:
            self.label(box, f"确定删除 {n} 颗豆子？", "headline")
            self.label(
                box,
                "　".join(
                    f"{NAMES[c]} {sum(r[2] for r in picks if r[0][0] == c)}"
                    for c in COLORS
                    if any(r[0][0] == c for r in picks)
                ),
            )
            self.label(
                box,
                f"库存 {sum(self.stock.counts.values()):,} → {sum(self.stock.counts.values()) - n:,} 颗",
                "title",
            )
            self.label(
                box,
                "助手会先备份存档，再分颜色勾选并删除。清理时请勿移动鼠标。",
                "warning",
            )
        else:
            self.label(box, "点数字输入要删除的颗数", "fine")
            row = self.row(box)
            self.button(row, "−10", lambda: self.amount(-10))
            self.button(row, "−1", lambda: self.amount(-1))
            self.button(
                row, f"{self.quantity} 颗", lambda: self.type_digit("清空"), "on"
            ).setMinimumWidth(72)
            self.button(row, "+1", lambda: self.amount(1))
            self.button(row, "+10", lambda: self.amount(10))
            self.label(
                box,
                "优先删效能低、余量多的普通豆。保留未完成精通所需的豆子，每种再留 10 颗。",
                "fine",
            )
            if n != self.quantity:
                if n:
                    self.label(box, "游戏只能整组删除，凑不齐所选颗数。", "warning")
                    self.button(
                        box, f"改为 {n} 颗", lambda: self.amount(n - self.quantity)
                    )
                else:
                    self.label(box, "没有符合条件的整组。可调大数量再试。", "warning")
        if n:
            self.label(box, f"待删除　{len(picks)} 组，共 {n} 颗", "title")
        for k, v, count, _ in picks[self.page * 6 : self.page * 6 + 6]:
            row = self.row(box)
            icon = self.label(row, "")
            icon.setPixmap(tile_icon(k).pixmap(QSize(28, 22)))
            icon.setFixedWidth(36)
            self.label(row, f"{NAMES[k[0]]}色 {k[1]} 号    效能 {v}     × {count}")
        self.pager(box, len(picks))
        if self.review:
            row = self.row(box)
            self.button(row, "取消", lambda: self.switch("整理"))
            self.button(row, f"确认删除 {n} 颗", self.confirm_clean, "primary")
        else:
            if not ready:
                self.label(box, "先在游戏里打开「配方 → 粒子」。", "warning")
            else:
                self.label(
                    box,
                    "自动按效能升序检查每色前 6 行。跳过特性豆、7/8 号和效能 ≥ 750 的豆子。",
                    "fine",
                )
            self.button(
                box, "核对删除清单", lambda: self.review_clean(picks), "primary"
            ).setEnabled(ready and n == self.quantity and n > 0)

    def type_digit(self, d):
        if d == "清空":
            self.digits = ""
        elif d == "退格":
            self.digits = self.digits[:-1]
        else:
            self.digits = (self.digits + d).lstrip("0")[:4]
        self.render()

    def review_clean(self, picks):
        if (
            self.frame.scene == "粒子"
            and picks
            and sum(t[2] for t in picks) == self.quantity
        ):
            self.review = picks
            self.page = 0
            self.render()

    def confirm_clean(self):
        picks, self.review = self.review, None
        if not picks or not self.clean_handler or self.frame.scene != "粒子":
            return
        if (
            picks == pick_stacks(self.stock, set(TASKS) - self.done, self.quantity)
            and sum(t[2] for t in picks) == self.quantity
        ):
            self.clean_handler(self.frame, picks)

    def switch(self, view):
        self.view = view
        self.clean_result = ""
        self.review = self.digits = None
        self.page = 0
        self.render()

    def filter(self, c):
        self.color = c
        self.render()

    def amount(self, delta):
        self.review = self.digits = None
        self.quantity = min(9999, max(1, self.quantity + delta))
        self.page = 0
        self.render()

    def pager(self, box, n):
        if n <= 6:
            return
        row = self.row(box)
        self.button(row, "上一页", lambda: self.flip(-1)).setEnabled(self.page > 0)
        self.label(row, f"   {self.page + 1} / {(n + 5) // 6}")
        self.button(row, "下一页", lambda: self.flip(1)).setEnabled(
            (self.page + 1) * 6 < n
        )

    def flip(self, delta):
        self.page = max(0, self.page + delta)
        self.render()

    def sync(self, stock, done, fog=None):
        # 估算只对应点下按钮时的存档，不能让旧结果覆盖刚读到的进度。
        self.estimate_timer.stop()
        if self.estimate_job:
            self.estimate_job.cancel()
        self.budget = self.estimate_job = None
        self.estimate_failed = False
        self.review = self.digits = None
        self.stock = stock
        self.done = frozenset(done)
        self.fog = fog
        self.suggestion = recommend_mastery(done, fog, stock.counts if stock else None)
        self.next_key = self.suggestion.key
        if self.view not in ("缺口", "掉落"):
            self.page = 0
        self.last = None
