"""常驻游戏小窗。单独的可交互窗口，棋盘落点层始终穿透鼠标。"""

import ctypes
import os

from PIL import ImageChops, ImageStat
from PySide6.QtCore import QPoint, QRect, QSize, Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .board import tile_icon
from .encounter import forecast
from .model import COLORS, NAMES, TASKS, route, title
from .recall import POOLS, drops, gives

# 第三章中覆盖该颜色全部三档粒子的单色回想。
FARMS = {
    "r": "受众神玩弄的男人",
    "y": "宿命与恐惧",
    "g": "轻描淡写的操弄",
    "b": "牵制",
    "p": "高亢鼓噪的心",
}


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
        self.view = "明细"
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
        self.folded = not self.is_folded
        self.play_fold = False
        self.render()

    def relocate(self, requested=None):
        if self.game.isEmpty():
            return
        dx = self.game.width()
        dy = self.game.height()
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
        if not self.frame or self.frame.scene != frame.scene:
            self.play_fold = frame.scene == "演奏"
        if frame.scene != "选曲" or not self.frame or self.frame.text != frame.text:
            self.which = ""
            self.chapter = 0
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
            self.relocate()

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
            if self.active == "库存":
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
                self.label(box, "进入制成页看落点，进入装备配置看胜算。", "fine")
            self.page_widget.show()
        self.layout().activate()
        self.setFixedHeight(
            41
            if self.is_folded
            else max(
                self.layout().minimumSize().height(),
                self.layout().totalHeightForWidth(self.width()),
                self.layout().sizeHint().height(),
            )
        )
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
        if not f.plan:
            if f.scene == "拼豆":
                self.label(box, f.text, "warning")
            else:
                self.label(box, "推荐精通", "fine")
                self.label(
                    box,
                    f.text
                    if f.scene == "配方"
                    else title(self.next_key)
                    if self.next_key
                    else "精通已完成",
                    "headline",
                )
                self.label(box, "打开卡牌制成页后，白点指示落点。", "fine")
            if self.next_key:
                self.label(
                    box, f"参考摆法需要 {len(TASKS[self.next_key]['plan'])} 颗粒子"
                )
            return
        self.label(box, title(f.key), "headline")
        k = f.plan[g.step][0]
        row = self.row(box)
        icon = self.label(row, "")
        icon.setPixmap(tile_icon(k).pixmap(QSize(60, 47)))
        self.label(
            row, f"{NAMES[k[0]]}色 {k[1]} 号    {g.step + 1} / {len(f.plan)}", "metric"
        )
        count = f"库存 {self.stock.counts[k]} 颗" if self.stock else "库存待同步"
        self.label(
            box,
            ("练习  ·  " if f.key in self.done else "")
            + count
            + "    白点对准粒子中心",
            "fine",
        )
        row = self.row(box)
        self.button(row, "上一步", lambda: self.step(-1)).setEnabled(g.step > 0)
        if g.step + 1 < len(g.plan):
            self.button(row, "下一步", lambda: self.step(1), "primary")
        else:
            self.button(row, "回到第一步", lambda: self.step(-len(g.plan)), "primary")
        row = self.row(box)
        self.button(row, "单步" if g.full else "全部落点", lambda: self.toggle("full"))
        self.button(
            row, "隐藏标记" if g.markers else "显示标记", lambda: self.toggle("markers")
        )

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
                if i == 0 and "当前曲目" not in song:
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
        self.label(box, "点游戏右下的「装备配置」查看胜算。")
        self.label(box, "「开始」会直接进入演奏。", "fine")

    def battle(self, box):
        f = self.frame
        if not f.loadout:
            if f.scene == "选曲":
                self.song(box)
            elif f.scene == "配卡":
                self.label(box, "正在读取双方攻防", "headline")
                self.label(
                    box, "等数值稳定，移开遮挡。读不全时不沿用上一套卡。", "fine"
                )
            else:
                self.label(box, "等你打开卡牌配置", "headline")
                self.label(box, "进入有双方总攻防的画面，换卡后自动重算。", "fine")
            return
        v = f.loadout
        z = forecast(v, self.near)
        self.label(box, v.mode + "    " + (v.song or "当前配置"), "fine")
        self.label(box, "遭遇   ·   " + z.result, "headline")
        self.label(
            box,
            f"我方    攻 {v.attack:,}    防 {v.defense:,}\n对手    攻 {v.enemy_attack:,}    防 {v.enemy_defense:,}",
        )
        if z.output <= 1:
            self.label(box, f"输出所需基础分  ≥  {z.score:,}", "metric")
        if z.misses >= 0:
            line = (
                f"BREAK ≤ {z.misses:,} / {z.notes:,}"
                if v.notes
                else f"BREAK 占比 ≤ {z.misses / 100:.2f}%"
            )
            self.label(box, line, "metric")
        if v.notes and z.misses >= 0:
            near = (v.notes * self.near + 99) // 100
            self.label(
                box,
                f"按 {near} 个 NEAR，至少 {v.notes - near - z.misses} 个 EXACT。",
                "fine",
            )
        if z.limit >= 0:
            self.label(
                box,
                f"生存要求    BREAK 占比 < {min(100, z.survival * 100):.2f}%"
                if z.survival <= 1
                else "按基础伤害，防御足以撑完整首。",
                "fine",
            )
        self.label(box, "估计 NEAR 占比  ·  其余按 EXACT 计算", "fine")
        row = self.row(box)
        for n in (0, 5, 10, 20):
            self.button(
                row,
                f"{n}%",
                lambda n=n: self.set_near(n),
                "on" if n == self.near else "",
            )
        self.label(
            box,
            "只算遭遇，未计技能、共鸣或额外加分。",
            "fine",
        )
        self.label(
            box,
            "歌曲另算   ·   连续漏键仍可能失败。"
            + (
                f"迷失槽每漏 1 个约需 {(v.notes + 99) // 100} 个 EXACT 补回。"
                if v.notes
                else ""
            ),
            "warning",
        )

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
        self.label(
            box,
            f"{sum(counts.values()):,} / 9,999    ·    余下精通缺 {sum(short.values())} 颗",
            "headline",
        )
        row = self.row(box)
        for v in ["明细", "缺口", "整理"]:
            self.button(
                row, v, lambda v=v: self.switch(v), "on" if v == self.view else ""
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
            self.label(box, f"建议清理 {sum(picks.values())} 颗  ·  从低效能开始")
            for (k, v), n in list(picks.items())[self.page * 6 : self.page * 6 + 6]:
                row = self.row(box)
                icon = self.label(row, "")
                icon.setPixmap(tile_icon(k).pixmap(QSize(28, 22)))
                icon.setFixedWidth(36)
                self.label(row, f"{NAMES[k[0]]}色 {k[1]} 号    效能 {v}     × {n}")
            self.pager(box, len(picks))
            self.label(
                box,
                "保护余下精通用量，另留每种 10 颗。跳过高效能、稀有和带特性的粒子。只列清单，不删除。",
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
