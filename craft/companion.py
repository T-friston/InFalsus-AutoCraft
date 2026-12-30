"""常驻游戏小窗。单独的可交互窗口，棋盘落点层始终穿透鼠标。"""

import ctypes
import os
import time

from PIL import ImageChops, ImageStat
from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .board import tile_icon
from .encounter import advice, forecast, recommend
from .model import COLORS, NAMES, SHAPES, TASKS, route, title
from .recall import POOLS, drops, gives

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
        self.setWindowTitle("拼豆助手")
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
        self.color = "r"
        self.page = 0
        self.view = "概览"
        self.place_handler = None
        self.notice = ""
        self.detail = ""
        self.tolerance = 10
        self.recall = ""
        self.recall_until = 0
        self.quantity = 50
        self.stock = None
        self.done = frozenset()
        self.next_key = None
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
        self.detail = ""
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
        if self.frame and self.frame.scene == "自动摆放":
            return
        self.folded = not self.is_folded
        self.play_fold = False
        self.render()

    def relocate(self, requested=None):
        if self.game.isEmpty():
            return
        dx = self.game.width()
        dy = self.game.height()
        if self.frame and self.frame.scene == "自动摆放":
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
        ):
            self.detail = ""
            self.near = 0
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
        self.handle.setText(
            "◆  助手" if self.is_folded else "◆  拼豆助手    ·    " + f.scene
        )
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
            running = f.scene == "自动摆放"
            for btn in self.nav.values():
                btn.setVisible(not running)
            for btn in (self.small, self.big, self.collapse):
                btn.setVisible(not running)
            if running:
                self.setFixedWidth(172)
                self.handle.setText("正在摆放豆子")
                self.button(box, "停止摆放", self.guide.stop.set, "primary")
            elif self.active == "库存":
                self.inventory(box)
            elif self.active == "战前" or (
                self.active == "跟随" and f.scene in ("配卡", "选曲")
            ):
                self.battle(box)
            elif self.active == "拼豆" or f.scene in ("拼豆", "配方"):
                self.crafting(box)
            else:
                self.label(box, "下一项精通", "fine")
                self.label(
                    box,
                    title(self.next_key) if self.next_key else "当前没有待办精通",
                    "headline",
                )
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
                    "想拼豆就打开「配方」。想看能不能赢，点选曲页的「装备配置」。",
                    "fine",
                )
            self.page_widget.show()
        self.fit_height()

    def fit_height(self):
        # 隐藏时 Qt 不计算折行和按钮的大小。窗口首次显示后按实际宽度再量一次。
        layout = self.layout()
        self.body.invalidate()
        layout.invalidate()
        layout.activate()
        if self.is_folded:
            height = 41
        elif self.frame and self.frame.scene == "自动摆放":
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

    def crafting(self, box):
        f, g = self.frame, self.guide
        if self.notice:
            self.label(box, self.notice, "title")
            self.button(box, "知道了", self.clear_notice)
            return
        if not f.plan:
            if f.scene == "拼豆":
                self.label(box, f.text, "warning")
            elif f.scene == "配方":
                self.label(box, f.text, "headline")
                self.label(box, "选中这张卡，点「制成」看第一颗放哪儿。")
            elif self.next_key:
                self.label(box, "下一张先拼", "fine")
                self.label(box, title(self.next_key), "headline")
                self.label(box, "去「配方」选这张卡，点「制成」。")
            else:
                self.label(box, "精通已完成，可以任选一张练习。", "headline")
            return
        k = f.plan[g.step][0]
        self.label(
            box, title(f.key) + ("   ·   练习" if f.key in self.done else ""), "fine"
        )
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
        row = self.row(box)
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
        self.button(row, "自动拼完", lambda: self.show_detail("确认摆放")).setEnabled(
            self.place_handler is not None
        )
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
                short = self.stock.summary(set(TASKS) - self.done)[2]
                useful = [
                    f"{NAMES[k[0]]}{k[1]}（缺 {n}）"
                    for k, n in short.items()
                    if gives(chosen, k)
                ]
                if useful:
                    self.label(box, "可补  " + "、".join(useful[:4]), "title")
                elif short:
                    k = next(iter(short))
                    self.label(
                        box,
                        f"这里不掉{NAMES[k[0]]} {k[1]} 号。建议刷第三章「{FARMS[k[0]]}」。",
                        "warning",
                    )
        else:
            self.button(box, "点选回想，核对掉落", lambda: self.pick_recall(1))
        self.label(box, "想知道能不能赢？点右下的「装备配置」。")

    def show_detail(self, kind=""):
        self.detail = kind
        self.render()

    def battle(self, box):
        f = self.frame
        if not f.loadout:
            if f.scene == "选曲":
                self.song(box)
            elif f.scene == "配卡":
                self.label(box, "正在看这套卡能不能赢", "headline")
                self.label(box, "请让上下两组总攻防都露出来。", "fine")
            else:
                self.label(box, "想知道能不能赢？", "headline")
                self.label(box, "选好歌和回想，点右下角的「装备配置」。")
            return
        v = f.loadout
        z = forecast(v, self.near)
        a = advice(v, self.near, self.tolerance)
        if self.detail == "计算":
            self.button(box, "‹  返回战前建议", self.show_detail)
            self.label(box, "只估算能否赢下遭遇", "headline")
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
                box, "没算技能、共鸣和额外加分。歌曲能否通关还要看漏键的时机。", "fine"
            )
            return
        if self.detail == "换卡":
            self.button(box, "‹  返回战前建议", self.show_detail)
            self.label(box, "推荐配卡", "headline")
            self.label(box, "你通常会漏掉多少音符？", "fine")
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
                f"按 {self.near}% NEAR 估算。换卡后会重新看总攻防，技能效果另算。",
                "fine",
            )
            return
        self.label(box, a.title, "metric" if z.misses * 20 >= z.notes else "caution")
        if self.recall:
            self.label(box, "回想    " + self.recall, "fine")
        if v.song:
            self.label(box, "歌曲    " + v.song, "fine")
        row = self.row(box)
        for name, grade in (("攻击", a.attack), ("防御", a.defense)):
            badge = self.label(
                row,
                name + "   " + grade,
                "good" if grade in ("充足", "够用") else "weak",
            )
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label(box, a.action, "headline")
        self.label(box, "打歌还要看漏键情况，尽量别连续漏。", "fine")
        if self.near:
            self.label(box, f"已按 {self.near}% NEAR 估算", "fine")
        row = self.row(box)
        self.button(row, "推荐配卡", lambda: self.show_detail("换卡"), "primary")
        self.button(row, "查看详细计算", lambda: self.show_detail("计算"))

    def set_tolerance(self, n):
        self.tolerance = n
        self.render()

    def set_near(self, n):
        self.near = n
        self.render()

    def inventory(self, box):
        if self.stock is None:
            self.label(box, "等待读取粒子库存", "headline")
            self.label(
                box, "需要可识别的 V6 存档。多个存档时请先到主窗口点「读取进度」。"
            )
            return
        keys = set(TASKS) - self.done
        counts, need, short = self.stock.summary(keys)
        if self.view == "概览":
            if short:
                ordered = sorted(short, key=lambda k: (-short[k], k))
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
                    f"剩下的精通需要 {need[first]} 颗，手上有 {counts[first]} 颗。",
                    "fine",
                )
                if len(short) > 1:
                    self.button(
                        box,
                        f"查看全部缺料（{len(short)} 种）",
                        lambda: self.switch("缺口"),
                    )
            else:
                self.label(box, "豆子够用了" if keys else "精通已全部完成", "metric")
                self.label(
                    box,
                    "按参考摆法，能拼完剩下的精通。"
                    if keys
                    else "没有需要预留的精通材料。",
                    "fine",
                )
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
            header = self.row(box)
            self.label(header, "形状", "fine").setFixedWidth(57)
            for t in ("库存", "最高效能", "余下所需"):
                self.label(header, t, "fine")
            for j in range(1, 9):
                key = self.color + str(j)
                row = self.row(box)
                icon = self.label(row, "")
                icon.setPixmap(tile_icon(key).pixmap(QSize(29, 23)))
                icon.setFixedWidth(33)
                self.label(row, str(j)).setFixedWidth(20)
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
            self.label(box, "按余下全部精通的参考摆法备料", "fine")
            if not short:
                self.label(box, "库存足够", "metric")
            shown = list(short)[self.page * 6 : self.page * 6 + 6]
            for k in shown:
                self.label(
                    box,
                    f"{NAMES[k[0]]}{k[1]}   有 {counts[k]}   需 {need[k]}   缺 {short[k]}",
                    "warning",
                )
            if shown:
                self.label(box, "第三章可刷的回想", "fine")
                for c in dict.fromkeys(k[0] for k in shown):
                    self.label(box, f"{NAMES[c]}    {FARMS[c]}")
            self.pager(box, len(short))
        else:
            row = self.row(box)
            self.button(row, "−10", lambda: self.amount(-10))
            self.label(row, f"  {self.quantity} 颗")
            self.button(row, "+10", lambda: self.amount(10))
            self.button(row, "+100", lambda: self.amount(100))
            picks = self.stock.organize(keys, self.quantity)
            self.label(box, f"可整理 {sum(picks.values())} 颗，只列清单，不会删除。")
            for (k, v), n in list(picks.items())[self.page * 6 : self.page * 6 + 6]:
                row = self.row(box)
                icon = self.label(row, "")
                icon.setPixmap(tile_icon(k).pixmap(QSize(28, 22)))
                icon.setFixedWidth(36)
                self.label(row, f"{NAMES[k[0]]}色 {k[1]} 号    效能 {v}     × {n}")
            self.pager(box, len(picks))
            self.label(
                box,
                "先预留精通用量和每种 10 颗，再挑效能低的普通豆子。",
                "fine",
            )
        self.label(box, "本机存档  ·  游戏存盘后更新", "fine")

    def switch(self, view):
        self.view = view
        self.page = 0
        self.render()

    def filter(self, c):
        self.color = c
        self.render()

    def amount(self, delta):
        self.quantity = min(9999, max(0, self.quantity + delta))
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

    def sync(self, stock, done):
        self.stock = stock
        self.done = frozenset(done)
        self.next_key = next(route(done), None)
        self.page = 0
        self.last = None
