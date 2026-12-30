"""自动制卡。每次转场均重新判断游戏界面，不盲点、不删卡。"""

import time

from PIL import ImageChops, ImageStat

from .desktop import Player
from .model import (
    BOARDS,
    TASKS,
    cells,
    index,
    needs_infusion,
    read_fog,
    read_progress,
    route,
    skills_ready,
    title,
)
from .vision import board_score, check_board, color, visible_cells

# 固定标题的 16 × 4 灰度特征。另行检查按钮、精通指示灯、游戏写入结果。
STATES = {
    "配方": (
        (307, 16, 396, 42),
        18,
        "edededeeededf1f1f1f1eeeeeeeeeeeeefefefefefeecbcfd6cfedf0efefefefefefefeff0ed95a1b7a6eaf1eff0f0efefefefefefefdedbe0e0eff0f0f0f0ef",
    ),
    "棋盘": (
        (369, 15, 430, 38),
        14,
        "010112593d2f666b31674d29406026000a00073a2727474c204d422c415427000401010100020000000003030104040205050505040605040604040405050406",
    ),
    "最终确认": (
        (52, 36, 186, 79),
        12,
        "0b0c0e0b0b09070b090909090a0a0b0b07175431605b49693c5b4555663139140912462e524c4b673c463851603c47230e0d0c0c0a0607080806080506070609",
    ),
    "空技能槽": (
        (516, 282, 760, 315),
        12,
        "3b4348463c40474b494b4e43413f3e32667b857f797c84868084867d8e7e613a5562706e6c6d72756f777a646d675a30292e34363433322c343d382b28292926",
    ),
    "已获得": (
        (575, 120, 699, 148),
        34,
        "b3ac86ad988eb5baaacbb395b59994aaaf825f96775f95a1a9c39580a4847a9cb2a575a68675a8a8d4c19183b08a749db2b1b1cccad5e3d1c1d3cad6d2d6c2cb",
    ),
    "精通完成": (
        (559, 236, 719, 267),
        17,
        "2a3326302320171a191a1e1a281524185c8751825f734a565844494561426d2d4e7b58795b65575e5a422f465d4a6e2c15221e27221d20171b212718201b2016",
    ),
}


def bright(im, box):
    px = im.crop(box).get_flattened_data()
    return sum(map(max, px)) / len(px)


def title_matches(im, name):
    area, threshold, ref = STATES[name]
    data = im.crop(area).convert("L").resize((16, 4)).get_flattened_data()
    return sum(abs(a - b) for a, b in zip(data, bytes.fromhex(ref))) < 64 * threshold


def recipe_tab(im):
    if title_matches(im, "配方"):
        return True
    # 鼠标刚点过配方时会遮住文字。只允许两侧亮底和左边深色六边形图标均吻合。
    for box in ((305, 16, 324, 41), (376, 16, 395, 41)):
        if sum(v > 200 for v in im.crop(box).convert("L").get_flattened_data()) < 420:
            return False
    icon = im.crop((262, 20, 292, 39)).convert("L").get_flattened_data()
    return 190 <= sum(v < 85 for v in icon) <= 310 and sum(v > 135 for v in icon) > 160


def matches(im, name):
    if name in ("配方", "大卡片"):
        if not recipe_tab(im):
            return False
    elif not title_matches(im, name):
        return False
    if name in ("配方", "大卡片"):
        # 同一个「配方」标签有两种布局，用筛选栏和展开图标区分。
        y = 81 if name == "大卡片" else 505
        if (
            sum(
                v > 145
                for v in im.crop((35, y, 121, y + 27)).convert("L").get_flattened_data()
            )
            < 50
        ):
            return False
        if name == "大卡片":
            return (
                sum(
                    v > 150
                    for v in im.crop((726, 619, 774, 665))
                    .convert("L")
                    .get_flattened_data()
                )
                > 165
            )
        return bright(im, (350, 501, 385, 534)) > 70
    if name == "棋盘":
        return bright(im, (266, 16, 298, 40)) > 120
    if name == "最终确认":
        return (
            bright(im, (1052, 634, 1242, 680)) > 200
            and bright(im, (1199, 28, 1255, 76)) > 38
            and not matches(im, "空技能槽")
            and not trait_help(im)
        )
    if name == "空技能槽":
        return (
            bright(im, (714, 401, 856, 423)) > 190
            and bright(im, (420, 400, 588, 425)) < 140
        )
    return True


def trait_help(im):
    # 首次带特性槽制卡有四页教学，底下的制成按钮仍然可见。
    return (
        bright(im, (180, 330, 423, 392)) > 212
        and bright(im, (860, 330, 1100, 392)) > 212
        and bright(im, (161, 413, 182, 436)) > 110
        and bright(im, (161, 407, 399, 412)) > 110
    )


def challenge_lit(im, key):
    x = 157 + 20 * (int(key.split(".")[1]) - 1)
    reward = im.crop((1052, 513, 1072, 532)).get_flattened_data()
    lamp = im.crop((x - 7, 172, x + 7, 187)).get_flattened_data()
    return (
        matches(im, "棋盘")
        and bright(im, (1089, 505, 1250, 539)) > 206
        and sum(min(p) > 190 for p in reward) > 28
        and sum(max(p) > 135 for p in lamp) > 39
    )


def slots(im):
    return [
        x for x in range(135, 1140, 100) if bright(im, (x - 38, 587, x - 25, 604)) > 55
    ]


def recipe_row(im):
    # 取完整小卡左上角色图标。两侧翻页箭头下露出的半张卡不能点击。
    row = []
    for x in slots(im):
        rgb = ImageStat.Stat(im.crop((x - 38, 587, x - 25, 604))).mean
        row.append((x, color(rgb) or color(rgb, 18)))
    return tuple(row)


def recipe_order(row):
    # 按等级升序时一页前进 11 张。整行颜色只用来猜位置，不能证明卡名。
    hues = tuple(c for _, c in row)
    if not hues or "" in hues:
        return ()
    if len(set(hues)) == 1:
        group = tuple(i for i, b in enumerate(BOARDS) if b["color"] == hues[0])
        return group if len(group) == len(row) else ()
    # 末页既允许不足 11 张，也允许向前补齐一屏。
    for start in (*range(0, len(BOARDS), 11), len(BOARDS) - 11):
        page = BOARDS[start : start + 11]
        if hues == tuple(b["color"] for b in page):
            return tuple(range(start, start + len(page)))
    return ()


def planned(keys, done):
    seen = set(done)
    output = []
    for k in keys:
        if k in seen:
            continue
        if not skills_ready(k, seen):
            raise ValueError(title(k) + " 的前置技能不足，请补齐前置任务或恢复推荐顺序")
        output.append(k)
        seen.add(k)
    return output


def exploration_issue(key, fog):
    """无存档时保留离线估算。实际开工前跳过还不能验证的配方。"""
    if fog is None:
        return ""
    i = index(key)
    if i not in fog:
        return "未解锁或无法读取探索进度"
    hidden = fog[i]
    if not hidden:
        return ""
    needed = {pt for move in TASKS[key]["plan"] for pt in cells(move)}
    gap = len(needed & hidden)
    if gap:
        return f"还需探索 {gap} 个落子格"
    for center in ((640, 360), TASKS[key]["center"]):
        if len(visible_cells(i, center, hidden)) < 6:
            return "可见色块太少，请先探索这张配方"
    return ""


def next_mastery(done, fog=None):
    """优先推荐当前就能做的任务。若全被阻挡，保留第一个要探索的目标。"""
    first = None
    for key in route(done):
        if first is None:
            first = key
        if not exploration_issue(key, fog) and skills_ready(key, done):
            return key
    return first


def available_tasks(keys, done, fog):
    """保持勾选顺序。暂缓的任务不计入后续角色技能。"""
    seen = set(done)
    ready, deferred = [], {}
    pending = []
    for key in dict.fromkeys(keys):
        if key in seen:
            continue
        reason = exploration_issue(key, fog)
        if reason:
            deferred[key] = reason
        else:
            pending.append(key)
    # 另一张已探索的卡也可能给出同一项技能，把新解锁的任务补到末尾。
    while pending:
        waiting = []
        for key in pending:
            if skills_ready(key, seen):
                ready.append(key)
                seen.add(key)
            else:
                waiting.append(key)
        if len(waiting) == len(pending):
            for key in waiting:
                deferred[key] = (
                    "尚未解锁所需颜色，请先完成灌输"
                    if needs_infusion(key, seen)
                    else "前置技能不足"
                )
            break
        pending = waiting
    return ready, deferred


class QueuePlayer(Player):
    def until(self, *names):
        for _ in range(24):
            im = self.capture()
            for name in names:
                if matches(im, name):
                    return name, im
            self.wait(0.18)
        raise InterruptedError("无法确认界面 " + " / ".join(names))

    def action(self, name, x, y, delay):
        if not matches(self.capture(), name):
            raise InterruptedError("画面已变化，停止于" + name)
        self._press(x, y, delay)

    def zoom_out(self):
        self.move(640, 360)
        for _ in range(9):
            self.guard()
            self.u.mouse_event(0x800, 0, 0, -120, 0)
            self.wait(0.09)
        self.move(860, 30)
        self.wait(0.42)

    def leave_board(self):
        self.action("棋盘", 197, 28, 0.92)
        self.until("配方", "大卡片")

    def open_board(self):
        self.action("配方", 1001, 414, 1.35)
        mode, im = self.until("棋盘", "配方")
        if mode == "配方":
            # 仅重试无消耗的配方入口，绝不重复最终制成。
            self.move(930, 120)
            self.wait(0.6)
            im = self.capture()
            if matches(im, "配方") and bright(im, (909, 390, 1097, 445)) >= 180:
                self.log("仍在配方页，重试打开棋盘")
                self.action("配方", 1001, 414, 1.35)
            self.until("棋盘")

    def _turn_recipe_page(self, im, forward):
        box = (92, 570, 1180, 665)
        x, y = (1231, 631) if forward else (48, 630)
        self.action("配方", x, y, 0.65)
        _, new = self.until("配方")
        diff = ImageChops.difference(im.crop(box), new.crop(box))
        return new if ImageStat.Stat(diff).mean[0] >= 4 else None

    def verify_open(self, i):
        im = self.capture()
        if board_score(im, i, (640, 360), self.hidden) < 0.83:
            return False
        check_board(im, i, (640, 360), self.hidden)
        return True

    def _try_recipe(self, i, row, x):
        self.action("配方", x, 618, 0.48)
        _, im = self.until("配方")
        if bright(im, (909, 390, 1097, 445)) < 180:
            return False
        self.open_board()
        self.zoom_out()
        if not self.verify_open(i):
            self.leave_board()
            return False
        self.cache[i] = (row, x)
        return True

    def locate(self, i):
        mode, im = self.until("配方", "大卡片")
        if mode == "大卡片":
            self.action("大卡片", 750, 645, 0.82)
            _, im = self.until("配方")

        # 先在当前页定位。相邻任务通常同页，不必先退回首页。
        missed = None
        for _ in range(5):
            row = recipe_row(im)
            order = recipe_order(row)
            cached = self.cache.get(i)
            if cached and cached[0] == row:
                x = cached[1]
            elif i in order:
                x = row[order.index(i)][0]
            elif order and len({c for _, c in row}) > 1:
                new = self._turn_recipe_page(im, i > order[-1])
                if new is None:
                    break
                im = new
                continue
            else:
                break
            if self._try_recipe(i, row, x):
                return
            missed = (row, x)
            self.cache.pop(i, None)
            _, im = self.until("配方")
            break

        # 新档、排序或筛选可能改变位置。缓存失效时也必须从头找，保留未知颜色。
        for _ in range(5):
            new = self._turn_recipe_page(im, False)
            if new is None:
                break
            im = new
        for _ in range(5):
            row = recipe_row(im)
            candidates = [x for x, hue in row if hue in ("", BOARDS[i]["color"])]
            # 同色卡换序时，先查其他位置，再重试可能漏点的那一格。
            candidates.sort(key=lambda x: (row, x) == missed)
            for x in candidates:
                if self._try_recipe(i, row, x):
                    return
            if len(row) < 11:
                break
            _, im = self.until("配方")
            new = self._turn_recipe_page(im, True)
            if new is None:
                break
            im = new
        raise InterruptedError("找不到对应棋盘，请确认配方已解锁、已探索并清除筛选")

    def finish(self, key, file):
        im = self.capture()
        if matches(im, "棋盘") and bright(im, (1089, 505, 1250, 539)) <= 206:
            raise InterruptedError("制成按钮未亮，请检查攻防是否都大于 0，棋盘已保留")
        if key in read_progress(file) or not challenge_lit(im, key):
            raise InterruptedError("精通未亮起或已经完成，已保留棋盘")
        self.confirm()
        self.check_result(key, file)

    def check_result(self, key, file):
        end = time.monotonic() + 4
        while key not in read_progress(file):
            if time.monotonic() > end:
                raise InterruptedError("未读到新进度，请手动检查，停止队列")
            self.wait(0.22)
        self.action("已获得", 640, 360, 1.55)
        self.until("精通完成")
        self.action("精通完成", 640, 355, 1.25)
        self.until("配方", "大卡片")

    def confirm(self):
        self._press(1171, 522, 1.6)
        self.confirm_card()

    def advance_help(self, screen):
        for n in range(4):
            im = self.capture()
            if not trait_help(im):
                return
            if not title_matches(im, screen):
                raise InterruptedError("无法确认教学页面")
            self.log(f"制卡教学，翻过第 {n + 1} 页")
            self.guard()
            self.u.keybd_event(0x20, 0x39, 8, 0)
            try:
                self.wait(0.06)
            finally:
                self.u.keybd_event(0x20, 0x39, 10, 0)
            self.wait(1.85)
        if trait_help(self.capture()):
            raise InterruptedError("教学尚未结束，请查看游戏")

    def confirm_card(self):
        self.advance_help("最终确认")
        self.until("最终确认")
        self.action("最终确认", 1145, 657, 0.65)
        state, _ = self.until("空技能槽", "已获得")
        if state == "空技能槽":
            self.action("空技能槽", 771, 414, 1.4)
            self.until("已获得")

    def craft_one(self, key, plan, high):
        self.cache = {}
        self.locate(index(key))
        self.run(index(key), plan, TASKS[key]["center"], high)
        im = self.capture()
        if not matches(im, "棋盘") or bright(im, (1089, 505, 1250, 539)) <= 206:
            raise InterruptedError("制成按钮未就绪，已保留棋盘")
        self.confirm()
        self.log("已制成一张卡，请在游戏内查看。")

    def execute(self, keys, file):
        self.cache = {}
        todo = planned(keys, read_progress(file))
        for n, key in enumerate(todo, 1):
            if key in read_progress(file):
                continue
            self.log(f"{n}/{len(todo)}   正在查找 {title(key)}")
            i = index(key)
            fog = read_fog(file)
            issue = exploration_issue(key, fog)
            if issue:
                raise InterruptedError(title(key) + "，" + issue)
            self.hidden = fog[i]
            self.locate(i)
            t = TASKS[key]
            self.run(i, t["plan"], t["center"])
            self.finish(key, file)
            self.log("已验证完成  " + title(key))
        self.log("队列结束")
