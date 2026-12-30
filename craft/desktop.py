"""前台窗口检查与单张摆放。制成只由独立的精通队列触发。"""

import ctypes as ct
import time
from ctypes import wintypes as wt

from PIL import Image, ImageChops, ImageGrab

from .model import BOARDS, project, validate
from .vision import board_score, check_board, page


def targets(i, plan, center):
    plan = validate(i, plan)
    if not plan or len(plan) > BOARDS[i]["limit"]:
        raise ValueError("请检查粒子数量")
    out = []
    for k, q, r in plan:
        x, y = project(q, r, center=center)
        if not (230 < x < 1070 and 42 < y < 548):
            raise ValueError("摆放位置超出可操作区域，请调整方案或手动摆放")
        out.append((k, x, y))
    return out


def arrange(moves, pages):
    slots = {}
    for n, ls in enumerate(pages):
        for j, key in enumerate(ls):
            if key:
                if key in slots:
                    raise ValueError("粒子重复，请使用色彩升序、全部、第一页")
                slots[key] = (n, j)
    missing = {k for k, x, y in moves} - slots.keys()
    if missing:
        raise ValueError("缺少或无法识别粒子 " + " ".join(sorted(missing)))
    return sorted((slots[k], n, k, x, y) for n, (k, x, y) in enumerate(moves))


def picker(im, xx, high):
    # 展开列表时两侧快捷按钮固定，折叠时跟随所选粒子。
    def light(x):
        return (
            sum(
                v > 130
                for v in im.crop((x, 557, x + 24, 565))
                .convert("L")
                .get_flattened_data()
            )
            > 65
        )

    if light(18) and light(1196):
        return 1230 if high else 49
    if light(max(20, xx - 109)) or light(xx + 45):
        return min(1229, xx + 77) if high else max(65, xx - 78)
    return None


def changed(before, after, box):
    return bool(
        ImageChops.difference(before.crop(box), after.crop(box))
        .convert("L")
        .point(lambda n: 255 if n > 26 else 0)
        .getbbox()
    )


def can_repick(before, after, j, key):
    # 选择栏已收起，且已使用数量、效能文字和整个可见棋盘都未变化才可重取。
    return (
        picker(after, 135 + j * 70, False) is None
        and page(after)[j] == key
        and not changed(before, after, (165, 326, 216, 365))
        and not changed(before, after, (237, 48, 1070, 548))
    )


class Player:
    hidden = frozenset()

    def __init__(self, stop, log):
        self.stop = stop
        self.log = log
        self.u = ct.windll.user32
        self.h = self.u.FindWindowW("UnityWndClass", "In Falsus")
        if not self.h:
            raise ValueError("未检测到 In Falsus")
        self.bounds = self.rect()

    def rect(self):
        u = self.u
        r = wt.RECT()
        p = wt.POINT()
        if self.stop.is_set() or u.GetAsyncKeyState(27) & 32768:
            raise InterruptedError("已停止")
        if u.GetForegroundWindow() != self.h or u.IsIconic(self.h):
            raise InterruptedError("游戏不在前台")
        if not u.GetClientRect(self.h, ct.byref(r)) or not u.ClientToScreen(
            self.h, ct.byref(p)
        ):
            raise InterruptedError("无法读取游戏窗口")
        if r.right < 1280 or r.bottom < 720 or abs(r.right / r.bottom - 16 / 9) > 0.005:
            raise ValueError("请使用 16:9，至少 1280 × 720")
        return p.x, p.y, p.x + r.right, p.y + r.bottom

    def guard(self):
        if self.rect() != self.bounds:
            raise InterruptedError("游戏窗口变化")

    def wait(self, t):
        until = time.monotonic() + t
        while time.monotonic() < until:
            self.guard()
            time.sleep(0.012)

    def move(self, x, y):
        self.guard()
        a, b, c, d = self.bounds
        # 先在客户区内取整，避免 1.5 倍缩放时窗口原点的奇偶性让落点偏移一像素。
        p = wt.POINT(a + round(x * (c - a) / 1280), b + round(y * (d - b) / 720))
        if (
            not (a <= p.x < c and b <= p.y < d)
            or self.u.GetAncestor(self.u.WindowFromPoint(p), 2) != self.h
        ):
            raise InterruptedError("游戏被遮挡")
        # Unity 需要鼠标移动事件更新悬停目标。相对整个虚拟桌面定位。
        vx, vy, vw, vh = (self.u.GetSystemMetrics(n) for n in (76, 77, 78, 79))
        if not (vx <= p.x < vx + vw and vy <= p.y < vy + vh):
            raise InterruptedError("游戏窗口不在可见屏幕内")
        # 游戏的虚拟指针偶尔会漏掉第一次大幅移动。用两次微移刷新悬停。
        for offset, delay in ((0, 0.018), (1, 0.018), (0, 0.042)):
            self.u.mouse_event(
                0xC001,
                round((p.x + offset - vx + 0.5) * 65536 / vw),
                round((p.y - vy + 0.5) * 65536 / vh),
                0,
                0,
            )
            self.wait(delay)
            actual = wt.POINT()
            if (
                not self.u.GetCursorPos(ct.byref(actual))
                or abs(actual.x - p.x - offset) + abs(actual.y - p.y) > 5
            ):
                raise InterruptedError("检测到鼠标移动")

    def click(self, x, y, t=0.18):
        if not (
            (y == 682 and 40 <= x <= 1235)
            or (y == 597 and 40 <= x <= 1250)
            or (230 < x < 1070 and 42 < y < 548)
        ):
            raise ValueError("不在可操作范围")
        self._press(x, y, t)

    def _press(self, x, y, t):
        self.move(x, y)
        self.guard()
        self.u.mouse_event(2, 0, 0, 0, 0)
        try:
            self.wait(0.085)
        finally:
            self.u.mouse_event(4, 0, 0, 0, 0)
        self.wait(t)

    def capture_pair(self):
        self.guard()
        source = ImageGrab.grab(self.bounds, all_screens=True)
        im = source.resize((1280, 720), Image.Resampling.BILINEAR).convert("RGB")
        self.guard()
        return im, source

    def capture(self):
        return self.capture_pair()[0]

    def pan(self, dx, dy):
        self.move(630, 315)
        self.u.mouse_event(2, 0, 0, 0, 0)
        try:
            for j in range(1, 16):
                self.move(630 + dx * j / 15, 315 + dy * j / 15)
        finally:
            self.u.mouse_event(4, 0, 0, 0, 0)
        self.wait(0.35)

    def align(self, i, center):
        im = self.capture()
        if board_score(im, i, center, self.hidden) < 0.75 and tuple(center) != (
            640,
            360,
        ):
            check_board(im, i, (640, 360), self.hidden)
            dx, dy = center[0] - 640, center[1] - 360
            n = max(1, int(max(abs(dx) / 260, abs(dy) / 190)) + 1)
            for j in range(n):
                self.pan(dx / n, dy / n)
            im = self.capture()
            _, _, center = max(
                (
                    board_score(im, i, (center[0] + u, center[1] + v), self.hidden),
                    -(u * u + v * v),
                    (center[0] + u, center[1] + v),
                )
                for u in range(-10, 11, 2)
                for v in range(-10, 11, 2)
            )
        check_board(im, i, center, self.hidden)
        return center

    def choose(self, j, key, high, repeat):
        xx = 135 + j * 70
        if not repeat:
            # 悬停会让蓝色高亮盖住绿色小粒子。先移到工具栏上方，核对后再点击。
            self.move(xx, 578)
            if page(self.capture())[j] != key:
                raise InterruptedError("粒子栏变化，停止摆放")
            self.click(xx, 682, 0.35)
        for attempt in range(2):
            im = self.capture()
            pick = picker(im, xx, high)
            if pick is not None:
                return im, pick
            if attempt or repeat:
                break
            # 偶发漏点时先移开指针，只在栏位仍是同一种且面板未展开时重选。
            self.move(990, 135)
            self.wait(0.3)
            im = self.capture()
            pick = picker(im, xx, high)
            if pick is not None:
                return im, pick
            if page(im)[j] != key:
                break
            self.log("效能栏未打开，重新选择一次 " + key)
            self.click(xx, 682, 0.5)
        raise InterruptedError("无法识别效能选择栏，请检查粒子数量")

    def run(self, i, plan, center, high=False, inspect=False):
        targets(i, plan, center)
        center = self.align(i, center)
        moves = targets(i, plan, center)
        im = self.capture()
        pages = [page(im)]
        if not any(pages[0]):
            raise ValueError("无法识别粒子栏")
        for j in range(2):
            if {k for k, _, _ in moves} <= {k for row in pages for k in row}:
                break
            self.click(1228, 682, 0.54)
            cur = page(self.capture())
            if cur == pages[-1]:
                break
            pages.append(cur)
        for j in range(len(pages) - 1):
            self.click(50, 682, 0.52)
        order = arrange(moves, pages)
        if inspect:
            self.log("棋盘和粒子种类匹配，未摆放。")
            return
        current = 0
        prev = None
        for step, ((pg, j), _, key, x, y) in enumerate(order, 1):
            while current < pg:
                self.click(1228, 682, 0.54)
                current += 1
                prev = None
            for attempt in range(2):
                im, pick = self.choose(j, key, high, prev == j and not attempt)
                self.click(pick, 597, 0.32)
                for f in (0.4, 0.8):
                    self.move(pick + (x - pick) * f, 597 + (y - 597) * f)
                self.click(x, y, 0.28)
                self.move(990, 135)
                self.wait(0.16)
                after = self.capture()
                if changed(im, after, (x - 10, y - 10, x + 10, y + 10)):
                    break
                if attempt or not can_repick(im, after, j, key):
                    raise InterruptedError("未检测到落子，已停止")
                self.log("棋盘及已用数量未变化，重新取粒子一次 " + key)
            prev = j
            self.log(f"{step}/{len(order)}  {key}")
        self.log("摆放结束")
