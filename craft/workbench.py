"""桌面端。三个工作区共享同一个游戏连接与草稿。"""

import ctypes
import json
import os
import threading
import time
from collections import Counter
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import APP_NAME
from .automatic import (
    QueuePlayer,
    available_tasks,
    exploration_issue,
    matches,
)
from .binview import inventory_page
from .board import INK, Board, Guide, TileButton, symbol, tile_icon
from .cleaner import Cleaner
from .desktop import targets, viewport
from .encounter import analyze, battle_lines
from .exploration import Explorer, schedule
from .hud_placement import place_tracked
from .model import (
    BOARDS,
    COLORS,
    DATA,
    NAMES,
    SHAPES,
    TAGS,
    TASKS,
    cells,
    describe,
    evaluate,
    index,
    infusion_level,
    levels,
    load_draft,
    needs,
    needs_infusion,
    passes,
    read_fog,
    read_progress,
    required_infusion,
    route,
    share,
    shortage,
    skills_ready,
    title,
    validate,
)
from .panels import Metrics, Portrait
from .planning import battle, cleanup, materials
from .recommend import recommend as recommend_mastery
from .share_dialog import ShareDialog
from .solve_dialog import SolveDialog
from .solver import efficiency, estimated_values, orphan_count
from .stock import pick_stacks, read_stock
from .tracking import Frame, Tracker, reference_frame, watch

# 只列实际执行制成并核对过进度的项。新增配方不会自动标为已验证。
VERIFIED = frozenset(
    [
        "0.2",
        "0.3",
        "1.1",
        "2.1",
        "2.2",
        "2.3",
        "3.1",
        "3.2",
        "3.3",
        "4.3",
        "5.1",
        "6.1",
        "7.1",
        "7.2",
        "8.1",
        "8.2",
        "8.3",
        "9.1",
        "9.2",
        "9.3",
        "10.1",
        "10.2",
        "10.3",
        "11.1",
        "11.2",
        "11.3",
        "12.1",
        "13.1",
        "13.2",
        "14.1",
        "14.2",
        "15.1",
        "15.2",
        "16.1",
        "16.2",
        "17.1",
        "17.2",
        "18.1",
        "18.2",
        "19.1",
        "19.2",
        "20.1",
        "20.2",
        "21.1",
        "21.2",
        "22.1",
        "22.2",
        "23.1",
        "23.2",
        "24.1",
        "24.2",
        "25.1",
        "25.2",
        "26.1",
        "26.2",
        "27.1",
        "27.2",
        "28.1",
        "29.1",
        "30.1",
        "30.2",
        "31.1",
        "32.1",
        "33.1",
        "33.2",
        "34.1",
        "34.2",
        "35.1",
        "35.2",
        "36.1",
        "36.2",
        "37.1",
        "37.2",
        "38.1",
        "38.2",
        "38.3",
        "39.1",
        "39.2",
        "39.3",
        "40.1",
        "40.2",
        "41.1",
    ]
)


def layout(parent=None, h=False, pad=0, gap=10):
    l = (QHBoxLayout if h else QVBoxLayout)(parent)
    l.setContentsMargins(pad, pad, pad, pad)
    l.setSpacing(gap)
    return l


def row(v, gap=8):
    r = layout(h=True, gap=gap)
    v.addLayout(r)
    return r


def widget(l, w, stretch=0):
    l.addWidget(w, stretch)
    return w


def label(l, t="", style="", wrap=False):
    w = QLabel(t)
    w.setObjectName(style)
    w.setWordWrap(wrap)
    return widget(l, w)


def button(l, t, fn, style="", icon=""):
    w = QPushButton(t)
    w.setObjectName(style)
    w.setCursor(Qt.CursorShape.PointingHandCursor)
    if icon:
        w.setProperty("symbol", icon)
        w.setIconSize(QSize(20, 20))
    w.clicked.connect(lambda: fn())
    return widget(l, w)


def panel(l, stretch=1, pad=18):
    w = widget(l, QWidget(), stretch)
    w.setObjectName("panel")
    return layout(w, pad=pad, gap=12)


def spin(n=0, maximum=100000000):
    s = QSpinBox()
    s.setRange(0, maximum)
    s.setValue(n)
    s.setGroupSeparatorShown(True)
    return s


class Combo(QComboBox):
    def paintEvent(self, event):
        from PySide6.QtGui import QPainter, QPen

        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor("#8494ad"), 1.6))
        x, y = self.width() - 15, self.height() // 2
        p.drawLine(x - 4, y - 2, x, y + 2)
        p.drawLine(x, y + 2, x + 4, y - 2)
        p.end()


def combo(l, items):
    c = widget(l, Combo())
    c.addItems(items)
    return c


def style(dark, scale):
    bg, card, ink, muted, line, hover, sel, accent = (
        (
            "#15171c",
            "#20232b",
            "#eef1f8",
            "#a3aec0",
            "#343a46",
            "#2b303c",
            "#203856",
            "#79b8ff",
        )
        if dark
        else (
            "#f2f5f9",
            "#ffffff",
            "#202939",
            "#65748b",
            "#dce3ed",
            "#eef3f9",
            "#e5f0ff",
            "#1766ce",
        )
    )
    return f"""
    QWidget {{color:{ink}; font-family:'Microsoft YaHei UI'; font-size:{scale}px;}}
    QMainWindow,QDialog,QWidget#base {{background:{bg};}}
    QWidget#panel, QWidget#header {{background:{card};border:1px solid {line};border-radius:10px;}}
    QWidget#header {{border-radius:0;border:0;border-bottom:1px solid {line};}}
    QLabel {{background:transparent;}}
    QLabel#brand {{font-size:20px;font-weight:600;}}
    QLabel#title {{font-size:{scale + 4}px;font-weight:600;}}
    QLabel#big {{font-size:{scale + 11}px;font-weight:600;}}
    QLabel#muted {{color:{muted};font-size:{scale - 1}px;}}
    QLabel#blue {{color:{accent};font-weight:600;}}
    QLabel#tip {{color:{accent};background:{sel};padding:10px 12px;border-radius:7px;}}
    QPushButton,QToolButton,QLineEdit,QComboBox,QSpinBox {{
      background:{card};border:1px solid {line};border-radius:6px;padding:7px 11px;min-height:{scale + 5}px;}}
    QComboBox::drop-down {{width:22px;border:0;}}
    QComboBox {{padding-right:24px;}}
    QComboBox QAbstractItemView {{background:{card};selection-background-color:{sel};selection-color:{ink};}}
    QPushButton:hover,QToolButton:hover,QPushButton#flat:hover {{background:{hover};color:{accent};}}
    QPushButton:checked,QToolButton:checked {{color:{accent};background:{sel};border:1px solid {accent};}}
    QPushButton#flat {{background:transparent;border:0;padding:5px 8px;color:{muted};}}
    QPushButton#nav {{background:transparent;border:0;border-bottom:3px solid transparent;border-radius:0;padding:9px 9px;color:{muted};font-size:{scale + 1}px;}}
    QPushButton#nav:checked {{color:{accent};border-bottom:3px solid {accent};font-weight:600;}}
    QPushButton#start {{color:white;background:#216fd7;border:none;min-height:32px;font-size:{scale + 2}px;font-weight:600;}}
    QPushButton#start:hover {{background:#135fc2;}}
    QPushButton:disabled {{color:{muted};background:{bg};}}
    QLineEdit:focus,QSpinBox:focus {{border-color:{accent};}}
    QListWidget,QPlainTextEdit,QTableWidget,QScrollArea {{background:transparent;border:0;outline:none;gridline-color:{line};}}
    QListWidget::item {{padding:5px 6px;border:0;border-radius:5px;min-height:{scale + 15}px;}}
    QListWidget::item:hover {{background:{hover};}}
    QListWidget::item:selected {{color:{accent};background:{sel};}}
    QListWidget::indicator,QCheckBox::indicator {{width:17px;height:17px;}}
    QListWidget::indicator:unchecked {{border:1px solid #8da0bc;border-radius:4px;width:15px;height:15px;}}
    QListWidget::indicator:checked {{border:1px solid {accent};border-radius:4px;width:15px;height:15px;background:{sel};}}
    QCheckBox {{spacing:8px;}}
    QHeaderView::section {{background:{hover};border:none;padding:8px;}}
    QScrollBar:vertical {{background:transparent;width:9px;}}
    QScrollBar::handle:vertical {{background:{line};border-radius:4px;min-height:30px;}}
    QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {{height:0;}}
    QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {{background:transparent;}}
    QSplitter::handle {{background:transparent;}}
    """


class QueueDelegate(QStyledItemDelegate):
    def paint(self, painter, option, idx):
        super().paint(painter, option, idx)
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, idx)
        if opt.checkState == Qt.CheckState.Checked:
            box = opt.widget.style().subElementRect(
                QStyle.SubElement.SE_ItemViewItemCheckIndicator, opt, opt.widget
            )
            painter.save()
            painter.setPen(QColor("#4081e9"))
            font = painter.font()
            font.setBold(True)
            font.setPixelSize(14)
            painter.setFont(font)
            painter.drawText(box, Qt.AlignmentFlag.AlignCenter, "✓")
            painter.restore()


class Studio(QMainWindow):
    message = Signal(str)
    finished = Signal(object)
    observed = Signal(object)

    def __init__(self, workspace=None):
        super().__init__()
        self.workspace = (
            workspace
            or Path(os.getenv("LOCALAPPDATA", Path.home()))
            / "InFalsus-AutoCraft"
            / "workbench.json"
        )
        self.order = list(route())
        self.key = self.order[0]
        self.chosen = set()
        self.done = set()
        self.file = None
        self.fog = None
        self.drafts = {}
        self.bookmarks = {}
        self.history = {}
        self.dark = False
        self.room_dark = True
        self.scale = 16
        self.stock = {}
        self.focused = False
        self.busy = False
        self.stop = threading.Event()
        self.guide = Guide()
        self.hud_choice = ""
        self.guide.panel.mastery_handler = self.mastery_from_hud
        self.guide.panel.place_handler = self.place_from_hud
        self.guide.panel.clean_handler = self.clean_from_hud
        self.hud_enabled = True
        self.hud_stop = None
        self.hud_config = None
        self.stock_stamp = None
        self.last_reading = None
        self.closing = False
        self.live = workspace is None
        self.observed.connect(self.on_frame)
        self.portraits = {}
        self.mode = ""
        self.restore()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(symbol("logo", "#fff"))
        self.setMinimumSize(1100, 690)
        a = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1810, int(a.width() * 0.90)), min(1100, int(a.height() * 0.89)))
        self.root = QWidget()
        self.root.setObjectName("base")
        self.setCentralWidget(self.root)
        v = layout(self.root, gap=0)
        self.header = widget(v, QWidget())
        self.header.setObjectName("header")
        top = layout(self.header, True, gap=6)
        top.setContentsMargins(22, 0, 20, 0)
        logo = label(top)
        logo.setPixmap(symbol("logo", "#fff").pixmap(36, 36))
        label(top, APP_NAME, "brand")
        top.addSpacing(14)
        self.tabs = []
        for i, (name, icon) in enumerate(
            [("自动脚本", "check"), ("拼豆工坊", "grid"), ("游戏内辅助", "screen")]
        ):
            b = button(top, "  " + name, lambda i=i: self.tab(i), "nav", icon)
            b.setCheckable(True)
            b.setFixedHeight(62)
            self.tabs.append(b)
        top.addStretch()
        self.connection = label(top, "", "muted")
        top.addSpacing(10)
        button(top, "A−", lambda: self.theme(-1), "flat").setToolTip("缩小文字")
        button(top, "A+", lambda: self.theme(1), "flat").setToolTip("放大文字")
        self.appearance = button(top, "", self.toggle, "flat", "moon")
        self.stack = widget(v, QStackedWidget(), 1)
        self.queue_page()
        self.editor_page()
        self.guide_page()
        self.footer = widget(v, QWidget())
        bottom = layout(self.footer, h=True, gap=8)
        bottom.setContentsMargins(22, 0, 24, 12)
        self.status = label(bottom, "就绪", "muted")
        bottom.addStretch()
        self.count = label(bottom, "", "blue")
        self.message.connect(self.log)
        self.finished.connect(self.end)
        for key, fn in [
            ("F11", self.focus),
            ("Shift+F11", self.sides),
            ("Ctrl+Z", self.undo),
            ("Ctrl+Y", self.redo),
            ("Escape", self.cancel),
            ("Ctrl+S", self.save),
        ]:
            QShortcut(QKeySequence(key), self, activated=fn)
        self.theme()
        self.rebuild()
        self.select(self.key)
        self.tab(0)
        self.ping()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.ping)
        self.timer.start(1800)
        self.log("已载入 42 张配方和 85 项精通。")

        if not self.done:
            self.log("可读取游戏存档，跳过已经完成的精通。")

    def restore(self):
        path = (
            self.workspace
            if self.workspace.exists()
            else self.workspace.with_name("drafts.json")
        )
        try:
            if not path.exists() or path.stat().st_size > 500000:
                return
            d = json.loads(path.read_text(encoding="utf8"))
            for field, target in [
                ("drafts", self.drafts),
                ("bookmarks", self.bookmarks),
            ]:
                for k, v in d[field].items():
                    if k in TASKS:
                        target[k] = validate(index(k), v)
            self.chosen = set(d["queue"]) & TASKS.keys()
            if d["key"] in TASKS:
                self.key = d["key"]
            if set(d.get("order", [])) == TASKS.keys() and len(d["order"]) == len(
                TASKS
            ):
                self.order = d["order"]
            self.hud_enabled = bool(d.get("hud_enabled", True))
            self.guide.panel.restore(d.get("hud", {}))
            self.dark = bool(d.get("dark"))
            self.room_dark = bool(d.get("room_dark", True))
            self.scale = max(14, min(20, int(d.get("scale", 16))))
            self.stock = {
                k: v
                for k, v in d.get("stock", {}).items()
                if k in SHAPES and type(v) == int and 0 <= v <= 9999
            }
        except (
            OSError,
            ValueError,
            TypeError,
            AttributeError,
            KeyError,
            RecursionError,
        ):
            return

    def persist(self):
        self.workspace.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "key": self.key,
            "queue": sorted(self.chosen),
            "order": self.order,
            "drafts": self.drafts,
            "bookmarks": self.bookmarks,
            "hud_enabled": self.hud_enabled,
            "hud": self.guide.panel.settings(),
            "dark": self.dark,
            "room_dark": self.room_dark,
            "scale": self.scale,
            "stock": self.stock,
        }
        tmp = self.workspace.with_suffix(".tmp")
        tmp.write_text(json.dumps(data), encoding="utf8")
        tmp.replace(self.workspace)

    def ping(self):
        ok = os.name == "nt" and ctypes.windll.user32.FindWindowW(
            "UnityWndClass", "In Falsus"
        )
        self.connection.setText("●  游戏已启动" if ok else "○  游戏未启动")
        if self.busy and self.mode in ("队列", "探索", "探索精通") and self.file:
            self.refresh_running()
        if self.live and self.hud_enabled and not self.busy and not self.closing:
            self.start_hud()

    def refresh_running(self):
        # 自动任务时小窗暂停，主窗口仍按游戏实际写入的进度更新。
        try:
            stamp = (str(self.file), Path(self.file).stat().st_mtime_ns)
            if stamp == self.stock_stamp:
                return
            done = read_progress(self.file)
            if self.done - done:
                return
            self.done = done
            self.sync_stock()
            if self.mode == "探索":
                self.chosen = {k for k in self.chosen if (self.fog or {}).get(index(k))}
            else:
                self.chosen -= done
            self.rebuild()
            self.render()
        except (OSError, ValueError):
            return

    def page(self):
        w = QWidget()
        self.stack.addWidget(w)
        return layout(w, True, 18, 15)

    def toggle(self):
        self.dark = not self.dark
        self.theme()

    def theme(self, diff=0):
        self.scale = max(14, min(20, self.scale + diff))
        self.appearance.setProperty("symbol", "sun" if self.dark else "moon")
        self.appearance.setText("  浅色" if self.dark else "  深色")
        self.setStyleSheet(style(self.dark, self.scale))
        self.ink = "#b8c6d9" if self.dark else "#556786"
        for b in self.findChildren(QPushButton):
            if b.property("symbol"):
                b.setIcon(
                    symbol(
                        b.property("symbol"),
                        "#ffffff" if b.objectName() == "start" else self.ink,
                    )
                )
        for b in self.findChildren(Board):
            b.dark = self.dark
            b.update()
        self.rebuild()
        self.palette()

    def tab(self, i):
        self.board.cancel_drag()
        if self.focused and i != 1:
            self.focus()
        self.stack.setCurrentIndex(i)
        for j, b in enumerate(self.tabs):
            b.setChecked(j == i)
        self.render()

    def queue_page(self):
        l = self.page()
        left = panel(l, 32)
        r = row(left)
        label(r, "精通队列", "title")
        r.addStretch()
        button(r, "读取进度", self.read)
        r = row(left)
        self.search = widget(r, QLineEdit(), 1)
        self.search.setPlaceholderText("搜索卡牌")
        self.search.setClearButtonEnabled(True)
        self.filter = combo(r, ["全部任务", "未完成", "可挑战", "已勾选", "已完成"])
        label(left, "单击看摆法，勾选加入任务，拖动调整顺序。", "muted", True)
        self.list = widget(left, QListWidget(), 1)
        self.list.setItemDelegate(QueueDelegate(self.list))
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setSpacing(1)
        self.list.model().rowsMoved.connect(self.moved)
        self.list.currentItemChanged.connect(self.picked)
        self.list.itemChanged.connect(self.checked)
        self.search.textChanged.connect(self.rebuild)
        self.filter.currentIndexChanged.connect(self.rebuild)
        r = row(left, 2)
        button(r, "全选", lambda: self.bulk(1), "flat")
        button(r, "反选", lambda: self.bulk(2), "flat")
        button(r, "清空", lambda: self.bulk(0), "flat")
        r.addStretch()
        button(r, "恢复顺序", self.reset_order, "flat")
        self.runmode = combo(
            left,
            [
                "一条龙 · 自动探索和精通",
                "自动摆放  ·  当前参考方案",
                "仅检查  ·  当前参考方案",
                "只做精通  ·  跳过待探索",
                "只做探索  ·  不制卡",
                "按勾选 · 自动探索和精通",
            ],
        )
        self.fill_map = widget(left, QCheckBox("精通完成后补齐剩余探索"))
        self.fill_map.setChecked(True)
        self.runbutton = button(left, "开始任务", self.run_queue, "start", "play")
        center = panel(l, 38)
        r = row(center)
        label(r, "任务设置", "title")
        r.addStretch()
        button(r, "去试拼", lambda: self.tab(1))
        self.name = label(center, "", "big", True)
        self.goal = label(center, "", "blue", True)
        self.preview = widget(center, Board(), 1)
        self.reward = label(center, "", "", True)
        self.need = label(center, "", "muted", True)
        self.verified = label(center, "", "muted", True)
        self.instruction = label(center, "", "tip", True)
        self.runmode.currentIndexChanged.connect(self.mode_changed)
        self.mode_changed()
        right = panel(l, 30)
        r = row(right)
        label(r, "运行日志", "title")
        r.addStretch()
        self.logs = QPlainTextEdit()
        button(r, "清空", self.logs.clear, "flat")
        self.logs.setReadOnly(True)
        self.logs.document().setMaximumBlockCount(500)
        widget(right, self.logs, 1)
        self.suggested = label(right, "", "blue", True)
        button(right, "定位下一项推荐精通", self.recommend)
        button(right, "查看队列材料", lambda: self.inventory(True))
        button(right, "自动清理豆子", self.open_cleanup)

    def mode_changed(self):
        if hasattr(self, "count"):
            self.counts()
        self.fill_map.setVisible(self.runmode.currentIndex() == 0)
        self.instruction.setText(
            [
                "一条龙会处理所有未完成的精通，无需勾选。缺格子先探索，够用就制卡。只想做几张时选「按勾选」。",
                "在游戏里打开这张卡的空棋盘，缩到最小。助手摆完就停，最后由你点「制成」。",
                "打开这张卡的空棋盘并缩到最小。助手会移动棋盘、翻页核对豆子，检查结果见右侧日志。",
                "只做现在能完成的精通，未探索的区域会跳过。",
                "勾选同一张卡的任一项即可。包括已精通的卡，尽量探索剩余区域。消耗豆子，不制卡。",
                "只做勾选的精通。自动探索所需格子，再制卡领取奖励。",
            ][self.runmode.currentIndex()]
        )

    def moved(self, *args):
        self.order = [
            self.list.item(n).data(Qt.ItemDataRole.UserRole)
            for n in range(self.list.count())
        ]
        self.log("已调整队列，启动时会检查前置技能。")

    def reset_order(self):
        self.order = list(route())
        self.rebuild()

    def picked(self, item, *args):
        if item:
            self.select(item.data(Qt.ItemDataRole.UserRole))

    def checked(self, item):
        k = item.data(Qt.ItemDataRole.UserRole)
        if item.checkState() == Qt.CheckState.Checked:
            self.chosen.add(k)
        else:
            self.chosen.discard(k)
        self.counts()
        if self.filter.currentIndex() == 3:
            QTimer.singleShot(0, self.rebuild)

    def bulk(self, v):
        visible = {
            self.list.item(j).data(Qt.ItemDataRole.UserRole)
            for j in range(self.list.count())
            if not self.list.item(j).isHidden()
        }
        if self.runmode.currentIndex() == 4:
            visible = {k for k in visible if (self.fog or {}).get(index(k))}
        else:
            visible -= self.done
        if v == 1:
            self.chosen |= visible
        elif v == 2:
            self.chosen ^= visible
        else:
            self.chosen.clear()
        self.rebuild()

    def counts(self):
        detail = f"已勾选   {len(self.chosen)}"
        if self.runmode.currentIndex() == 0:
            detail = "一条龙"
            if self.fog is not None:
                complete = sum(not h for h in self.fog.values())
                detail = f"完全探索   {complete} / {len(BOARDS)}"
        self.count.setText(
            f"精通   {len(self.done)} / {len(TASKS)}      ·      {detail}"
        )

    def rebuild(self, *args):
        self.list.blockSignals(True)
        self.list.clear()
        query = self.search.text().strip().lower()
        f = self.filter.currentIndex()
        for k in self.order:
            done = k in self.done
            name = title(k)
            it = QListWidgetItem(
                symbol("drag", self.ink), name + ("   ✓" if done else "")
            )
            it.setData(Qt.ItemDataRole.UserRole, k)
            issue = "" if done else exploration_issue(k, self.fog)
            it.setToolTip(issue or ("拖动排序    " + describe(k)))
            if issue:
                it.setText(name + "   ·   " + issue)
            it.setCheckState(
                Qt.CheckState.Checked if k in self.chosen else Qt.CheckState.Unchecked
            )
            it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsDropEnabled)
            self.list.addItem(it)
            if done:
                it.setForeground(QColor("#8795ab"))
            ok = [
                True,
                not done,
                not done and not issue and skills_ready(k, self.done),
                k in self.chosen,
                done,
            ][f]
            it.setHidden(
                not ok or query not in (name + k + BOARDS[index(k)]["code"]).lower()
            )
            if self.key == k:
                self.list.setCurrentItem(it)
        self.list.blockSignals(False)
        self.counts()

    def update_suggestion(self):
        tip = self.priority()
        suggestion = "推荐先做    " + title(tip.key) if tip.key else tip.reason
        self.suggested.setText(
            suggestion + ("\n" + tip.reason + "，" + tip.action if tip.key else "")
        )
        self.nextlabel.setText(suggestion)

    def priority(self):
        stock = self.guide.panel.stock
        return recommend_mastery(self.done, self.fog, stock.counts if stock else None)

    def recommend(self):
        tip = self.priority()
        key = tip.key
        if not key:
            return self.log(tip.reason)
        self.log(f"{title(key)}  {tip.reason}，{tip.action}")
        self.search.clear()
        self.filter.setCurrentIndex(0)
        self.select(key)
        self.rebuild()
        self.list.scrollToItem(self.list.currentItem())

    def read(self):
        folder = Path.home() / "AppData/LocalLow/lowiro/infalsus"
        files = list(folder.glob("*/release/savestate_V6.sav"))
        path = (
            files[0]
            if len(files) == 1
            else QFileDialog.getOpenFileName(
                self, "选择游戏存档", str(folder), "savestate_V6.sav (savestate_V6.sav)"
            )[0]
        )
        if not path:
            return False
        try:
            self.done, self.fog = read_progress(path), read_fog(path)
        except (ValueError, OSError) as exc:
            self.log(str(exc))
            return False
        self.file = path
        self.sync_stock(True)
        self.full.setChecked(False)
        if self.runmode.currentIndex() != 4:
            self.chosen -= self.done
        self.rebuild()
        self.render()
        self.log(f"只读导入成功，已完成 {len(self.done)} 项精通。")
        return True

    def selector(self, l):
        c = combo(l, [title(k) for k in self.default])
        c.setMaxVisibleItems(16)
        c.currentIndexChanged.connect(lambda i: self.select(self.default[i]))
        return c

    def editor_page(self):
        self.default = list(route())
        self.room = QWidget()
        self.room.setObjectName("room")
        self.stack.addWidget(self.room)
        col = layout(self.room, pad=10, gap=6)
        r = row(col, 6)
        label(r, "  卡牌制成   ", "title")
        self.edselect = self.selector(r)
        button(r, "撤销", self.undo)
        button(r, "重做", self.redo)
        button(r, "居中", lambda: self.board.home())
        r.addStretch()
        button(r, "打开", self.load)
        button(r, "保存", self.save)
        button(r, "分享", self.share_draft).setToolTip(
            "复制自己的分享码，或粘贴预览别人的摆法"
        )
        self.night = button(r, "浅色棋盘", self.room_theme)
        button(r, "重置面板", lambda: self.change([]))
        self.focusbtn = button(r, "沉浸  F11", self.focus)
        self.focusbtn.setToolTip("F11 全屏制卡，Shift+F11 切换两侧面板")
        self.night.setText("浅色棋盘" if self.room_dark else "深色棋盘")
        l = layout(h=True, gap=8)
        col.addLayout(l, 1)
        self.left = widget(l, QWidget(), 22)
        self.left.setMinimumWidth(236)
        self.left.setMaximumWidth(286)
        v = layout(self.left, gap=4)
        self.metrics = widget(v, Metrics(), 1)
        self.metrics.setToolTip(
            "惩罚栏中间是占用量 / 耐性，右侧是抵消后剩余的惩罚。超界按颗计，重叠按格计。"
        )
        r = row(v, 5)
        self.full = widget(r, QCheckBox("模拟满技能"))
        r.addStretch()
        button(r, "读取进度", self.read).setToolTip("只读导入精通、探索和豆子库存")
        self.full.setToolTip(
            "勾选后按技能全解锁计算。取消勾选后按已读取的精通进度计算。"
        )
        self.full.setChecked(True)
        self.full.toggled.connect(self.render)
        self.board = widget(l, Board(True), 65)
        self.board.changed.connect(self.change)
        self.board.trial.connect(self.trial)
        self.right = widget(l, QWidget(), 20)
        self.right.setMinimumWidth(208)
        self.right.setMaximumWidth(265)
        v = layout(self.right, gap=5)
        self.solve_button = button(v, "智能求解", self.solve_draft, "start")
        self.solve_button.setToolTip("按库存和技能寻找零惩罚摆法，可保留已放的豆子")
        self.solve_hints = {}
        self.excluded_shapes = set()

        self.portrait = widget(v, Portrait(), 1)
        self.portrait.setToolTip("跟随游戏打开对应棋盘，即可在本次会话中显示卡面")
        r = row(v, 4)
        button(r, "提示一颗", self.hint)
        button(r, "参考摆法", self.answer)
        self.extra = button(
            v, "载入进阶方案", lambda: self.change(DATA["extras"][str(self.i)])
        )
        button(v, "带入游戏辅助", self.use_draft).setToolTip(
            "将草稿带到辅助页。试拼不会消耗游戏里的豆子。"
        )
        r = row(col, 6)
        self.trialinfo = label(r, "", "muted")
        r.setStretch(0, 1)
        self.trialinfo.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred
        )
        self.quality = button(r, "低效能试算", self.switch_quality)
        self.quality.setToolTip(
            "按库存中每种形状的最低或最高效能试算。不会更改单张制卡设置。"
        )
        self.quality.setCheckable(True)
        self.trialinfo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.trialinfo.setMinimumWidth(1)
        r = row(col, 5)
        label(r, "   色彩（升序） ", "muted")
        self.colors = []
        for c in COLORS:
            b = button(r, NAMES[c], lambda c=c: self.choose(c + "1"))
            b.setCheckable(True)
            b.setFixedSize(53, 33)
            self.colors.append(b)
        r.addStretch()
        self.diff = label(r, "", "muted")
        button(r, "记住摆法", self.bookmark).setToolTip(
            "保留当前摆法，继续试拼时可对比攻防和惩罚。"
        )
        button(r, "交换", self.swap).setToolTip("把当前摆法和上次记住的摆法对调。")
        self.stockbtn = button(r, "核对库存", lambda: self.inventory(False))
        self.stockbtn.setToolTip("手动填写各形状库存，或点左侧「读取进度」自动导入")
        r = row(col, 4)
        r.addStretch()
        button(r, "❮", lambda: self.step_color(-1), "arrow").setToolTip("上一种颜色")
        self.tiles = []
        for n in range(1, 9):
            b = widget(r, TileButton(self.board, n))
            b.setFixedSize(80, 62)
            b.setIconSize(QSize(55, 37))
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _, n=n: self.choose(self.board.piece[0] + str(n)))
            self.tiles.append(b)
            QShortcut(
                QKeySequence(str(n)),
                self,
                activated=lambda n=n: (
                    self.choose(self.board.piece[0] + str(n))
                    if self.stack.currentIndex() == 1
                    else None
                ),
            )
        button(r, "❯", lambda: self.step_color(1), "arrow").setToolTip("下一种颜色")
        r.addStretch()

    def room_theme(self):
        self.room_dark = not self.room_dark
        self.night.setText("浅色棋盘" if self.room_dark else "深色棋盘")
        self.palette()

    def focus(self):
        if self.stack.currentIndex() != 1:
            return
        self.focused = not self.focused
        self.header.setVisible(not self.focused)
        self.footer.setVisible(not self.focused)
        self.focusbtn.setText("退出  F11" if self.focused else "沉浸  F11")
        if self.focused:
            self.was_maximized = self.isMaximized()
            self.showFullScreen()
        else:
            self.left.show()
            self.right.show()
            if self.was_maximized:
                self.showMaximized()
            else:
                self.showNormal()

    def sides(self):
        if self.stack.currentIndex() == 1:
            show = self.left.isHidden()
            self.left.setVisible(show)
            self.right.setVisible(show)

    def step_color(self, direction):
        i = (COLORS.index(self.board.piece[0]) + direction) % len(COLORS)
        self.choose(COLORS[i] + self.board.piece[1])

    def choose(self, k):
        self.board.piece = k
        self.board.hint = None
        self.board.update()
        self.palette()

    def palette(self):
        c = self.board.piece[0]
        self.board.dark = self.room_dark
        self.board.update()
        bg, fg, btn, border, muted = (
            ("#07121c", "#dbebf3", "#122634", "#355566", "#90acbb")
            if self.room_dark
            else ("#e9f2f6", "#193a50", "#f6fcff", "#9dbccc", "#425e73")
        )
        self.room.setStyleSheet(f"""
            QWidget#room {{background:{bg};}}
            QLabel,QCheckBox {{color:{fg};font-size:{min(self.scale, 16)}px;}}
            QLabel#title {{font-size:19px;color:{fg};}}
            QLabel#muted {{color:{muted};font-size:13px;}}
            QPushButton,QToolButton,QComboBox {{border:1px solid {border};border-radius:1px;color:{fg};background:{btn};padding:5px 11px;min-height:19px;font-size:{min(self.scale, 15)}px;}}
            QPushButton:hover,QToolButton:hover {{border-color:#49cfed;}}
            QPushButton#start {{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #7adbd2,stop:0.6 #9ff6eb,stop:1 #5dc5c1);color:#052530;min-height:27px;border:2px solid #95fff0;}}
            QPushButton#start:hover {{background:#bdfff3;}}
            QPushButton#arrow {{padding:0 18px;font-size:22px;min-height:60px;}}
            QComboBox QAbstractItemView {{background:{bg};color:{fg};selection-background-color:#184f65;selection-color:white;}}
            QCheckBox::indicator:unchecked {{border:1px solid {muted};background:{btn};}}
            QCheckBox::indicator:checked {{border:3px double {btn};background:#55cdd6;}}
            QToolButton {{background:{"#071018" if self.room_dark else btn};border:1px solid {bg};}}
        """)
        for code, b in zip(COLORS, self.colors):
            b.setChecked(c == code)
            b.setStyleSheet(
                f"QPushButton {{padding:0;border:1px solid {INK[code]}; color:{INK[code]};font-weight:600;}} QPushButton:checked {{background:{INK[code]};color:white;}}"
            )
        for n, b in enumerate(self.tiles, 1):
            k = c + str(n)
            b.setToolTip(f"{NAMES[c]}色 {n} 号    拖到棋盘，或单击后放置")
            b.setText(f"{n}  ×{self.stock[k]}" if k in self.stock else f"{n} 号")
            b.setIcon(tile_icon(k))
            b.setChecked(k == self.board.piece)
            b.setStyleSheet(
                f"QToolButton {{padding:0;font-size:12px;}} QToolButton:checked {{border:2px solid {INK[c]};background:#b9e5ef;color:#0c2835;}}"
            )

    def select(self, k):
        self.board.cancel_drag()
        self.key = k
        self.i = index(k)
        for c in [self.edselect, self.hudselect]:
            c.blockSignals(True)
            c.setCurrentIndex(self.default.index(k))
            c.blockSignals(False)
        self.list.blockSignals(True)
        self.list.setCurrentRow(self.order.index(k))
        self.list.blockSignals(False)
        self.board.home()
        self.choose(BOARDS[self.i]["color"] + "1")
        self.render()

    @property
    def plan(self):
        return self.drafts.get(self.key, [])

    def change(self, plan):
        plan = validate(self.i, plan)
        if self.plan == plan:
            return
        back, forward = self.history.setdefault(self.key, ([], []))
        back.append(self.plan)
        forward.clear()
        self.drafts[self.key] = plan
        self.render()

    def transfer(self, reverse=False):
        if self.stack.currentIndex() != 1:
            return
        a, b = self.history.setdefault(self.key, ([], []))
        if reverse:
            a, b = b, a
        if a:
            b.append(self.plan)
            self.drafts[self.key] = a.pop()
            self.render()

    def undo(self):
        self.transfer()

    def redo(self):
        self.transfer(True)

    def switch_quality(self):
        self.quality.setText("高效能试算" if self.quality.isChecked() else "低效能试算")
        self.render()

    def solve_draft(self):
        self.board.cancel_drag()
        dialog = SolveDialog(self)
        accepted = dialog.exec()
        dialog.deleteLater()
        if not accepted or not dialog.selected:
            return
        if dialog.hint_only:
            self.solve_hints[self.key] = dialog.selected
            self.hint()
        else:
            self.solve_hints.pop(self.key, None)
            self.change(list(dialog.selected))

    def hint(self):
        selected = self.solve_hints.get(self.key)
        if selected and Counter(self.plan) - Counter(selected):
            self.solve_hints.pop(self.key, None)
            return self.trialinfo.setText(
                "摆法已改变，请重新求解，或再点一次看参考摆法。"
            )
        left = Counter(selected or map(tuple, TASKS[self.key]["plan"])) - Counter(
            self.plan
        )
        if not left:
            return self.trialinfo.setText("方案已放完。")
        m = next(iter(left))
        self.choose(m[0])
        self.board.hint = m
        self.board.update()
        source = "求解方案" if selected else "参考方案"
        self.trialinfo.setText(
            f"{source}    {NAMES[m[0][0]]} {m[0][1:]} 号   ·   把中心对准白点"
        )

    def answer(self):
        self.solve_hints.pop(self.key, None)
        self.change(TASKS[self.key]["plan"])

    def bookmark(self):
        self.bookmarks[self.key] = self.plan.copy()
        self.render()

    def swap(self):
        if self.key not in self.bookmarks:
            return self.log("先记住一个摆法。")
        other = self.bookmarks[self.key]
        self.bookmarks[self.key] = self.plan.copy()
        self.change(other)

    def save(self):
        if self.stack.currentIndex() != 1:
            return
        path = QFileDialog.getSaveFileName(
            self, "保存方案", title(self.key) + ".json", "方案 (*.json)"
        )[0]
        if path:
            try:
                Path(path).write_text(
                    share(self.i, self.plan, task=self.key), encoding="utf8"
                )
            except OSError as ex:
                self.log(str(ex))

    def load(self):
        path = QFileDialog.getOpenFileName(self, "打开方案", "", "方案 (*.json)")[0]
        if path:
            try:
                with open(path, encoding="utf-8-sig") as f:
                    self.import_draft(*load_draft(f.read(16001)))
            except (OSError, ValueError) as ex:
                QMessageBox.warning(self, "无法打开方案", str(ex))

    def import_draft(self, key, plan):
        self.select(key)
        self.solve_hints.pop(key, None)
        self.change(plan)

    def share_draft(self):
        self.board.cancel_drag()
        dialog = ShareDialog(self)
        dialog.setStyleSheet(style(self.room_dark, min(self.scale, 16)))
        if dialog.exec() and dialog.selected:
            self.import_draft(*dialog.selected)
        dialog.deleteLater()

    def trial(self, m):
        text = "拖入豆子或拖动换位   ·   右键移除   ·   中键平移   ·   滚轮缩放"
        if m:
            j = self.board.moving_index
            kept = [move for n, move in enumerate(self.plan) if n != j]
            proposed = [*kept, m]
            stats, need, _ = evaluate(self.i, proposed)
            bad = shortage(need, self.cap)
            total = sum(bad)
            errors = []
            pts = cells(m)
            occupied = {p for move in kept for p in cells(move)}
            outside = pts - {(x, y) for x, y, _ in BOARDS[self.i]["map"]}
            if pts & self.board.hidden_tiles:
                errors.append("未探索格")
            if outside:
                errors.append(f"超界 {len(outside)} 格")
            if pts & occupied:
                errors.append(f"重叠 {len(pts & occupied)} 格")
            if orphan_count(self.i, proposed, self.board.hidden_tiles):
                errors.append("虚伪错误")
                total = "∞"
            if bad[0]:
                errors.append(f"过载 {bad[0]}")
            if bad[3]:
                errors.append(f"乖离 {bad[3]}")
            name = NAMES[m[0][0]] + m[0][1:]
            text = ("移动" if j is not None else "试放") + f" {name}    "
            text += "   ".join(
                f"{t} {stats[k] - self.current[k]:+}"
                for k, t in [("atk", "攻"), ("def", "防"), ("slots", "槽")]
            )
            text += f"    总惩罚 {total}"
            if errors:
                text += "    " + "   ".join(errors)
            else:
                for coords, bonus in BOARDS[self.i]["zones"]:
                    if list(m[1:]) in coords:
                        names = {
                            "atk": "攻",
                            "def": "防",
                            "slots": "槽",
                            "left": "左",
                            "right": "右",
                            "forgive_discomfort": "乖离抵消",
                            "type_change": "变色",
                            "COST_reduce_iota_limit": "减少上限",
                        }
                        text += "     区域   " + "  ".join(
                            f"{names.get(k, k)} +{v}" for k, v in bonus.items() if v
                        )
                        break
        elif self.board.hover_index is not None:
            text = "按住拖动换位   ·   单击叠放   ·   右键移除最上层"
        elif self.plan:
            text += "    |    橙纹 超界   ·   粉叉 重叠"
        self.trialinfo.setText(text)
        self.trialinfo.setToolTip(text)

    def render(self, *args):
        if not hasattr(self, "count"):
            return
        t = TASKS[self.key]
        self.preview.load(self.i, t["plan"])
        self.name.setText(title(self.key))
        self.goal.setText("精通条件　总惩罚为 0，" + describe(self.key))
        self.reward.setText(
            "奖励    " + "、".join(f"{k} +{v}" for k, v in t["reward"].items())
        )
        n = needs(self.key)
        gaps = shortage(n, levels(self.i, self.done))
        missing = "、".join(
            f"{name}差 {diff} 级" for name, diff in zip(TAGS, gaps) if diff > 0
        )
        if needs_infusion(self.key, self.done):
            missing = (
                "先完成「英雄」第 3 项，解锁其他颜色的 7、8 号豆子"
                if self.key == "41.1"
                else "先完成灌输解锁颜色"
            )
        self.need.setText(
            f"参考摆法用 {n[0]} 颗豆子。"
            + (
                f"还需提升角色技能，{missing}。"
                if missing
                else "当前角色技能满足要求。"
            )
        )
        self.verified.setText(
            (
                "已在游戏里验证"
                if self.key in VERIFIED
                else "旧版曾通过"
                if t["recorded"]
                else "仅离线验证"
            )
            + "   ·   "
            + (
                "已完成"
                if self.key in self.done
                else "前置技能不足"
                if not skills_ready(self.key, self.done)
                else exploration_issue(self.key, self.fog) or "预计可挑战"
            )
        )
        self.update_suggestion()
        self.counts()
        self.board.hidden_tiles = (
            frozenset((self.fog or {}).get(self.i, ()))
            if not self.full.isChecked()
            else frozenset()
        )
        self.board.load(self.i, self.plan)
        self.hudboard.load(self.i, self.active_plan())
        self.extra.setVisible(str(self.i) in DATA["extras"])
        stats, req, active = evaluate(self.i, self.plan)
        self.current = stats
        self.cap = levels(self.i, TASKS if self.full.isChecked() else self.done)
        bad = shortage(req, self.cap)
        role = BOARDS[self.i]["role"]
        locked = required_infusion(role, self.plan) > infusion_level(
            role, TASKS if self.full.isChecked() else self.done
        )
        fogged = (
            not self.full.isChecked()
            and self.fog is not None
            and (
                self.i not in self.fog
                or any(cells(m) & self.fog[self.i] for m in self.plan)
            )
        )
        orphan = orphan_count(self.i, self.plan, self.board.hidden_tiles)
        ok = (
            bool(active)
            and not (any(bad) or orphan or locked or fogged)
            and passes(self.key, stats)
        )
        avg = efficiency(self.guide.panel.stock, self.plan, self.quality.isChecked())
        self.metrics.detail = (
            req,
            orphan,
            avg,
            ("灌输技能不足" if locked else "配方或格子未解锁" if fogged else ""),
        )
        self.portrait.estimate = estimated_values(stats, avg, 3 if orphan else sum(bad))
        self.metrics.stats = stats, self.cap, bad, self.key, self.done, ok
        self.metrics.update()
        self.portrait.stats = self.key, stats, ok
        self.portrait.art = self.portraits.get(self.i)
        self.portrait.update()
        counts = Counter(m[0] for m in self.plan)
        resources = "   ".join(
            f"{NAMES[k[0]]}{k[1]} × {v}" for k, v in sorted(counts.items())
        )
        self.stockbtn.setToolTip(
            resources or "手动填写各形状库存，或点左侧「读取进度」自动导入"
        )
        self.quality.setToolTip(
            "按同形状库存逐颗分配，仅试算，不会更改单张制卡设置。"
            if avg is not None
            else "左侧读取进度后，库存足够时可按高低效能试算攻防。"
        )
        text = ""
        if self.key in self.bookmarks:
            old, oldneed, _ = evaluate(self.i, self.bookmarks[self.key])
            text = (
                "对比  "
                + "   ".join(
                    f"{t}{stats[k] - old[k]:+}"
                    for k, t in [
                        ("atk", "攻"),
                        ("def", "防"),
                        ("slots", "槽"),
                        ("count", "粒子"),
                    ]
                )
                + f"  惩罚{sum(bad) - sum(shortage(oldneed, self.cap)):+}"
            )
        self.diff.setText(text)
        self.palette()
        self.trial(None)

    def use_draft(self):
        if self.busy:
            return self.log("请先停止当前任务，再带入工坊草稿。")
        self.source.setCurrentIndex(1)
        self.tab(2)

    def active_plan(self):
        return self.plan if self.source.currentIndex() == 1 else TASKS[self.key]["plan"]

    def guide_page(self):
        l = self.page()
        guide = panel(l, 55)
        r = row(guide)
        label(r, "游戏助手", "title")
        r.addStretch()
        button(r, "读取进度", self.read)
        button(r, "推荐下一项", self.recommend)
        self.nextlabel = label(guide, "", "blue", True)
        r = row(guide)
        self.hudselect = self.selector(r)
        self.source = combo(r, ["精通参考摆法", "工坊当前草稿"])
        self.source.currentIndexChanged.connect(self.render)
        self.follow = widget(
            guide, QCheckBox("跟随游戏选卡，优先提示当前卡未完成的精通")
        )
        self.follow.setChecked(True)
        self.source.currentIndexChanged.connect(
            lambda n: self.follow.setEnabled(n == 0)
        )
        self.hudboard = widget(guide, Board(), 1)
        label(
            guide,
            "游戏在前台时显示小窗。拖标题栏移动，点 ± 调宽度。自动摆放从空棋盘开始，自动制成会消耗豆子。",
            "muted",
            True,
        )
        self.hudstate = label(
            guide,
            "游戏小窗已关闭。点下方按钮可恢复。",
            "tip",
            True,
        )
        self.high = widget(guide, QCheckBox("单张摆放或制成时优先使用最高效能"))
        r = row(guide)
        self.overlaybtn = button(r, "开启游戏小窗", self.toggle_hud, "start")
        button(r, "自动摆放此方案", lambda: self.run_one("摆放"))
        button(r, "自动制成", lambda: self.run_one("制成"))
        right = panel(l, 45)
        top = row(right)
        label(top, "战前判断", "title")
        top.addStretch()
        button(top, "读取配卡截图", self.open_shot)
        self.live_result = label(
            right,
            "在选曲页点「装备配置」，或导入完整配卡截图。这里会显示遭遇胜负、需要的基础分和 BREAK 上限。",
            "tip",
            True,
        )
        self.reading_help = label(
            right,
            "基础分决定伤害，BREAK 会额外扣血。两项同时满足时，预计能赢下这场遭遇。普通演奏的血条另算。",
            "muted",
            True,
        )
        self.advanced = QScrollArea()
        self.advanced.setWidgetResizable(True)
        self.advanced.setFrameShape(QScrollArea.Shape.NoFrame)
        self.advanced.setStyleSheet(
            "QScrollArea, QScrollArea > QWidget > QWidget {background:transparent;}"
        )
        content = QWidget()
        self.advanced.setWidget(content)
        self.detail_button = button(right, "查看详细计算", self.toggle_calculation)
        right.addWidget(self.advanced, 1)
        self.advanced.hide()
        details = layout(content, gap=7)
        self.baseline = label(details, "", "muted", True)
        label(
            details, "输入总音符数和预计判定数，查看计入共鸣后的结果。", "muted", True
        )
        grid = QGridLayout()
        grid.setSpacing(7)
        details.addLayout(grid)
        self.fields = []
        for i, t in enumerate(
            [
                "我方攻击",
                "我方防御",
                "对方攻击",
                "对方防御",
                "总音符数",
                "NEAR 个数",
                "BREAK 个数",
            ]
        ):
            a, b = divmod(i, 2)
            grid.addWidget(QLabel(t), a, b * 2)
            s = spin()
            self.fields.append(s)
            grid.addWidget(s, a, b * 2 + 1)
            s.valueChanged.connect(self.calculate)
        self.result = label(
            details, "输入双方攻防和总音符数，估算可承受的 BREAK 数。", "tip", True
        )
        label(
            details,
            "假设五段音符和失误均匀分布，每段有 80% 的音符打到 EXACT 时触发共鸣。未计技能和回复。",
            "muted",
            True,
        )
        details.addStretch()
        self.help_space = widget(right, QWidget(), 1)
        self.hud_help = widget(right, QWidget())
        help_layout = layout(self.hud_help)
        help_row = row(help_layout)
        label(help_row, "游戏小窗用法", "title")
        help_row.addStretch()
        button(help_row, "自动清理豆子", self.open_cleanup)
        label(
            help_layout,
            "跟随　切换游戏页面时，自动切换提示。\n拼豆　先看推荐和原因。进棋盘后点「提示一颗」看落点。\n库存　查缺料和掉落。到「粒子」页可自动清理。\n战前　选曲看回想掉落，配卡看胜负预测。",
            "muted",
            True,
        )

    def toggle_calculation(self):
        show = self.advanced.isHidden()
        self.advanced.setVisible(show)
        self.reading_help.setVisible(not show)
        self.hud_help.setVisible(not show)
        self.help_space.setVisible(not show)
        self.detail_button.setText("收起详细计算" if show else "查看详细计算")

    def open_shot(self):
        file = QFileDialog.getOpenFileName(
            self, "选择完整的卡牌配置截图", "", "截图 (*.png *.jpg *.jpeg *.bmp *.webp)"
        )[0]
        if file:
            self.import_shot(file)

    def import_shot(self, file):
        from PIL import Image

        try:
            with Image.open(file) as im:
                if im.width * im.height > 35_000_000:
                    raise ValueError
                if abs(im.width / im.height - 16 / 9) > 0.02:
                    im = im.crop(viewport(0, 0, *im.size))
                v = analyze(im.convert("RGB"))
            if v is None:
                raise ValueError
        except (OSError, ValueError, Image.DecompressionBombError):
            self.live_result.setText(
                "没有读全四项总攻防。请用能看清上下两排总数的完整配卡截图。"
            )
            self.last_reading = None
            self.baseline.clear()
            for field in self.fields:
                field.setValue(0)
            return False
        self.show_battle(v, "截图")
        return True

    def show_battle(self, v, origin):
        result, score, limit = battle_lines(v)
        self.live_result.setText(
            f"{origin}   {v.song or '当前配卡'}   ·   遭遇 · {result}\n{score}\n{limit}\n按 0% NEAR 估算，未计技能和共鸣。"
        )
        self.baseline.setText("配卡页下方是我方，上方是对手。识别有误时可在下方修改。")
        self.last_reading = v
        for w, x in zip(
            self.fields,
            [v.attack, v.defense, v.enemy_attack, v.enemy_defense, v.notes, 0, 0],
        ):
            w.blockSignals(True)
            w.setValue(x)
            w.blockSignals(False)
        if v.notes:
            self.calculate()
        else:
            self.result.setText(
                "当前谱面音符数未知，按占比判断。可填音符数估算具体个数。"
            )

    def calculate(self):
        try:
            z = battle(*(f.value() for f in self.fields))
        except ValueError:
            self.result.setText("请填入正数攻防及音符数，判定数合计不能超过总音符。")
            return
        miss = self.fields[6].value()
        if z["cap"] < 0:
            text = (
                "预计打不过。零 BREAK 仍会耗尽体力。"
                if z["limit"] < 0
                else "预计打不过。零 BREAK 时伤害仍不够。"
            )
        else:
            result = "预计能赢" if miss <= z["cap"] else "预计打不过"
            text = f"计入共鸣后{result}，最多可有 {z['cap']:,} 个 BREAK。"
        text += f"\n预计伤害 {z['estimate']:,.0f}　对方防御 {self.fields[3].value():,}"
        text += "\n" + (
            f"预计第 {z['phase']} 段体力耗尽"
            if z["phase"]
            else f"预计剩余体力 {z['left']:,.0f}"
        )
        self.result.setText(text)

    def preview_cleanup(self, dialog, need):
        tool = QDialog(dialog)
        tool.setWindowTitle("冗余粒子清理预览")
        tool.resize(620, 510)
        v = layout(tool, pad=18)
        label(
            v,
            "按效能从低到高，同效能先清理余量多的种类。保留所选需求，跳过 7、8 号和效能 ≥ 750 的粒子。仅预览，不在游戏里删除。",
            "muted",
            True,
        )
        r = row(v)
        label(r, "想清理")
        limit = widget(r, spin(50, 9999))
        label(r, "每种另留")
        keep = widget(r, spin(10, 9999))
        label(v, "输入已知的低效能库存，每行写种类、效能、颗数。")
        raw = widget(v, QPlainTextEdit(), 1)
        raw.setPlaceholderText("红1  120  35\n绿3  220  12")
        result = widget(v, QPlainTextEdit(), 1)
        result.setReadOnly(True)

        def plan():
            buckets = {}
            try:
                for line in raw.toPlainText().splitlines():
                    if not line.strip():
                        continue
                    k, a, b = line.split()
                    k = k.translate(str.maketrans("红黄绿蓝紫", COLORS))
                    a, b = int(a), int(b)
                    if (
                        k not in SHAPES
                        or not 0 < a < 1000
                        or not 0 < b <= 9999
                        or sum(map(len, buckets.values())) + b > 9999
                    ):
                        raise ValueError
                    buckets.setdefault(k, []).extend([a] * b)
                for k, values in buckets.items():
                    count = self.stock.get(k, len(values))
                    if len(values) > count:
                        raise ValueError
                    values.extend([999] * (count - len(values)))
                picks = cleanup(buckets, need, limit.value(), keep.value())
                result.setPlainText(
                    f"建议清理 {sum(picks.values())} 颗\n"
                    + "\n".join(
                        f"{NAMES[k[0]]}{k[1]}     效能 {a}     × {b}"
                        for (k, a), b in picks.items()
                    )
                )
            except ValueError:
                result.setPlainText("请核对格式、效能和数量，录入数不能超过库存。")

        button(v, "计算清理清单", plan)
        tool.exec()

    def inventory(self, queue):
        dialog = QDialog(self)
        dialog.setWindowTitle("粒子备料")
        dialog.resize(820, 660)
        v = layout(dialog, pad=18)
        mode = combo(
            v,
            ["勾选队列（排除已完成）", "全部剩余精通", "当前工坊草稿", "当前精通参考"],
        )
        mode.setCurrentIndex(0 if queue else 2)
        label(
            v,
            "双击库存栏录入数量，留空表示未知。按形状分别统计，未计入中途获得的粒子。",
            "muted",
            True,
        )
        summary = label(v, "", "blue", True)
        table = widget(v, QTableWidget(len(SHAPES), 5), 1)
        table.setHorizontalHeaderLabels(["粒子", "库存", "需要", "缺少", "剩余"])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.verticalHeader().hide()
        table.setIconSize(QSize(44, 36))
        table.verticalHeader().setDefaultSectionSize(43)
        keys = [c + str(j) for c in COLORS for j in range(1, 9)]
        for i, k in enumerate(keys):
            for j in range(5):
                it = QTableWidgetItem("")
                if j != 1:
                    it.setFlags(it.flags() & ~Qt.ItemFlag.ItemIsEditable)
                if j == 0:
                    it.setText(NAMES[k[0]] + k[1])
                    it.setIcon(tile_icon(k))
                if j == 1:
                    it.setText(str(self.stock.get(k, "")))
                table.setItem(i, j, it)

        def update(*args):
            table.blockSignals(True)
            selected = [
                self.chosen - self.done,
                TASKS.keys() - self.done,
                [],
                [self.key],
            ][mode.currentIndex()]
            demand = (
                Counter(m[0] for m in self.plan)
                if mode.currentIndex() == 2
                else materials(selected)
            )
            missing = unknown = 0
            for i, k in enumerate(keys):
                text = table.item(i, 1).text().strip()
                if text.isdecimal() and len(text) <= 4:
                    self.stock[k] = int(text)
                else:
                    self.stock.pop(k, None)
                    table.item(i, 1).setText("")
                need = demand[k]
                n = self.stock.get(k)
                gap = max(0, need - n) if n is not None else 0
                unknown += int(n is None and need > 0)
                missing += gap
                table.item(i, 2).setText(str(need))
                table.item(i, 3).setText(
                    str(gap) if n is not None or not need else "未知"
                )
                table.item(i, 3).setForeground(QColor("#ee526e" if gap else self.ink))
                table.item(i, 4).setText(
                    str(max(0, n - need)) if n is not None else "—"
                )
            summary.setText(
                f"需要 {sum(demand.values())} 颗    已知缺口 {missing} 颗    还有 {unknown} 种待核对"
            )
            table.blockSignals(False)

        table.cellChanged.connect(update)
        mode.currentIndexChanged.connect(update)
        update()
        r = row(v)
        search = widget(r, QLineEdit())
        search.setPlaceholderText("搜索粒子，如 红3")

        def narrow(text):
            for i, k in enumerate(keys):
                table.setRowHidden(i, text.strip() not in NAMES[k[0]] + k[1] + k)

        search.textChanged.connect(narrow)
        button(
            r,
            "手动估算",
            lambda: self.preview_cleanup(
                dialog, {k: int(table.item(i, 2).text()) for i, k in enumerate(keys)}
            ),
        )
        button(r, "自动清理豆子", lambda: (dialog.accept(), self.open_cleanup()))
        button(r, "完成", dialog.accept)
        dialog.exec()
        self.render()

    def log(self, text):
        self.logs.appendPlainText(time.strftime("%H:%M:%S   ") + text + "\n")
        self.status.setText(text[:52])
        self.status.setToolTip(text)

    def run_queue(self):
        if self.busy:
            return self.cancel()
        if self.runmode.currentIndex() in (1, 2):
            return self.run_one(
                "检查" if self.runmode.currentIndex() == 2 else "摆放", True
            )
        all_tasks = self.runmode.currentIndex() == 0
        if not all_tasks and not self.chosen:
            return self.log("请勾选需要运行的项目。")
        if not self.read():
            return
        mode = {0: "探索精通", 3: "队列", 4: "探索", 5: "探索精通"}[
            self.runmode.currentIndex()
        ]
        keys = [
            k
            for k in self.order
            if (all_tasks or k in self.chosen)
            and (mode == "探索" or k not in self.done)
        ]
        if self.fog is None:
            return self.log("未读到探索进度，请重新读取存档。")
        finish_map = all_tasks and self.fill_map.isChecked() and any(self.fog.values())
        if not keys and mode != "探索" and not finish_map:
            if (
                all_tasks
                and len(self.fog) == len(BOARDS)
                and not any(self.fog.values())
            ):
                return self.log("精通和探索已全部完成。")
            return self.log(
                "精通已全部完成。" if all_tasks else "勾选的精通已经全部完成。"
            )
        if mode == "探索":
            keys = [
                f"{i}.1"
                for i in dict.fromkeys(index(k) for k in keys)
                if self.fog.get(i)
            ]
            deferred = {}
            if not keys:
                return self.log("勾选的配方没有可探索区域。")
        elif mode == "探索精通":
            keys, deferred = schedule(keys, self.done, self.fog)
        else:
            keys, deferred = available_tasks(keys, self.done, self.fog)
        info = ""
        if deferred:
            first = next(iter(deferred))
            info = f"暂缓 {len(deferred)} 项。{title(first)}，{deferred[first]}。"
            if not keys:
                return self.log(info)
            self.log(info)
        cards = 0 if mode == "探索" else len(keys)
        if mode != "队列":
            count = (
                sum(bool(h) for h in self.fog.values())
                if finish_map
                else len({index(k) for k in keys if self.fog.get(index(k))})
            )
            info += (
                f"最多探索 {count} 张配方。探索另外消耗豆子，每轮先预留剩余精通用料。"
            )
        summary = (
            "只探索，不制卡。"
            if mode == "探索"
            else f"最多制作 {cards} 张卡，每张占一个卡位。"
        )
        if all_tasks:
            summary = "一条龙将处理所有未完成的精通。" + summary
            if finish_map and not cards:
                summary = "精通已全部完成，这次只补探索，不制卡。"
            elif finish_map:
                info += "全部精通完成后继续探索剩余格子。"
        answer = QMessageBox.question(
            self,
            "启动自动任务",
            f"{summary}{info}\n优先用效能最低的豆子。不会删卡或安装可选技能。\n\n请在 60 秒内切回游戏的「配方」列表，清除筛选，粒子按色彩升序排列。切出游戏或按 Esc 可停止。\n\n确定开始？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self.launch(mode, keys=keys, file=self.file, finish_map=finish_map)

    def run_one(self, mode, reference=False):
        if self.busy:
            return self.cancel()
        t = TASKS[self.key]
        plan = list(t["plan"] if reference else self.active_plan())
        try:
            if mode != "浮窗":
                targets(self.i, plan, t["center"])
        except ValueError as ex:
            return self.log(str(ex))
        if mode == "制成":
            _stats, need, active = evaluate(self.i, plan)
            if not _stats["atk"] or not _stats["def"]:
                return self.log("攻击力和防御力都要大于 0 才能制成。")
            if not active or any(shortage(need, levels(self.i, TASKS))):
                return self.log("方案没有激活区域或存在惩罚，请先调整。")
            quality = "最高" if self.high.isChecked() else "最低"
            if (
                QMessageBox.question(
                    self,
                    "自动制成一张卡",
                    f"将从配方列表查找「{BOARDS[self.i]['name']}」，使用 {len(plan)} 颗粒子，优先{quality}效能。将消耗材料和卡位，采用默认颜色并跳过可选技能。\n\n切回配方页后自动开始，最长等待 60 秒。确定制成？",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                != QMessageBox.StandardButton.Yes
            ):
                return
        self.launch(mode, plan=plan)

    def open_cleanup(self):
        if self.busy:
            return
        if not self.file and not self.read():
            return
        file = Path(self.file)
        try:
            stock = read_stock(file)
            done = frozenset(read_progress(file))
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "无法读取库存", str(exc))
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("自动清理豆子")
        dialog.resize(670, 610)
        v = layout(dialog, pad=20)
        label(
            v,
            "在游戏里打开「配方 → 粒子」，清除筛选，退出批量选择。确认后切回游戏，助手会备份存档，再按清单自动勾选并删除。",
            "tip",
            True,
        )
        r = row(v)
        label(r, "删除数量")
        quantity = widget(r, spin(50, 9999))
        quantity.setMinimum(1)
        quantity.setSuffix(" 颗")
        r.addStretch()
        summary = label(r, "", "blue")
        label(
            v,
            "优先删除效能低、余量多的普通豆。保留剩余精通用量，每种再留 10 颗。跳过特性豆、7/8 号和效能 ≥ 750 的豆子。",
            "muted",
            True,
        )
        table = widget(v, QTableWidget(0, 3), 1)
        table.setHorizontalHeaderLabels(["颜色和形状", "效能", "删除颗数"])
        table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        table.verticalHeader().hide()
        table.setIconSize(QSize(40, 32))
        table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        message = label(v, "", "muted", True)
        r = row(v)
        back = button(r, "取消", dialog.reject)
        back.setDefault(True)
        r.addStretch()
        adjust = button(r, "", lambda: quantity.setValue(sum(t[2] for t in picks)))
        confirm = button(r, "", dialog.accept, "start")
        for b in (adjust, confirm):
            b.setAutoDefault(False)
        picks = ()

        def refresh():
            nonlocal picks
            picks = pick_stacks(stock, set(TASKS) - done, quantity.value())
            n = sum(t[2] for t in picks)
            exact = n == quantity.value()
            total = sum(stock.counts.values())
            summary.setText(f"{len(picks)} 组　库存 {total:,} → {total - n:,}")
            table.setRowCount(len(picks))
            for i, (key, value, count, _) in enumerate(picks):
                table.setRowHeight(i, 39)
                table.setItem(
                    i,
                    0,
                    QTableWidgetItem(tile_icon(key), f"{NAMES[key[0]]}色 {key[1]} 号"),
                )
                table.setItem(i, 1, QTableWidgetItem(str(value)))
                table.setItem(i, 2, QTableWidgetItem(str(count)))
            message.setText(
                "每种颜色只检查效能升序的前 6 行。切回游戏后请勿移动鼠标，切出游戏可停止。"
                if exact
                else "游戏只能整组删除。当前可核对的豆子凑不齐所选数量，请调整。"
            )
            adjust.setText(f"改为 {n} 颗")
            adjust.setVisible(bool(n and not exact))
            confirm.setText(f"确认删除 {quantity.value()} 颗")
            confirm.setEnabled(exact)

        quantity.valueChanged.connect(refresh)
        refresh()
        if dialog.exec() and picks and sum(t[2] for t in picks) == quantity.value():
            self.tab(0)
            self.launch("自动清理", file=file, plan=(stock, done, picks))

    def clean_from_hud(self, frame, rows):
        panel = self.guide.panel
        if self.busy or self.closing or frame is not panel.frame:
            return
        if (
            not self.file
            or not panel.stock
            or frame.scene != "粒子"
            or not self.guide.foreground()
        ):
            panel.clean_result = "请打开游戏「配方 → 粒子」，再核对库存。"
            panel.render()
            return
        self.launch(
            "小窗清理",
            file=self.file,
            plan=(panel.stock, panel.done, rows),
            request=frame,
        )

    def mastery_from_hud(self, frame, choice):
        """只改变引导目标。摆放仍须在新方案下单独确认。"""
        if (
            self.busy
            or self.closing
            or frame is not self.guide.panel.frame
            or frame.scene != "拼豆"
            or not frame.pose
            or not self.guide.foreground()
        ):
            return
        key = choice or frame.auto_key
        if key not in TASKS or index(key) != frame.pose.board:
            return
        was_draft = self.source.currentIndex() == 1
        self.source.setCurrentIndex(0)
        self.select(key)
        following = self.follow.isChecked()
        self.hud_choice = choice if following else ""
        if was_draft or not following:
            # 锁定模式的监听器持有固定方案。更换后丢弃之前排队的画面。
            self.start_hud()
            return
        shown = reference_frame(
            frame,
            key,
            self.done,
            self.fog,
            auto_key=(frame.auto_key or frame.key) if choice else "",
        )
        self.hudstate.setText(shown.text)
        self.guide.present(shown)

    def place_from_hud(self, frame):
        panel = self.guide.panel
        if self.busy or self.closing or frame is not panel.frame:
            return
        try:
            if (
                not self.guide.foreground()
                or not frame.pose
                or frame.key != self.key
                or frame.pose.board != self.i
            ):
                raise ValueError("没看清当前卡，请重新打开制成页。")
            if abs(frame.pose.unit - 19.2) > 0.5:
                raise ValueError("先把棋盘缩到最小，再点自动拼完。")
            plan = list(map(tuple, frame.plan))
            if not plan or plan != list(map(tuple, self.active_plan())):
                raise ValueError("方案已经变化，请重新核对。")
            targets(self.i, plan, TASKS[frame.key]["center"])
        except ValueError as ex:
            panel.notice = str(ex)
            panel.render()
            return
        self.launch("小窗摆放", plan=plan, request=frame)

    def launch(
        self, mode, keys=None, file=None, plan=None, request=None, finish_map=False
    ):
        if self.busy:
            return
        if os.name != "nt":
            return self.log("需要在 Windows 运行游戏助手。")
        if mode == "浮窗":
            self.toggle_hud()
            return
        self.pause_hud()
        self.mode = mode
        self.busy = True
        self.stop.clear()
        self.overlaybtn.setEnabled(False)
        self.hudstate.setText(
            "正在清理库存，点「停止清理」可中止。"
            if mode == "小窗清理"
            else "正在按小窗里的方案摆放，点「停止摆放」可中止。"
            if request is not None
            else "自动任务期间暂停小窗，结束后自动恢复。"
        )
        self.runbutton.setText("停止任务")
        self.overlaybtn.setText("停止")
        self.list.setDragEnabled(False)
        self.list.setEnabled(False)
        self.runmode.setEnabled(False)
        self.fill_map.setEnabled(False)
        for w in (self.source, self.follow, self.hudselect):
            w.setEnabled(False)
        key, high = (
            self.key,
            self.high.isChecked() and self.stack.currentIndex() == 2,
        )

        fog = self.fog
        if request is not None:
            high = False
            self.guide.begin(self.stop)
            scene = "自动清理" if mode == "小窗清理" else "自动摆放"
            self.guide.present(Frame(scene, request.bounds, scene=scene))

        def work():
            result = None
            try:
                if mode == "小窗清理":
                    player = Cleaner(self.stop, self.message.emit)
                    result = player.execute(
                        file, self.workspace.parent / "backups", *plan, request.bounds
                    )
                    return
                if request is not None:
                    player = Explorer(self.stop, self.message.emit)
                    place_tracked(player, request, plan, fog)
                    result = "已摆完，核对好后再点「制成」。"
                    return
                self.message.emit(
                    "请在 60 秒内切回游戏「配方 → 粒子」页，切出游戏可中止。"
                    if mode == "自动清理"
                    else f"{mode}已就绪，等待切到游戏对应界面，Esc 取消"
                )
                end = time.monotonic() + 60
                last = None
                while True:
                    if (
                        self.stop.wait(0.18)
                        or ctypes.windll.user32.GetAsyncKeyState(27) & 32768
                    ):
                        raise InterruptedError("已停止")
                    if time.monotonic() > end:
                        raise InterruptedError(
                            "未等到粒子页，请打开「配方 → 粒子」。"
                            if mode == "自动清理"
                            else "未等到游戏目标界面，请检查配方页或制成面板"
                        )
                    try:
                        player = (
                            Cleaner
                            if mode == "自动清理"
                            else Explorer
                            if mode in ("探索", "探索精通")
                            else QueuePlayer
                        )(self.stop, self.message.emit)
                        im = player.capture()
                        from .reveal_ui import is_exploring, is_result

                        expected = (
                            ("配方", "大卡片", "棋盘")
                            if mode in ("探索", "探索精通")
                            else ("配方", "大卡片")
                            if mode in ("队列", "制成", "探索", "探索精通")
                            else ("棋盘",)
                        )
                        screen = (
                            ("粒子" if inventory_page(im) else None)
                            if mode == "自动清理"
                            else next((s for s in expected if matches(im, s)), None)
                        )
                        if mode in ("探索", "探索精通") and (
                            is_exploring(im) or is_result(im)
                        ):
                            screen = "探索模式"
                        state = (player.h, player.bounds, screen) if screen else None
                    except (OSError, ValueError):
                        state = None
                    if state is not None and state == last:
                        break
                    last = state
                if mode == "自动清理":
                    result = player.execute(
                        file, self.workspace.parent / "backups", *plan, player.bounds
                    )
                elif mode in ("探索", "探索精通"):
                    result = player.execute_with_exploration(
                        keys, file, mode == "探索", finish_map
                    )
                elif mode == "队列":
                    player.execute(keys, file)
                elif mode == "制成":
                    player.craft_one(key, plan, high)
                else:
                    frame = Frame(
                        "拼豆", bounds=player.bounds, key=key, plan=tuple(plan)
                    )
                    place_tracked(
                        player, frame, plan, fog, high=high, inspect=mode == "检查"
                    )
            except (OSError, ValueError, RuntimeError, ctypes.ArgumentError) as ex:
                if mode in ("小窗清理", "自动清理"):
                    result = str(ex)
                elif request is not None:
                    result = "已停止摆放。" if self.stop.is_set() else str(ex)
                else:
                    self.message.emit("中止   " + str(ex))
            finally:
                self.finished.emit(result)

        threading.Thread(target=work, daemon=True).start()

    def pause_hud(self):
        if self.hud_stop is not None:
            self.hud_stop.set()
        self.guide.finish()
        self.hud_stop = None
        self.hud_config = None

    def toggle_hud(self):
        if self.busy:
            return
        self.hud_enabled = self.hud_stop is None
        if self.hud_enabled:
            self.start_hud()
        else:
            self.hud_choice = ""
            self.pause_hud()
            self.overlaybtn.setText("开启游戏小窗")
            self.hudstate.setText("小窗已关闭。点下方按钮可恢复。")

    def start_hud(self):
        if self.busy or self.closing or os.name != "nt":
            return
        if not self.file:
            saves = list(
                (Path.home() / "AppData/LocalLow/lowiro/infalsus").glob(
                    "*/release/savestate_V6.sav"
                )
            )
            if len(saves) == 1:
                self.file = saves[0]
        follow = self.follow.isChecked() and self.source.currentIndex() == 0
        if not follow:
            self.hud_choice = ""
        plan = tuple(map(tuple, self.active_plan()))
        config = (self.file, follow, None if follow else (self.key, plan))
        if self.hud_config == config and self.hud_stop and not self.hud_stop.is_set():
            return
        self.pause_hud()
        self.hud_config = config
        self.guide.panel.sync(self.guide.panel.stock, self.done, self.fog)
        self.hud_stop = stop = threading.Event()
        tracker = Tracker(self.key, plan, follow, self.done, self.file)
        self.guide.begin(stop)
        self.hudstate.setText("等待游戏进入前台。可在任何页面打开库存。")
        self.overlaybtn.setText("关闭游戏小窗")

        def monitor():
            try:
                watch(stop, tracker, lambda f: self.observed.emit((stop, f)))
            except (RuntimeError, OSError, ValueError) as ex:
                if not stop.is_set():
                    self.message.emit("小窗等待重连   " + str(ex))
            finally:
                stop.set()

        threading.Thread(target=monitor, daemon=True).start()

    def sync_stock(self, force=False):
        stock = self.guide.panel.stock
        if self.file:
            try:
                stamp = (str(self.file), Path(self.file).stat().st_mtime_ns)
                if stamp != self.stock_stamp or force:
                    current_fog = read_fog(self.file)
                    if self.fog != current_fog:
                        self.fog = current_fog
                        self.rebuild()
                        self.render()
                    stock = read_stock(self.file)
                    self.stock_stamp = stamp
                    self.stock = dict(stock.counts)
                    self.palette()
            except (OSError, ValueError):
                self.stock_stamp = None
                stock = None
        if (
            force
            or stock is not self.guide.panel.stock
            or self.guide.panel.done != self.done
        ):
            self.guide.panel.sync(stock, self.done, self.fog)
            if self.stack.currentIndex() == 1:
                self.render()
            self.update_suggestion()

    def on_frame(self, item):
        stop, frame = item
        if self.hud_stop is not stop or stop.is_set() or self.busy or self.closing:
            return
        if frame.progress is not None and self.file:
            self.done = set(frame.progress)
            self.full.setChecked(False)
            if self.runmode.currentIndex() == 4:
                self.chosen = {k for k in self.chosen if (self.fog or {}).get(index(k))}
            else:
                self.chosen -= self.done
            self.rebuild()
            self.render()
        self.sync_stock()
        if frame.loadout is not None and frame.loadout != self.last_reading:
            self.show_battle(frame.loadout, "游戏")
        if (
            frame.scene == "配卡"
            and not frame.loadout
            and frame.bounds
            and self.last_reading is not None
        ):
            self.last_reading = None
            self.live_result.setText("正在读取配卡页，请保持双方总攻防可见。")
            self.baseline.clear()
            for field in self.fields:
                field.setValue(0)
        if frame.card is not None:
            from PySide6.QtGui import QImage, QPixmap

            im = frame.card
            pix = QPixmap.fromImage(
                QImage(
                    im.tobytes(),
                    im.width,
                    im.height,
                    im.width * 3,
                    QImage.Format.Format_RGB888,
                ).copy()
            )
            self.portraits[frame.pose.board] = pix
            if hasattr(self, "portrait") and self.i == frame.pose.board:
                self.portrait.art = pix
                self.portrait.update()
        if frame.scene == "拼豆" and frame.pose:
            # 在主线程应用手选项，防止识别线程发回的推荐项顶掉玩家的选择。
            if self.hud_choice and index(self.hud_choice) != frame.pose.board:
                self.hud_choice = ""
            if self.source.currentIndex() == 1:
                frame = replace(frame, draft=True)
            elif self.hud_choice and self.follow.isChecked() and frame.key:
                frame = reference_frame(
                    frame, self.hud_choice, self.done, self.fog, auto_key=frame.key
                )
        if (
            frame.key
            and frame.key != self.key
            and self.follow.isChecked()
            and self.source.currentIndex() == 0
        ):
            self.select(frame.key)
        self.hudstate.setText(frame.text)
        self.guide.present(frame)

    def end(self, result):
        from_panel = self.mode in ("小窗摆放", "小窗清理")
        if self.mode == "自动清理":
            self.sync_stock(True)
            self.guide.panel.clean_result = result or "清理中断，请核对游戏库存。"
        if from_panel:
            self.guide.finish()
            if self.mode == "小窗清理":
                self.sync_stock(True)
                self.guide.panel.clean_result = result or "清理中断，请核对游戏库存。"
                self.guide.panel.select("库存")
            else:
                self.guide.panel.notice = result or "已停止，请核对棋盘。"
        self.mode = ""
        self.hudselect.setEnabled(True)
        self.source.setEnabled(True)
        self.follow.setEnabled(self.source.currentIndex() == 0)
        if isinstance(result, str):
            self.log(result)
        self.busy = False
        self.overlaybtn.setEnabled(True)
        self.runbutton.setText("开始任务")
        self.overlaybtn.setText("开启游戏小窗")
        self.list.setEnabled(True)
        self.list.setDragEnabled(True)
        self.runmode.setEnabled(True)
        self.fill_map.setEnabled(True)
        if self.file:
            try:
                self.done = read_progress(self.file)
                self.fog = read_fog(self.file)
                self.sync_stock(True)
            except (ValueError, OSError) as ex:
                self.log(str(ex))
            if self.runmode.currentIndex() == 4:
                self.chosen = {k for k in self.chosen if (self.fog or {}).get(index(k))}
            else:
                self.chosen -= self.done
            self.rebuild()
            self.render()

        if not self.closing and self.hud_enabled:
            self.start_hud()

    def cancel(self):
        if self.board.cancel_drag() and not self.busy:
            return
        if self.focused:
            self.focus()
        if self.busy:
            self.stop.set()

    def closeEvent(self, e):
        self.closing = True
        self.timer.stop()
        self.pause_hud()
        self.focused = False
        self.cancel()
        if self.busy:
            e.ignore()
            QTimer.singleShot(150, self.close)
            return
        try:
            self.persist()
        except OSError as ex:
            if (
                QMessageBox.question(self, "草稿未保存", str(ex) + "\n仍然退出？")
                != QMessageBox.StandardButton.Yes
            ):
                self.closing = False
                self.timer.start()
                e.ignore()
                return
        self.guide.panel.close()
        self.guide.close()
        e.accept()
