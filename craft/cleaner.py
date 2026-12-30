"""自动清理仅通过游戏的粒子页操作，每色一次，提交后不重试。"""

from collections import Counter
from datetime import datetime
from pathlib import Path

from . import binview as ui
from .desktop import Player
from .model import COLORS, NAMES, TASKS, read_progress
from .stock import VISIBLE, ordered, parse_stock, pick_stacks, read_stock


def backup(file, folder, stock, done):
    data = file.read_bytes()
    if (
        parse_stock(data) != stock
        or read_progress(file) != done
        or data != file.read_bytes()
    ):
        raise ValueError("存档已变化，请重新选数量。")
    path = folder / datetime.now().strftime("%Y%m%d-%H%M%S-%f") / file.name
    path.parent.mkdir(parents=True, exist_ok=False)
    with path.open("xb") as f:
        f.write(data)
    if path.read_bytes() != data:
        raise OSError("备份校验失败")
    return path


def validate_order(stock, done, rows):
    size = sum(t[2] for t in rows)
    if not size or pick_stacks(stock, set(TASKS) - done, size) != rows:
        raise ValueError("清单已变化，请重新选择数量。")
    return size


def check_page(im, raw, stock, c, selected=None):
    if not ui.inventory_page(im) or not ui.ascending(im) or ui.active_color(im) != c:
        raise InterruptedError(f"请在「粒子」页取消筛选，按效能升序查看{NAMES[c]}色。")
    if ui.total(raw) != sum(stock.counts.values()):
        raise InterruptedError("库存总数与存档不符或被遮挡，请重新打开「粒子」。")
    if selected is None:
        if ui.batch(im):
            raise InterruptedError("请先退出游戏的批量选择。")
        return
    if (
        not ui.batch(im)
        or ui.selected(raw) != len(selected)
        or {j for j in range(VISIBLE) if ui.checked(im, j)} != set(selected)
    ):
        raise InterruptedError("勾选数量或位置不符。请退出批量选择再试。")


def check_slots(im, raw, slots):
    for i, row in slots.items():
        if not ui.verify(im, raw, i, row):
            k, v, n, _ = row
            detail = "形状不符" if not ui.silhouette(im, i, k) else "效能或数量不符"
            raise InterruptedError(
                f"第 {i // 8 + 1} 行第 {i % 8 + 1} 格{detail}，应为{NAMES[k[0]]}{k[1]}（效能 {v} × {n}）。请清除筛选、滚到顶部。"
            )


class Cleaner(Player):
    def capture_stock(self):
        im, raw = self.capture_pair()
        if raw.size != (2560, 1440):
            raw = raw.resize((2560, 1440))
        return im, raw

    def confirm_grid(self, stock, c, slots, selected):
        # 高亮渐变期间字体亮度和背景可能变化。仅重读画面，绝不重复点击。
        for attempt in range(5):
            im, raw = self.capture_stock()
            try:
                check_page(im, raw, stock, c, selected)
                check_slots(im, raw, slots)
                return
            except InterruptedError:
                if attempt == 4:
                    raise
                self.wait(0.18)

    def prepare(self, stock, c):
        # 移开游戏光标，避免悬停的高亮遮住数字。
        self.move(1050, 461)
        self.wait(0.22)
        for _ in range(10):
            im, raw = self.capture_stock()
            if not ui.inventory_page(im):
                raise InterruptedError("请打开游戏「配方 → 粒子」。")
            if ui.batch(im):
                if ui.selected(raw) != 0 or any(
                    ui.checked(im, j) for j in range(VISIBLE)
                ):
                    raise InterruptedError("游戏里已有勾选，请先退出批量选择。")
                self._press(98, 664, 0.48)
                self.move(1050, 461)
                self.wait(0.18)
                if ui.batch(self.capture()):
                    raise InterruptedError("请先退出批量选择。")
                continue
            if ui.total(raw) != sum(stock.counts.values()):
                raise InterruptedError("无法核对库存总数。请等游戏存盘后重试。")
            if not ui.ascending(im):
                self._press(98, 126, 0.36)
            elif ui.active_color(im) != c:
                self._press(55, round(315 + COLORS.index(c) * 200 / 3), 0.38)
                self.move(1050, 461)
                self.wait(0.18)
                break
            else:
                break

    def one_color(self, file, stock, c, rows):
        visible = ordered(stock, c)[:VISIBLE]
        slots = {visible.index(row): row for row in rows}
        self.prepare(stock, c)
        self.confirm_grid(stock, c, slots, None)
        self._press(98, 664, 0.36)
        self.move(1050, 461)
        self.wait(0.18)
        self.confirm_grid(stock, c, slots, set())
        for idx in sorted(slots):
            self._press(*ui.center(idx), 0.12)
            im = self.capture()
            if not ui.batch(im) or not ui.checked(im, idx) or ui.active_color(im) != c:
                raise InterruptedError("游戏未勾选目标，请退出批量选择。")
        self.move(1050, 461)
        self.wait(0.25)
        for _ in range(2):
            self.confirm_grid(stock, c, slots, slots)
        if read_stock(file) != stock:
            raise InterruptedError("库存已变化，请重新核对。")
        self._press(679, 681, 0.5)
        for _ in range(2):
            if not ui.prompt(self.capture()):
                raise InterruptedError("未识别到「删除粒子」确认框，请取消后重试。")
            self.wait(0.08)
        if read_stock(file) != stock:
            raise InterruptedError("库存已变化，请取消游戏里的删除。")
        expected = Counter(stock.rows) - Counter(rows)
        self._press(786, 412, 0.5)
        # 确认只点一次。逐项对照存档，不凭总数相等推断删除正确。
        for _ in range(20):
            self.wait(0.17)
            try:
                after = read_stock(file)
            except (OSError, ValueError):
                continue
            if Counter(after.rows) == expected:
                return after
            if after != stock:
                break
        raise InterruptedError("无法核实本批删除结果，请查看游戏库存。")

    def execute(self, file, folder, stock, done, rows, bounds):
        if self.bounds != bounds:
            raise InterruptedError("游戏窗口已移动。")
        file = Path(file)
        requested = validate_order(stock, done, rows)
        self.wait(0.25)
        path = backup(file, folder, stock, done)
        self.log("已备份到 " + str(path))
        removed = 0
        try:
            for c in dict.fromkeys(t[0][0] for t in rows):
                group = tuple(t for t in rows if t[0][0] == c)
                if read_progress(file) != done or read_stock(file) != stock:
                    raise InterruptedError("游戏进度已变化。")
                self.log(
                    f"核对{NAMES[c]}色 {len(group)} 组，共 {sum(t[2] for t in group)} 颗。"
                )
                stock = self.one_color(file, stock, c, group)
                removed += sum(t[2] for t in group)
        except (OSError, RuntimeError, ValueError) as exc:
            raise InterruptedError(
                f"已停止，已核实删除 {removed} / {requested} 颗。{exc}"
            ) from exc
        return f"已删除 {removed} 颗，库存还剩 {sum(stock.counts.values()):,} 颗。"
