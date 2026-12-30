"""拼豆工坊的方案预览。计算在后台运行，用户应用前不改草稿。"""

from collections import Counter
from threading import Event

from PySide6.QtCore import QSize, Qt, QThread
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .board import Board, tile_icon
from .model import (
    COLORS,
    NAMES,
    SHAPES,
    TASKS,
    describe,
    evaluate,
    index,
    levels,
    passes,
    title,
)
from .solver import GOALS, Request, Result, efficiency, estimated_values, solve


class SearchJob(QThread):
    def __init__(self, parent, request):
        super().__init__(parent)
        self.request = request
        self.stop = Event()
        self.result = None

    def run(self):
        try:
            self.result = solve(self.request, self.stop)
        except ImportError:
            self.result = Result(
                (), "未能加载求解组件。请完整解压程序或按说明安装 highspy。"
            )
        except Exception as exc:  # noqa: BLE001 -- 后台线程必须将失败原因带回界面
            self.result = Result((), f"求解中断，草稿已保留。{exc}")


class SolveDialog(QDialog):
    def __init__(self, studio):
        super().__init__(studio)
        self.studio = studio
        self.key = studio.key
        self.i = index(self.key)
        self.original = tuple(map(tuple, studio.plan))
        self.job = None
        self.plans = ()
        self.selected = None
        self.hint_only = False
        self.closing = False
        self.setWindowTitle("拼豆工坊  ·  智能求解")
        self.resize(946, 584)
        dark = studio.room_dark
        bg, panel, line, ink, muted, accent, btn, action = (
            (
                "#07131e",
                "#0d202e",
                "#294658",
                "#e2f3fa",
                "#9ab5c5",
                "#69ecdc",
                "#132f40",
                "#09232e",
            )
            if dark
            else (
                "#ecf3f7",
                "#ffffff",
                "#bcd1dc",
                "#163345",
                "#526d7e",
                "#006f78",
                "#f4fafc",
                "#ffffff",
            )
        )
        self.setStyleSheet(f"""
            QDialog {{background:{bg};}}
            QWidget {{color:{ink};font-size:15px;}}
            QWidget#pane {{background:{panel};border:1px solid {line};border-radius:5px;}}
            QLabel#title {{font-weight:600;font-size:19px;}}
            QLabel#note {{color:{muted};font-size:14px;}}
            QLabel#stats {{font-weight:600;color:{accent};font-size:16px;}}
            QPushButton,QComboBox {{border:1px solid {line};border-radius:3px;background:{btn};padding:6px 11px;min-height:22px;}}
            QPushButton:enabled:hover,QComboBox:hover {{border-color:{accent};}}
            QPushButton#primary:enabled {{background:{accent};color:{action};font-weight:600;}}
            QPushButton:disabled,QCheckBox:disabled {{background:{panel};color:{muted};}}
            QComboBox QAbstractItemView {{background:{panel};color:{ink};selection-background-color:{accent};selection-color:{action};}}
            QCheckBox {{spacing:9px;}}
            QCheckBox::indicator {{width:11px;height:11px;border:2px solid {muted};background:{btn};border-radius:3px;}}
            QCheckBox::indicator:checked {{border:3px double {panel};background:{accent};}}
        """)

        def box(layout, obj, stretch=0):
            layout.addWidget(obj, stretch)
            return obj

        def label(layout, text, kind="note"):
            obj = box(layout, QLabel(text))
            obj.setWordWrap(kind == "note" and layout is not top)
            obj.setObjectName(kind)
            return obj

        def button(layout, text, fn, primary=False):
            b = box(layout, QPushButton(text))
            if primary:
                b.setObjectName("primary")
            b.setAutoDefault(False)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(fn)
            return b

        def pane(layout, stretch=0):
            w = box(layout, QWidget(), stretch)
            w.setObjectName("pane")
            l = QVBoxLayout(w)
            l.setContentsMargins(16, 16, 16, 16)
            l.setSpacing(10)
            return l

        col = QVBoxLayout(self)
        col.setContentsMargins(18, 16, 18, 16)
        col.setSpacing(12)
        top = QHBoxLayout()
        col.addLayout(top)
        label(top, title(self.key), "title")
        top.setStretch(0, 1)
        label(top, "精通要求    总惩罚为 0   ·   " + describe(self.key))
        area = QHBoxLayout()
        area.setSpacing(12)
        col.addLayout(area, 1)
        left = pane(area)
        left.parentWidget().setFixedWidth(266)
        label(left, "求解目标", "title")
        self.goal = box(left, type(studio.edselect)())
        self.goal.addItems(GOALS.values())
        self.explain = label(left, "")
        self.explain.setMinimumHeight(44)
        self.keep = box(left, QCheckBox(f"保留已放豆子（{len(self.original)} 颗）"))
        self.keep.setChecked(bool(self.original))
        self.keep.setEnabled(bool(self.original))
        self.limited = box(left, QCheckBox("只用库存里的豆子"))
        self.limited.setEnabled(bool(studio.stock))
        self.limited.setChecked(bool(studio.stock))
        self.rare = box(left, QCheckBox("允许使用 7、8 号豆子"))
        self.rare.setChecked(True)
        self.filter_button = button(left, "选择可用形状", self.choose_shapes)
        self.limits = label(left, "")
        self.materials = label(left, "")
        left.addStretch()
        self.run_button = button(left, "开始求解", self.start_or_stop, True)
        right = pane(area, 1)
        head = QHBoxLayout()
        right.addLayout(head)
        self.preview_title = label(head, "当前摆法", "title")
        head.setStretch(0, 1)
        self.prev = button(head, "上一组", lambda: self.show_plan(self.page - 1))
        self.next = button(head, "下一组", lambda: self.show_plan(self.page + 1))
        self.preview = box(right, Board(True), 1)
        self.preview.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.preview.dark = dark
        self.preview.fit_plan = True
        self.stats = label(right, "", "stats")
        self.delta = label(right, "")
        actions = QHBoxLayout()
        col.addLayout(actions)
        self.status = label(actions, "")
        actions.setStretch(0, 1)
        button(actions, "关闭", self.reject)
        self.tip = button(actions, "只提示一颗", lambda: self.apply_plan(True))
        self.apply = button(actions, "应用到工坊", lambda: self.apply_plan(False), True)
        self.goal.currentIndexChanged.connect(self.reset)
        for cb in (self.limited, self.keep, self.rare):
            cb.toggled.connect(self.reset)
        self.reset()

    def request(self):
        s = self.studio
        done = frozenset(TASKS if s.full.isChecked() else s.done)
        counts = dict(s.stock) if self.limited.isChecked() else None
        hidden = (
            frozenset((s.fog or {}).get(self.i, ()))
            if not s.full.isChecked()
            else frozenset()
        )
        return Request(
            self.key,
            list(GOALS)[self.goal.currentIndex()],
            done,
            self.original if self.keep.isChecked() else (),
            counts,
            hidden,
            self.rare.isChecked(),
            frozenset(s.excluded_shapes),
        )

    def choose_shapes(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("选择可用形状")
        dialog.setStyleSheet("""
            QToolButton { background:transparent; border:1px dashed #688192; border-radius:4px; padding:1px; font-size:13px; }
            QToolButton:checked {background:#1b4359;color:#ecfcff;border:1px solid #53c8d3;}
            QToolButton:hover {border:2px solid #13c69c;}
        """)
        col = QVBoxLayout(dialog)
        col.setContentsMargins(18, 18, 18, 18)
        col.setSpacing(14)
        col.addWidget(QLabel("点一下排除，再点恢复。这里只限制求解器，不会删除库存。"))
        grid = QGridLayout()
        col.addLayout(grid)
        tiles = {}
        for row, c in enumerate(COLORS):
            grid.addWidget(QLabel(NAMES[c] + "色"), row, 0)
            for n in range(1, 9):
                k = c + str(n)
                t = QToolButton()
                tiles[k] = t
                t.setFixedSize(79, 66)
                t.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
                t.setIcon(tile_icon(k))
                t.setIconSize(QSize(55, 37))
                t.setCheckable(True)
                t.setAccessibleName(f"{NAMES[c]} {n} 号")
                values = [
                    v
                    for shape, v, num, _ in getattr(
                        self.studio.guide.panel.stock, "rows", ()
                    )
                    if shape == k and num
                ]
                if values:
                    t.setToolTip(f"最低效能 {min(values)}    最高效能 {max(values)}")
                name = (
                    f"{n}  ×{self.studio.stock[k]}"
                    if k in self.studio.stock
                    else f"{n} 号"
                )
                t.toggled.connect(
                    lambda on, t=t, name=name: t.setText(name if on else "已排除")
                )
                t.setText("已排除")
                t.setChecked(k not in self.studio.excluded_shapes)
                grid.addWidget(t, row, n)
        foot = QHBoxLayout()
        col.addLayout(foot)
        for label, checked in [("全选", True), ("全不选", False)]:
            b = QPushButton(label)
            b.clicked.connect(
                lambda _, checked=checked: [
                    t.setChecked(checked) for t in tiles.values()
                ]
            )
            foot.addWidget(b)
        foot.addStretch()
        cancel = QPushButton("取消")
        cancel.clicked.connect(dialog.reject)
        foot.addWidget(cancel)
        ok = QPushButton("确定")
        ok.setObjectName("primary")
        ok.clicked.connect(dialog.accept)
        foot.addWidget(ok)
        if dialog.exec():
            self.studio.excluded_shapes = {
                k for k, t in tiles.items() if not t.isChecked()
            }
            self.reset()
        dialog.deleteLater()

    def reset(self, *args):
        req = self.request()
        self.filter_button.setText(
            f"选择形状   ·   已排除 {len(req.excluded)} 种"
            if req.excluded
            else "选择可用形状"
        )
        self.plans = ()
        self.explain.setText(
            {
                "mastery": "满足这项精通，优先省下稀有豆，再减少用量。",
                "attack": "优先提高基础攻击，可跳过精通条件。",
                "defense": "优先提高基础防御，可跳过精通条件。",
                "balance": "优先提高攻防中较低的一项，不要求完成精通。",
            }[req.goal]
        )
        source = "模拟满技能" if self.studio.full.isChecked() else "当前技能"
        self.limits.setText(
            f"{source}   ·   上限 {levels(self.i, req.done)[0]} 颗\n"
            + (f"避开 {len(req.hidden)} 个未探索格" if req.hidden else "按完整棋盘计算")
        )
        self.status.setText("只找零惩罚摆法。应用前不会修改草稿或消耗豆子。")
        self.show_plan(0)

    def show_plan(self, page):
        self.page = page
        plan = self.plans[page] if self.plans else self.original
        self.prev.setEnabled(page > 0)
        self.next.setEnabled(page + 1 < len(self.plans))
        self.apply.setEnabled(bool(self.plans))
        self.tip.setEnabled(
            bool(self.plans)
            and not Counter(self.original) - Counter(plan)
            and len(plan) > len(self.original)
        )
        self.tip.setToolTip("只提示一颗还没放的豆子。请先保留已放豆子，再求解。")
        stats = evaluate(self.i, plan)[0]
        eligible = passes(self.key, stats)
        self.preview_title.setText(
            f"{'精通达标' if eligible else '仅制卡'}  ·  零惩罚    {page + 1} / {len(self.plans)}"
            if self.plans
            else "当前摆法"
        )
        self.preview.hidden_tiles = self.request().hidden
        self.preview.load(self.i, list(plan))
        base = evaluate(self.i, self.original)[0]
        self.stats.setText(
            f"基础攻击  {stats['atk']:,}      基础防御  {stats['def']:,}      特性槽  {stats['slots']}      用豆  {len(plan)}"
        )
        self.delta.setText(
            f"比当前摆法    攻击 {stats['atk'] - base['atk']:+,}     防御 {stats['def'] - base['def']:+,}     豆子 {len(plan) - len(self.original):+} 颗"
        )
        s = self.studio
        counts = Counter(m[0] for m in plan)
        missing = counts - Counter(s.stock)
        if not s.stock:
            text = "未读取库存。可在工坊「核对库存」里录入数量。"
        elif missing:
            text = "库存缺口    " + "、".join(
                f"{NAMES[k[0]]}{k[1:]} ×{n}" for k, n in list(missing.items())[:3]
            )
            if len(missing) > 3:
                text += f" 等 {len(missing)} 种"
        elif not self.plans:
            text = (
                "按库存数量求解，未录入的形状按 0 颗处理。"
                if self.limited.isChecked()
                else "不限库存，求解后核对缺口。"
            )
        else:
            avg = efficiency(s.guide.panel.stock, plan, s.quality.isChecked())
            text = "库存足够" if len(s.stock) == len(SHAPES) else "已录入的库存足够"
            if avg is not None:
                a, d = estimated_values(stats, avg, 0)
                text += f"   ·   取{'最高' if s.quality.isChecked() else '最低'}效能\n预计攻防   {a:,} / {d:,}"
        self.materials.setText(text)
        self.materials.setToolTip(
            "  ".join(f"{NAMES[k[0]]}{k[1:]} ×{n}" for k, n in counts.items())
        )

    def start_or_stop(self):
        if self.job is not None:
            self.job.stop.set()
            self.status.setText("正在停止…")
            return
        self.reset()
        if (
            not self.studio.full.isChecked()
            and self.studio.fog is not None
            and self.i not in self.studio.fog
        ):
            self.status.setText(
                "当前配方尚未解锁或无法读取。可勾选「模拟满技能」离线试拼。"
            )
            return
        for w in (self.goal, self.keep, self.limited, self.rare, self.filter_button):
            w.setDisabled(True)
        self.job = SearchJob(self, self.request())
        self.job.finished.connect(self.complete)
        self.status.setText("正在按占格、颜色和技能搜索，通常需要几秒。")
        self.run_button.setText("停止求解")
        self.job.start()

    def complete(self):
        job = self.job
        self.job = None
        job.deleteLater()
        if self.closing:
            super().reject()
            return
        self.goal.setEnabled(True)
        self.keep.setEnabled(bool(self.original))
        self.limited.setEnabled(bool(self.studio.stock))
        self.rare.setEnabled(True)
        self.filter_button.setEnabled(True)
        self.run_button.setText("重新求解")
        self.snapshot = job.request
        if job.stop.is_set():
            self.status.setText("已停止。原来的摆法还在。")
            return
        self.plans = job.result.plans
        self.show_plan(0)
        self.status.setText(
            job.result.note or "按基础属性搜索，不保证最优。应用后可以撤销。"
        )

    def apply_plan(self, hint=False):
        if not self.plans:
            return
        if (
            self.studio.key != self.key
            or self.request() != self.snapshot
            or tuple(map(tuple, self.studio.plan)) != self.original
        ):
            self.reset()
            self.status.setText("进度、库存或草稿有变化，请重新求解。")
            return
        self.selected = self.plans[self.page]
        self.hint_only = hint
        self.accept()

    def reject(self):
        if self.job:
            self.closing = True
            self.start_or_stop()
            return
        super().reject()
