"""拼豆工坊桌面界面。"""

import ctypes as ct
import json
import os
import queue
import threading
import time
import tkinter as tk
from collections import Counter
from math import cos, pi, sin, sqrt
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from .desktop import Player, targets
from .model import (
    BOARDS,
    COLORS,
    DATA,
    NAMES,
    SHAPES,
    TASKS,
    cells,
    describe,
    evaluate,
    index,
    levels,
    load_plan,
    passes,
    project,
    read_progress,
    route,
    share,
    shortage,
    title,
    validate,
)

BG = "#10151e"
PANEL = "#19212e"
CARD = "#212c3d"
MUTE = "#9aaec5"
TEXT = "#e9f0f6"
ACC = "#65e0cc"
TINT = dict(zip(COLORS, ["#fa687e", "#f8c65d", "#47d9ab", "#61bdfa", "#bc97fc"]))
DARK = dict(zip(COLORS, ["#612e42", "#59472a", "#174f46", "#214764", "#473660"]))
FONT = "Microsoft YaHei UI"


def box(parent, bg=PANEL, **kw):
    return tk.Frame(parent, bg=bg, **kw)


def label(parent, text, size=10, fg=TEXT, bold=False, **kw):
    return tk.Label(
        parent,
        text=text,
        font=(FONT, size, "bold" if bold else "normal"),
        bg=parent["bg"],
        fg=fg,
        anchor="w",
        **kw,
    )


def btn(parent, text, action, primary=False):
    return tk.Button(
        parent,
        text=text,
        command=action,
        relief="flat",
        bd=0,
        padx=10,
        pady=6,
        cursor="hand2",
        fg=BG if primary else TEXT,
        bg=ACC if primary else CARD,
        activebackground="#87eed9",
        activeforeground=BG,
        font=(FONT, 10, "bold" if primary else "normal"),
    )


def hexagon(canvas, x, y, r, fill, stroke, width=1, tag=""):
    a = [
        p for j in range(6) for p in (x + r * cos(j * pi / 3), y + r * sin(j * pi / 3))
    ]
    return canvas.create_polygon(*a, fill=fill, outline=stroke, width=width, tags=tag)


class Studio:
    def __init__(self, root, workspace=None):
        self.root = root
        root.title("拼豆工坊   /   In Falsus AutoCraft")
        root.configure(bg=BG)
        w, h = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f"{min(1340, w - 24)}x{min(830, h - 70)}")
        root.minsize(1050, 625)
        self.done = set()
        self.chosen = set()
        self.order = list(route())
        self.keys = self.order[:]
        self.key = self.keys[0]
        self.piece = "r1"
        self.plan = []
        self.undo = []
        self.redo = []
        self.drafts = {}
        self.workspace = (
            workspace
            or Path(os.getenv("LOCALAPPDATA", Path.home()))
            / "InFalsus-AutoCraft"
            / "drafts.json"
        )
        self.bookmarks = {}
        self.focused = False
        self.hint = None
        self.zoom = 1
        self.pan = (0, 0)
        self.start = None
        self.events = queue.Queue()
        self.stop = threading.Event()
        self.busy = False
        self.mode = tk.StringVar(value="自由拼豆")
        self.query = tk.StringVar()
        self.full = tk.BooleanVar(value=True)
        self.high = tk.BooleanVar()
        self.filter = tk.StringVar(value="全部任务")
        self.header()
        bottom = box(root, "#121c28")
        bottom.pack(side="bottom", fill="x")
        self.line = label(
            bottom, "就绪   ·   左键放置，右键移除，滚轮缩放，按住中键平移", 9, MUTE
        )
        self.line.pack(side="left", padx=14, pady=7)
        self.count = label(bottom, "", 9, ACC)
        self.count.pack(side="right", padx=16)
        self.sidebar()
        self.inspector()
        area = self.area = box(root, BG)
        area.pack(side="left", fill="both", expand=True, padx=14, pady=12)
        bar = box(area, BG)
        bar.pack(fill="x", pady=(0, 9))
        self.name = label(bar, "", 14, TEXT, True)
        self.name.pack(side="left")
        for name, action in [
            ("清空", lambda: self.change([])),
            ("居中", self.home),
            ("重做", self.forward),
            ("撤销", self.back),
        ]:
            btn(bar, name, action).pack(side="right", padx=2)
        self.palette = box(area)
        self.palette.pack(side="bottom", fill="x", pady=(10, 0))
        self.make_palette()
        self.canvas = tk.Canvas(
            area, bg="#0d121a", highlightthickness=1, highlightbackground="#283244"
        )
        self.canvas.pack(fill="both", expand=True)
        for key, fn in [
            ("<Configure>", self.draw),
            ("<Button-1>", self.place),
            ("<Button-3>", self.erase),
            ("<Motion>", self.hover),
            ("<MouseWheel>", self.scale),
            ("<Button-2>", self.grab),
            ("<B2-Motion>", self.drag),
        ]:
            self.canvas.bind(key, fn)
        self.canvas.bind("<Leave>", lambda e: self.canvas.delete("hover"))
        root.bind("<Control-z>", lambda e: self.back())
        root.bind("<Control-y>", lambda e: self.forward())
        root.bind("<F11>", lambda e: self.focus_mode())
        root.bind("<Escape>", lambda e: self.stop.set())
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.restore()
        self.refresh()
        self.open_key(self.key)
        self.poll()

    def restore(self):
        try:
            if not self.workspace.exists() or self.workspace.stat().st_size > 500000:
                return
            data = json.loads(self.workspace.read_text(encoding="utf8"))
            drafts = {
                k: (validate(index(k), v), [], [])
                for k, v in data["drafts"].items()
                if k in TASKS
            }
            bookmarks = {
                k: validate(index(k), v)
                for k, v in data["bookmarks"].items()
                if k in TASKS
            }
            if data["key"] not in TASKS:
                return
            self.chosen = set(data["queue"]).intersection(TASKS)
            self.key = data["key"]
            self.bookmarks = bookmarks
            self.plan = drafts.get(self.key, ([], [], []))[0]
            self.drafts = drafts
        except (
            ValueError,
            OSError,
            KeyError,
            TypeError,
            AttributeError,
            RecursionError,
        ):
            self.log("未能恢复本地草稿，已开启空白棋盘。")

    def persist(self):
        self.drafts[self.key] = (self.plan, [], [])
        data = {
            "key": self.key,
            "queue": sorted(self.chosen),
            "drafts": {k: v[0] for k, v in self.drafts.items() if v[0]},
            "bookmarks": self.bookmarks,
        }
        self.workspace.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.workspace.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf8")
        tmp.replace(self.workspace)

    def focus_mode(self):
        self.focused = not self.focused
        if self.focused:
            self.left.pack_forget()
            self.right.pack_forget()
        else:
            self.left.pack(side="left", fill="y", before=self.area)
            self.right.pack(side="right", fill="y", before=self.area)
        self.focus_button.configure(
            text="退出专注  F11" if self.focused else "专注  F11"
        )

    def header(self):
        top = box(self.root, "#151d29")
        top.pack(fill="x")
        emblem = tk.Canvas(top, bg=top["bg"], width=42, height=42, highlightthickness=0)
        emblem.pack(side="left", padx=(14, 4), pady=7)
        for x, y, c in [(14, 13, ACC), (28, 21, "#739bff"), (14, 29, "#c09afb")]:
            hexagon(emblem, x, y, 8, c, c)
        label(top, "拼豆工坊", 15, TEXT, True).pack(side="left", padx=(0, 20))
        self.tabs = {}
        for t in ["自由拼豆", "精通路线", "游戏助手"]:
            b = btn(top, t, lambda t=t: self.tab(t))
            b.pack(side="left", padx=3)
            self.tabs[t] = b
        self.tabs[self.mode.get()].configure(fg=ACC)
        self.focus_button = btn(top, "专注  F11", self.focus_mode)
        self.focus_button.pack(side="left", padx=3)
        for t, fn in [
            ("使用说明", self.help),
            ("保存方案", self.save),
            ("打开方案", self.load),
        ]:
            btn(top, t, fn).pack(side="right", padx=4)

    def tab(self, t):
        if self.focused:
            self.focus_mode()
        self.mode.set(t)
        for key, b in self.tabs.items():
            b.configure(fg=ACC if t == key else TEXT)
        for page in self.pages.values():
            page.pack_forget()
        self.pages[t].pack(fill="both", expand=True)
        self.update()

    def sidebar(self):
        left = self.left = box(self.root, width=247)
        left.pack(side="left", fill="y")
        left.pack_propagate(False)
        label(left, "配方与挑战", 12, TEXT, True).pack(fill="x", padx=14, pady=(12, 6))
        e = tk.Entry(
            left,
            textvariable=self.query,
            bg=BG,
            fg=TEXT,
            insertbackground=ACC,
            bd=0,
            font=(FONT, 10),
        )
        e.pack(fill="x", ipady=6, padx=12)
        label(left, "搜索卡名或编号  ·  方框可加入队列", 9, MUTE).pack(
            fill="x", padx=12, pady=4
        )
        f = ttk.Combobox(
            left,
            textvariable=self.filter,
            values=["全部任务", "可挑战", "未完成", "已勾选", "已完成"],
            state="readonly",
            font=(FONT, 10),
        )
        f.pack(fill="x", padx=12, pady=(2, 8))
        self.query.trace_add("write", self.refresh)
        self.filter.trace_add("write", self.refresh)
        row = box(left)
        row.pack(side="bottom", fill="x", pady=10, padx=9)
        btn(row, "读取进度", self.progress).pack(side="left")
        btn(row, "下一项  ›", self.next).pack(side="right")
        area = box(left)
        area.pack(fill="both", expand=True, padx=(7, 3))
        self.list = tk.Listbox(
            area,
            font=(FONT, 10),
            bg=PANEL,
            fg=TEXT,
            bd=0,
            highlightthickness=0,
            selectbackground="#22454c",
            selectforeground=ACC,
            activestyle="none",
            exportselection=False,
        )
        scroll = ttk.Scrollbar(area, command=self.list.yview)
        scroll.pack(side="right", fill="y")
        self.list.configure(yscrollcommand=scroll.set)
        self.list.pack(fill="both", expand=True)
        self.list.bind("<Button-1>", self.pick)
        self.list.bind("<<ListboxSelect>>", self.select)

    def inspector(self):
        right = self.right = box(self.root, width=292)
        right.pack(side="right", fill="y")
        right.pack_propagate(False)
        body = box(right)
        body.pack(fill="both", expand=True, padx=14, pady=12)
        self.summary = label(body, "", 11, TEXT, True)
        self.summary.pack(fill="x")
        row = box(body)
        row.pack(fill="x", pady=8)
        self.stats = []
        for t in ["基础攻击", "基础防御", "特性槽"]:
            col = box(row, CARD)
            col.pack(side="left", padx=2, fill="both", expand=True)
            label(col, t, 9, MUTE).pack(pady=(5, 0))
            number = label(col, "0", 14, ACC, True)
            number.pack(pady=(0, 5))
            self.stats.append(number)
        self.info = label(body, "", 10, TEXT, justify="left")
        self.info.pack(fill="x")
        tk.Checkbutton(
            body,
            text="模拟满技能",
            variable=self.full,
            command=self.update,
            anchor="w",
            font=(FONT, 10),
            bg=PANEL,
            activebackground=PANEL,
            fg=MUTE,
            selectcolor=BG,
            activeforeground=ACC,
            bd=0,
        ).pack(fill="x", pady=3)
        box(body, CARD, height=1).pack(fill="x", pady=(3, 9))
        self.pages = {t: box(body) for t in self.tabs}
        free = self.pages["自由拼豆"]
        free.pack(fill="both", expand=True)
        label(free, "材料清单", 11, TEXT, True).pack(fill="x")
        self.materials = label(free, "", 10, MUTE, justify="left", wraplength=248)
        self.materials.pack(fill="x", pady=6)
        self.region = label(free, "", 10, ACC, justify="left", wraplength=248)
        self.region.pack(fill="x", pady=4)
        row = box(free)
        row.pack(fill="x", pady=4)
        btn(row, "记住当前摆法", self.bookmark).pack(side="left")
        btn(row, "交换摆法", self.swap).pack(side="right")
        self.diff = label(free, "", 9, MUTE, justify="left", wraplength=245)
        self.diff.pack(fill="x")
        self.extra = btn(free, "载入进阶制卡方案", self.preset)
        btn(free, "查看精通目标  ›", lambda: self.tab("精通路线")).pack(
            side="bottom", fill="x", pady=6
        )
        routepanel = self.pages["精通路线"]
        self.goal = label(routepanel, "", 10, TEXT, justify="left", wraplength=246)
        self.goal.pack(fill="x")
        row = box(routepanel)
        row.pack(fill="x", pady=8)
        btn(row, "提示一颗", self.suggest, True).pack(side="left")
        btn(row, "载入参考摆法", self.answer).pack(side="right")
        self.require = label(routepanel, "", 9, MUTE, justify="left", wraplength=247)
        self.require.pack(fill="x")
        btn(routepanel, "切换本地完成标记", self.mark).pack(
            side="bottom", fill="x", pady=6
        )
        game = self.pages["游戏助手"]
        label(
            game,
            "先开对应空棋盘并缩到最小。\n色彩升序、全部、第一页。\n点击后 5 秒内切回游戏。Esc 停止。",
            9,
            MUTE,
            justify="left",
        ).pack(fill="x")
        tk.Checkbutton(
            game,
            text="优先最高效能（默认最低）",
            variable=self.high,
            anchor="w",
            bg=PANEL,
            fg=TEXT,
            activeforeground=ACC,
            activebackground=PANEL,
            selectcolor=BG,
            font=(FONT, 9),
        ).pack(fill="x", pady=4)
        row = box(game)
        row.pack(fill="x")
        btn(row, "仅检查", lambda: self.play(True)).pack(side="left")
        btn(row, "摆放", lambda: self.play(False), True).pack(side="left", padx=6)
        btn(row, "停止", self.stop.set).pack(side="right")
        self.logs = tk.Text(
            game,
            font=(FONT, 9),
            bg=BG,
            fg=MUTE,
            wrap="word",
            relief="flat",
            height=4,
            padx=6,
            pady=5,
            state="disabled",
        )
        self.logs.pack(fill="both", expand=True, pady=8)

    def make_palette(self):
        row = box(self.palette)
        row.pack(fill="x", padx=8, pady=(7, 0))
        self.colbtn = {}
        for c in COLORS:
            b = btn(row, NAMES[c], lambda c=c: self.choose(c + "1"))
            b.pack(side="left", padx=2)
            self.colbtn[c] = b
        self.selected = label(row, "", 9, MUTE)
        self.selected.pack(side="right", padx=5)
        self.tray = []
        for j in range(8):
            c = tk.Canvas(
                self.palette,
                bg=BG,
                width=44,
                height=61,
                highlightthickness=1,
                cursor="hand2",
            )
            c.pack(side="left", expand=True, fill="x", padx=3, pady=7)
            c.bind("<Button-1>", lambda e, j=j: self.choose(self.piece[0] + str(j + 1)))
            c.bind("<Configure>", lambda e: self.show_shapes())
            self.tray.append(c)
        self.show_shapes()

    def choose(self, k):
        self.piece = k
        self.hint = None
        self.show_shapes()
        self.draw()

    def show_shapes(self):
        c = self.piece[0]
        self.selected.configure(text=f"{NAMES[c]} {self.piece[1]}   ·   白点为落点")
        for a, b in self.colbtn.items():
            b.configure(fg=BG if a == c else TINT[a], bg=TINT[a] if a == c else CARD)
        for j, t in enumerate(self.tray):
            k = c + str(j + 1)
            t.delete("all")
            w = t.winfo_width()
            t.configure(
                highlightbackground=TINT[c] if k == self.piece else PANEL,
                bg=DARK[c] if k == self.piece else BG,
            )
            pts = [project(x, y, 8, (0, 0)) for x, y in SHAPES[k]]
            xs, ys = zip(*pts)
            s = min(
                1, (w - 8) / (max(xs) - min(xs) + 10), 39 / (max(ys) - min(ys) + 10)
            )
            cx = w / 2 - (min(xs) + max(xs)) * s / 2
            cy = 22 - (min(ys) + max(ys)) * s / 2
            for x, y in pts:
                hexagon(t, cx + x * s, cy + y * s, 4.5 * s, TINT[c], BG)
            t.create_oval(cx - 2, cy - 2, cx + 2, cy + 2, fill="white", outline="")
            t.create_text(w / 2, 52, text=str(j + 1), fill=TEXT, font=(FONT, 9))

    def refresh(self, *args):
        query = self.query.get().strip().lower()
        f = self.filter.get()
        self.keys = []
        self.list.delete(0, "end")
        for k in self.order:
            i = index(k)
            name = title(k)
            done = k in self.done
            if (
                query
                and query not in (name + " " + k + " " + BOARDS[i]["code"]).lower()
            ):
                continue
            if f == "可挑战" and (
                done
                or any(shortage(evaluate(i, TASKS[k]["plan"])[1], levels(i, self.done)))
            ):
                continue
            if (
                (f == "已完成" and not done)
                or (f == "已勾选" and k not in self.chosen)
                or (f == "未完成" and done)
            ):
                continue
            self.keys.append(k)
            self.list.insert(
                "end",
                " "
                + ("☑" if k in self.chosen else "☐")
                + "  "
                + name
                + ("   ✓" if done else ""),
            )
            if done:
                self.list.itemconfig("end", fg=MUTE)
        if self.key in self.keys:
            j = self.keys.index(self.key)
            self.list.selection_set(j)
            self.list.see(j)
        self.count.configure(
            text=f"精通 {len(self.done)} / 85     队列 {len(self.chosen)}     显示 {len(self.keys)}"
        )

    def pick(self, e):
        if e.x > 28 or not self.keys:
            return
        k = self.keys[self.list.nearest(e.y)]
        self.chosen.symmetric_difference_update([k])
        self.refresh()
        return "break"

    def select(self, e):
        if self.list.curselection():
            self.open_key(self.keys[self.list.curselection()[0]])

    def open_key(self, k):
        self.drafts[self.key] = (self.plan, self.undo, self.redo)
        self.key = k
        self.i = index(k)
        self.board = BOARDS[self.i]
        self.plan, self.undo, self.redo = self.drafts.get(k, ([], [], []))
        self.map = {(x, y): c for x, y, c in self.board["map"]}
        self.name.configure(text=title(k))
        self.hint = None
        self.zoom = 1
        self.pan = (0, 0)
        self.piece = self.board["color"] + "1"
        self.show_shapes()
        self.extra.pack_forget()
        if str(self.i) in DATA["extras"]:
            self.extra.pack(fill="x", pady=6)
        self.update()

    def next(self):
        todo = [
            k
            for k in self.order
            if k not in self.done and (not self.chosen or k in self.chosen)
        ]
        if not todo:
            return self.log("本地队列已完成")
        k = (
            todo[(todo.index(self.key) + 1) % len(todo)]
            if self.key in todo
            else todo[0]
        )
        self.query.set("")
        self.filter.set("全部任务")
        self.open_key(k)
        self.refresh()

    def mark(self):
        self.done.symmetric_difference_update([self.key])
        self.refresh()
        self.update()
        self.log("仅更改当前会话的进度标记")

    def progress(self):
        folder = Path.home() / "AppData/LocalLow/lowiro/infalsus"
        files = list(folder.glob("*/release/savestate_V6.sav"))
        file = (
            files[0]
            if len(files) == 1
            else filedialog.askopenfilename(
                initialdir=folder if folder.exists() else Path.home(),
                filetypes=[("In Falsus V6", "savestate_V6.sav")],
            )
        )
        if not file:
            return
        try:
            self.done = read_progress(file)
        except (OSError, ValueError) as exc:
            return self.log(str(exc))
        self.full.set(False)
        self.refresh()
        self.update()
        self.log(f"只读导入成功，已完成 {len(self.done)} 项。")

    def change(self, plan):
        plan = [tuple(p) for p in plan]
        if self.plan == plan:
            return
        self.undo.append(self.plan)
        self.redo.clear()
        self.plan = plan
        self.hint = None
        self.update()

    def back(self):
        if self.undo:
            self.redo.append(self.plan)
            self.plan = self.undo.pop()
            self.hint = None
            self.update()

    def forward(self):
        if self.redo:
            self.undo.append(self.plan)
            self.plan = self.redo.pop()
            self.hint = None
            self.update()

    def answer(self):
        self.change(TASKS[self.key]["plan"])
        self.log("参考摆法已载入，撤销可恢复自己的方案。")

    def suggest(self):
        left = Counter(map(tuple, TASKS[self.key]["plan"])) - Counter(self.plan)
        if not left:
            return self.log("参考摆法中的粒子已经放完。")
        self.hint = next(iter(left))
        self.piece = self.hint[0]
        self.show_shapes()
        self.draw()
        self.log("点击虚线中的白点放置提示粒子。自己的摆法不同，建议先检查重叠。")

    def bookmark(self):
        self.bookmarks[self.key] = self.plan.copy()
        self.update()
        self.log("已记住这版，可以继续试拼，随时交换两版。")

    def swap(self):
        if self.key not in self.bookmarks:
            return self.log("请先记住一个摆法。")
        plan = self.bookmarks[self.key]
        self.bookmarks[self.key] = self.plan.copy()
        self.change(plan)

    def preset(self):
        self.change(DATA["extras"][str(self.i)])
        self.log("仅载入进阶布局。颜色、特性、效能请在游戏确认。")

    def update(self):
        stats, need, active = evaluate(self.i, self.plan)
        limit = levels(self.i, TASKS if self.full.get() else self.done)
        bad = shortage(need, limit)
        self.score = stats
        self.cap = limit
        self.penalty = sum(bad)
        if self.key in self.bookmarks:
            old, req, _ = evaluate(self.i, self.bookmarks[self.key])
            self.diff.configure(
                text="与记住的摆法相比\n"
                + "   ".join(
                    f"{name}{stats[k] - old[k]:+}"
                    for k, name in (
                        ("atk", "攻"),
                        ("def", "防"),
                        ("slots", "槽"),
                        ("count", "粒子"),
                    )
                )
                + f"   惩罚{sum(bad) - sum(shortage(req, limit)):+}"
            )
        else:
            self.diff.configure(text="记住一版后，可对比两种摆法。")
        self.summary.configure(
            text=f"粒子  {len(self.plan)} / {limit[0]}      区域  {len(active)} / {len(self.board['zones'])}"
        )
        for t, k in zip(self.stats, ["atk", "def", "slots"]):
            t.configure(text=f"{stats[k]:,}")
        self.info.configure(
            text=f"范围   ← {stats['left']}    ·    {stats['right']} →     预计惩罚 {sum(bad)}\n超载 {bad[0]}   超界 {bad[1]}   重叠 {bad[2]}   乖离 {bad[3]}",
            fg="#ffc28d" if any(bad) else TEXT,
        )
        t = TASKS[self.key]
        ok = bool(active) and passes(self.key, stats) and not any(bad)
        rewards = "、".join(f"{a} +{b}" for a, b in t["reward"].items())
        goal = (
            ("满技能模拟达标" if self.full.get() else "按当前进度预计达标")
            if ok
            else "目标  ·  零惩罚"
        )
        self.goal.configure(
            text=f"{goal}\n{describe(self.key)}\n奖励  {rewards}",
            fg=ACC if ok else TEXT,
        )
        need = evaluate(self.i, t["plan"])[1]
        self.require.configure(
            text=("旧脚本有过关记录" if t["recorded"] else "仅离线验证")
            + f"\n参考摆法需要 {need[0]} 个粒子额度\n超界 {need[1]}  ·  重叠 {need[2]}  ·  乖离 {need[3]}\n"
            + (
                "请读取进度或先完成前置挑战。"
                if any(shortage(need, levels(self.i, self.done)))
                else "按已标记进度，技能已满足。"
            )
        )
        counts = Counter(k for k, q, r in self.plan)
        self.materials.configure(
            text="   ".join(
                f"{NAMES[k[0]]}{k[1]}×{n}" for k, n in sorted(counts.items())
            )
            or "从下方选粒子，点击棋盘试拼。\n不会消耗游戏库存。"
        )
        self.region.configure(text="悬停彩色区域查看奖励")
        self.draw()

    def home(self):
        self.pan = (0, 0)
        self.zoom = 1
        self.draw()

    def scale(self, e):
        self.zoom = max(0.6, min(4, self.zoom * (1.12 if e.delta > 0 else 1 / 1.12)))
        self.draw()

    def grab(self, e):
        self.start = e.x - self.pan[0], e.y - self.pan[1]

    def drag(self, e):
        if self.start:
            self.pan = (e.x - self.start[0], e.y - self.start[1])
            self.draw()

    def pos(self, p):
        return project(*p, self.unit, self.center)

    def at(self, e):
        q = round((e.x - self.center[0]) / self.unit)
        return q, round((self.center[1] - e.y) * sqrt(3) / (2 * self.unit) - q / 2)

    def draw(self, e=None):
        if not hasattr(self, "map"):
            return
        c = self.canvas
        c.delete("all")
        w, h = c.winfo_width(), c.winfo_height()
        if w < 60 or h < 60:
            return
        xy = [(x, -(y + x / 2) * 2 / sqrt(3)) for x, y in self.map]
        xs, ys = zip(*xy)
        u = self.unit = (
            min(
                45,
                (w - 36) / (max(xs) - min(xs) + 2),
                (h - 40) / (max(ys) - min(ys) + 2),
            )
            * self.zoom
        )
        self.center = (
            w / 2 - u * (min(xs) + max(xs)) / 2 + self.pan[0],
            h / 2 - u * (min(ys) + max(ys)) / 2 + self.pan[1],
        )
        for pt, color in self.map.items():
            x, y = self.pos(pt)
            hexagon(
                c,
                x,
                y,
                u * 0.55,
                DARK.get(color, "#1b2635"),
                TINT.get(color, "#354455"),
            )
            if color and u > 11:
                c.create_oval(x - 2, y - 2, x + 2, y + 2, fill=TINT[color], outline="")
        occupied = set()
        for j, p in enumerate(self.plan, 1):
            for pt in cells(p):
                x, y = self.pos(pt)
                hexagon(
                    c,
                    x,
                    y,
                    u * 0.51,
                    TINT[p[0][0]],
                    "#ffda80" if pt in occupied else BG,
                    2 if pt in occupied else 1,
                )
                if pt in occupied:
                    c.create_text(x, y, text="×", fill=BG)
                occupied.add(pt)
            if u > 14:
                c.create_text(
                    *self.pos(p[1:]),
                    text=str(j),
                    fill=BG,
                    font=(FONT, max(7, min(11, int(u * 0.33))), "bold"),
                )
        if self.hint:
            for p in cells(self.hint):
                item = hexagon(c, *self.pos(p), u * 0.53, "", "#fcf9d8", 2)
                c.itemconfigure(item, dash=(4, 2))
            x, y = self.pos(self.hint[1:])
            c.create_oval(x - 4, y - 4, x + 4, y + 4, fill="white", outline="")
        c.create_text(
            13,
            14,
            anchor="nw",
            fill=MUTE,
            text=f"{self.board['code']}    /    {round(self.zoom * 100)}%",
            font=(FONT, 9),
        )

    def hover(self, e):
        c = self.canvas
        c.delete("hover")
        p = self.at(e)
        if not self.valid(p):
            c.delete("preview")
            return
        c.delete("preview")
        after, need, _ = evaluate(self.i, [*self.plan, (self.piece, *p)])
        penalty = sum(shortage(need, self.cap))
        delta = "   ".join(
            f"{name}{after[k] - self.score[k]:+}"
            for k, name in (("atk", "攻"), ("def", "防"), ("slots", "槽"))
        )
        c.create_text(
            c.winfo_width() - 12,
            14,
            anchor="ne",
            text=f"试放   {delta}   惩罚 {self.penalty} → {penalty}",
            fill="#ffaf84" if penalty > self.penalty else ACC,
            font=(FONT, 9),
            tags=("hover", "preview"),
        )
        for point in cells((self.piece, *p)):
            hexagon(
                c,
                *self.pos(point),
                self.unit * 0.5,
                "",
                TINT[self.piece[0]],
                2,
                "hover",
            )
        for coords, bonus in self.board["zones"]:
            if list(p) in coords:
                desc = {
                    "atk": "基础攻击",
                    "def": "基础防御",
                    "left": "向左",
                    "right": "向右",
                    "slots": "特性槽",
                    "type_change": "可变色编号",
                    "COST_reduce_iota_limit": "减少上限",
                    "forgive_discomfort": "抵消乖离",
                }
                self.region.configure(
                    text="   ".join(
                        f"{desc.get(k, k)} +{v}" for k, v in bonus.items() if v
                    )
                )
                return
        self.region.configure(text="悬停彩色区域查看奖励")

    def valid(self, p):
        return any(abs(p[0] - x) <= 5 and abs(p[1] - y) <= 5 for x, y in self.map)

    def place(self, e):
        p = self.at(e)
        if self.valid(p) and len(self.plan) < 60:
            self.change(self.plan + [(self.piece, *p)])

    def erase(self, e):
        pt = self.at(e)
        for j in reversed(range(len(self.plan))):
            if pt in cells(self.plan[j]) or pt == self.plan[j][1:]:
                self.change(self.plan[:j] + self.plan[j + 1 :])
                break

    def save(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("拼豆方案", "*.json")],
            initialfile=title(self.key) + ".json",
        )
        if path:
            try:
                Path(path).write_text(share(self.i, self.plan), encoding="utf8")
                self.log("已保存，可直接分享方案文件。")
            except (ValueError, OSError) as exc:
                self.log(str(exc))

    def load(self):
        path = filedialog.askopenfilename(filetypes=[("拼豆方案", "*.json")])
        if path:
            try:
                with open(path, encoding="utf-8-sig") as f:
                    i, plan = load_plan(f.read(16001))
                self.query.set("")
                self.filter.set("全部任务")
                k = next(
                    (
                        k
                        for k in self.order
                        if index(k) == i and TASKS[k]["plan"] == [list(x) for x in plan]
                    ),
                    f"{i}.1",
                )
                self.open_key(k)
                self.change(plan)
                self.refresh()
                self.log("已打开，未执行游戏操作。")
            except (ValueError, OSError, TypeError, RecursionError) as exc:
                self.log("打开失败  " + str(exc))

    def log(self, msg):
        self.line.configure(text=msg[:72])
        self.logs.configure(state="normal")
        self.logs.insert("end", time.strftime("%H:%M:%S") + "  " + msg + "\n")
        self.logs.see("end")
        self.logs.configure(state="disabled")

    def play(self, inspect):
        if self.busy:
            return self.log("已有任务运行中")
        if os.name != "nt":
            return self.log("游戏联动仅限 Windows")
        plan = self.plan.copy()
        i = self.i
        center = TASKS[self.key]["center"]
        high = self.high.get()
        try:
            targets(i, plan, center)
        except ValueError as exc:
            return self.log(str(exc))
        self.busy = True
        self.stop.clear()

        def worker():
            try:
                for n in range(5, 0, -1):
                    self.events.put(f"{n} 秒后检查 {BOARDS[i]['name']}，请切回游戏")
                    if self.stop.wait(1):
                        raise InterruptedError("已停止")
                Player(self.stop, self.events.put).run(i, plan, center, high, inspect)
            except (OSError, ValueError, RuntimeError, ct.ArgumentError) as exc:
                self.events.put("中止  " + str(exc))
            finally:
                self.events.put(None)

        threading.Thread(target=worker, daemon=True).start()

    def poll(self):
        while not self.events.empty():
            msg = self.events.get()
            if msg is None:
                self.busy = False
            else:
                self.log(msg)
        self.root.after(100, self.poll)

    def close(self):
        self.stop.set()
        if self.busy:
            self.root.after(120, self.close)
        else:
            try:
                self.persist()
            except OSError:
                if not messagebox.askyesno(
                    "草稿保存失败", "无法保存本地草稿，仍要退出吗？"
                ):
                    return
            self.root.destroy()

    def help(self):
        messagebox.showinfo(
            "使用说明",
            "自由拼豆\n左键放置，右键拿走。滚轮缩放，中键拖动。F11 切换专注。正常退出时自动保存草稿和对比摆法，分享请使用保存方案。\n\n精通路线\n按建议顺序浏览或勾选任务。先在游戏完成探索。读取进度只读取 V6 精通记录，不读取库存。模拟满技能仅作用于估算。\n\n游戏助手\n打开对应空白制成棋盘，滚轮向下缩到最小。粒子按色彩升序，选择全部，翻到第一页。开始后 5 秒内切回游戏。仅摆放当前一张，按住 Esc 或切出游戏可停止。核对特性、耗材和挑战亮起后再手动制成。",
        )
