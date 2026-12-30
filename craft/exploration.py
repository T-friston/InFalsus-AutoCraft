"""根据未探索格与角色进度，安排先探索再制成。"""

from collections import Counter

from .additional import EXTRA, OFFSETS
from .automatic import QueuePlayer, available_tasks, bright, exploration_issue, matches
from .bridges import EXTRA as BRIDGES
from .cardstock import confirmed_card, read_cards
from .clear_early import EXTRA as EARLY
from .clear_early import OFFSETS as EARLY_OFFSETS
from .clear_late import EXTRA as END
from .clear_late import OFFSETS as END_OFFSETS
from .desktop import PlacementMiss, changed
from .edge_reveals import EXTRA as EDGE
from .hero import hero_plans
from .identity import matches_identity, visible_score
from .late_reveals import EXTRA as LATE
from .late_reveals import OFFSETS as LATE_OFFSETS
from .model import (
    BOARDS,
    DIRS,
    INITIAL_COLORS,
    TASKS,
    cells,
    evaluate,
    index,
    infusion_level,
    levels,
    read_fog,
    read_grid,
    read_progress,
    required_infusion,
    shortage,
    validate,
)
from .planning import materials
from .reveal_ui import is_confirm, is_exploring, is_result
from .reveals import CENTERS, RECIPES
from .scout import probes
from .stock import read_stock

START = {
    6: [
        ("r5", 5, 1),
        ("r5", 6, 3),
        ("r5", 6, 6),
        ("g1", -1, -1),
        ("g4", -1, 0),
        ("g5", 1, -1),
    ],
    11: [
        ("r5", -2, -1),
        ("r5", -5, 0),
        ("y2", 1, -1),
        ("y2", 3, 0),
        ("y5", 0, 0),
    ],
}


def schedule(keys, done, fog):
    unlocked = {i: frozenset() for i in fog}
    keys = sorted(keys, key=lambda k: "卡牌库存扩充" not in TASKS[k]["reward"])
    todo, skipped = available_tasks(keys, done, unlocked)
    # 每获得一项前置技能，都重新检查扩容任务能否提前。
    ready = set(done)
    ordered = []
    from .model import skills_ready

    while todo:
        pick = next(
            (
                k
                for k in todo
                if "卡牌库存扩充" in TASKS[k]["reward"] and skills_ready(k, ready)
            ),
            todo[0],
        )
        todo.remove(pick)
        ordered.append(pick)
        ready.add(pick)
    return ordered, skipped


MORE = {
    17: [[("r1", 0, -2), ("g1", 0, -1), ("r6", -2, 4)]],
    13: [[("g3", 0, -6), ("g1", 0, -7), ("p5", -4, -5), ("p6", -8, -4)]],
    15: [
        [
            ("r1", -1, 2),
            ("y1", -1, 3),
            ("y3", 0, 1),
            ("p6", 2, 2),
            ("p6", 7, 0),
            ("r5", 10, 0),
        ]
    ],
    11: [
        [
            ("r4", -5, 4),
            ("r6", -8, 4),
            ("y2", 1, -1),
            ("y2", 3, 0),
            ("y5", 0, 0),
        ],
        [("r5", -2, -1), ("r5", -2, -4), ("y2", 1, -1), ("y2", 3, 0), ("y5", 0, 0)],
    ],
}


def nearby(points, radius=2):
    reached = set(points)
    for _ in range(radius):
        reached |= {(x + a, y + b) for x, y in reached for a, b in DIRS}
    return reached


def anchored(occupied, safe):
    remaining = occupied - safe
    edge = occupied & safe
    while edge and remaining:
        edge = nearby(edge, 1) & remaining
        remaining -= edge
    return not remaining


def choose_reveal(i, hidden, done, counts, key=None, used=()):
    candidates = []
    shortage_error = None
    need = {p for m in TASKS[key]["plan"] for p in cells(m)} & hidden if key else set()
    options = (
        [
            (p, EARLY_OFFSETS.get((i, j), (640, 360)))
            for j, p in enumerate(EARLY.get(i, ()))
        ]
        if key is None
        else []
    )
    if key is None or i in (20, 25, 26, 37) or (i == 36 and len(hidden) <= 5):
        options.extend(
            (p, END_OFFSETS.get((i, j), (640, 360)))
            for j, p in enumerate(END.get(i, ()))
        )
    if i == 31 and any(q <= -9 for q, r in hidden) and len(hidden) <= 19:
        # 左侧孤岛的灰色格不能当起点。由绿区向左连续铺到最远一格。
        options[:0] = [
            ([("g5", -4, 2), ("g6", -3, 2), ("p6", -8, 5), ("p6", -13, 7)], (640, 360)),
            ([("g5", -4, 2), ("g6", -3, 2), ("p6", -8, 5), ("r4", -11, 5)], (640, 360)),
        ]
    if i == 35 and hidden <= {(-3, 6), (-2, 5), (5, -2), (6, -2)}:
        # 两片都可能已经露出但仍未激活，不能只擦过色区边缘。
        options[:0] = [
            ([("r1", -2, 3), ("b6", -3, 6), ("g5", 6, -1)], (640, 360)),
            ([("r1", -2, 3), ("p3", -2, 5), ("p3", 6, -1)], (640, 360)),
        ]
    if i == 36 and len(hidden) <= 5:
        # 两侧各有一片看得见但未激活的格子。两颗探路豆子都要搭在已激活的格子上。
        options[:0] = [
            ([("p1", 2, -6), ("b6", 14, -18), ("p4", 5, -11)], (540, 180)),
            ([("p1", 2, -6), ("p5", 15, -19), ("g5", 5, -11)], (540, 180)),
            ([("p1", 2, -6), ("b6", 14, -18)], (540, 180)),
            ([("p1", 2, -6), ("p4", 5, -11)], (540, 180)),
        ]
    if i in START:
        options.append((START[i], (640, 360)))
    options += [(plan, (640, 360)) for plan in MORE.get(i, [])]
    options += [
        (plan, OFFSETS.get((i, j), (640, 360)))
        for j, plan in enumerate(EXTRA.get(i, ()))
    ]
    options += [
        (plan, LATE_OFFSETS.get((i, j), (640, 360)))
        for j, plan in enumerate(LATE.get(i, ()))
    ]
    options += [(plan, (640, 360)) for plan in BRIDGES.get(i, ())]
    options += [(plan, (640, 360)) for plan in EDGE.get(i, ())]
    surplus = counts - materials(TASKS.keys() - done)
    priority = hero_plans(surplus) if i == 39 else []
    options[:0] = priority
    options += [
        (plan, CENTERS.get((i, j), (640, 360)))
        for j, plan in enumerate(RECIPES.get(i, ()))
    ]
    safe = {(x, y) for x, y, c in BOARDS[i]["map"]} - hidden
    role = BOARDS[i]["role"]
    rank = infusion_level(role, done)
    allowed = "rygbp" if rank else INITIAL_COLORS[role]
    limit = levels(i, done)

    def moves():
        yield from options
        if not candidates:
            yield from probes(i, hidden, safe, options, surplus, allowed, need)

    for j, (plan, center) in enumerate(moves()):
        if j >= len(options) and len(candidates) >= 24:
            break
        if len(plan) > BOARDS[i]["limit"] or required_infusion(role, plan) > rank:
            continue
        if tuple(plan) in used:
            continue
        occupied = set().union(*(cells(m) for m in plan))
        hits = nearby(occupied - safe) & hidden
        if not hits:
            continue
        _, req, active = evaluate(i, plan)
        if not anchored(occupied, safe):
            continue
        outside = sum(bool(cells(m) - safe) for m in plan)
        penalty_cap = 4 if i == 39 and 10 in active else 2
        if sum(shortage((req[0], outside, *req[2:]), limit)) > penalty_cap:
            continue
        zones = [
            bonus
            for n, (points, bonus) in enumerate(BOARDS[i]["zones"])
            if n in active and not any(tuple(p) in hidden for p in points)
        ]
        if not all(any(b.get(t) for b in zones) for t in ("atk", "def")):
            continue
        missing = Counter(m[0] for m in plan) - surplus
        if missing:
            shortage_error = Unavailable(
                "预留精通材料后，探索还缺 " + format_missing(missing)
            )
            continue
        if j < len(priority):
            return plan, center
        candidates.append(
            (bool(need & hits), len(need & hits), len(hits), -j, plan, center)
        )
    if not candidates:
        if shortage_error:
            raise shortage_error
        raise Unavailable("没有满足当前条件的探索摆法")
    return max(candidates)[-2:]


class Unavailable(InterruptedError):
    """棋盘仍可安全退出，当前没有满足条件的摆法。"""


def format_missing(missing):
    return "、".join(k + " × " + str(n) for k, n in missing.items())


def check_materials(plan, counts, done):
    reserve = materials(TASKS.keys() - done)
    missing = Counter(k for k, _, _ in plan) - (counts - reserve)
    if missing:
        raise Unavailable("预留精通材料后，探索还缺 " + format_missing(missing))


def aligned_center(im, i, center, hidden):
    # 拖拽起始有一小段不计入位移。先找位置，再逐像素对齐。
    def search(cx, cy, radius, step):
        return max(
            (
                visible_score(im, i, (x, y), hidden),
                -((x - center[0]) ** 2) - (y - center[1]) ** 2,
                (x, y),
            )
            for x in range(cx - radius, cx + radius + 1, step)
            for y in range(cy - radius, cy + radius + 1, step)
        )

    score, _, pos = search(*center, 12, 3)
    if score < 0.84:
        score, _, pos = search(*center, 40, 4)
    score, _, pos = search(*pos, 4, 1)
    if score < 0.78:
        raise InterruptedError("移动后无法核对目标区域")
    return pos


class Explorer(QueuePlayer):
    def verify_open(self, i):
        return super().verify_open(i) or bool(
            self.hidden and matches_identity(self.capture(), i, self.hidden)
        )

    def choose(self, j, key, high, repeat):
        self.advance_help("棋盘")
        return super().choose(j, key, high, repeat)

    def place(self, i, plan, center, high=False, inspect=False):
        if not getattr(self, "automatic_queue", False) or inspect:
            return super().place(i, plan, center, high, inspect)
        from .identity import _empty

        start = self.capture()
        exploring = is_exploring(start)

        def same_screen(im):
            return (
                is_exploring(im) if exploring else matches(im, "棋盘")
            ) and not changed(start, im, (41, 94, 224, 109))

        try:
            return super().place(i, plan, center, high, inspect)
        except PlacementMiss:
            # 仅限全程由队列控制、从空盘开始的试摆。不要重试提交和制成。
            if not _empty(start) or not same_screen(self.capture()):
                raise
            self._press(1020, 30, 0.68)
            self.move(930, 120)
            self.wait(0.23)
            empty = self.capture()
            if not same_screen(empty) or not _empty(empty):
                raise
            self.log("检测到漏放，已确认空盘，重新摆放一次")
            return super().place(i, plan, center, high, inspect)

    def finish(self, key, file):
        self.advance_help("棋盘")
        super().finish(key, file)

    def locate(self, i):
        from .automatic import trait_help

        im = self.capture()
        if matches(im, "棋盘") and trait_help(im):
            self.advance_help("棋盘")
            im = self.capture()
        if is_result(im):
            self.return_to_board(i)
            return
        if is_exploring(im):
            self._press(282, 28, 0.6)
            self.move(930, 120)
            self.until("棋盘")
        if matches(self.capture(), "棋盘"):
            self.zoom_out()
            if self.verify_open(i):
                return
            raise InterruptedError("请从配方列表开始，或打开当前任务的空棋盘")
        super().locate(i)

    def sufficient(self, key):
        i = index(key)
        if any(cells(move) & self.hidden for move in TASKS[key]["plan"]):
            return False
        if not exploration_issue(key, {i: self.hidden}):
            return True
        # 已由卡名、图标和空盘验证身份。只要已知色格仍能定位，就不为露出更多色格而消耗豆子。
        return self.sparse_ready(i, TASKS[key]["center"])

    def sparse_ready(self, i, center):
        from .model import project

        count = 0
        for q, r, c in BOARDS[i]["map"]:
            if not c or (q, r) in self.hidden:
                continue
            x, y = project(q, r, center=center)
            if 236 < x < 1066 and 50 < y < 554:
                count += 1
        return count >= 6 and matches_identity(self.capture(), i, self.hidden)

    def align(self, i, center):
        from .vision import visible_cells

        sparse = not visible_cells(i, center, self.hidden) or not visible_cells(
            i, (640, 360), self.hidden
        )
        if sparse and self.hidden and self.sparse_ready(i, center):
            return self.align_reveal(i, center)
        if tuple(center) != (640, 360):
            from .vision import check_board

            check_board(self.capture(), i, (640, 360), self.hidden)
            return self.align_reveal(i, center)
        return super().align(i, center)

    def align_reveal(self, i, center):
        if tuple(center) == (640, 360):
            return center
        dx, dy = center[0] - 640, center[1] - 360
        steps = 1 + int(max(abs(dx) / 260, abs(dy) / 190))
        for _ in range(steps):
            self.pan(dx / steps, dy / steps)
        im = self.capture()
        pos = aligned_center(im, i, center, self.hidden)
        # 英雄的两侧落点相距 825 像素，只有 14 像素的横向余量。
        # 拖动后的实际坐标可能偏移 20 像素，每次微调后重新识别。
        if i == 39 and tuple(center) in ((352, 749), (358, 749)):
            for _ in range(2):
                if 347 <= pos[0] <= 357:
                    break
                self.pan(352 - pos[0], 0)
                pos = aligned_center(self.capture(), i, (352, pos[1]), self.hidden)
        return pos

    def reveal_once(self, i, key, file, plan, center):
        from .desktop import targets

        targets(i, plan, center)
        before = self.hidden
        tiles = read_fog(file, tiles_only=True).get(i, before) if file else before
        grid = read_grid(file, i) if file else None
        stock = read_stock(file).counts
        done = read_progress(file)
        check_materials(plan, stock, done)
        self.log(f"探索「{BOARDS[i]['name']}」 · 本轮 {len(plan)} 颗")
        center = self.align_reveal(i, center)
        self.action("棋盘", 326, 28, 0.55)
        self.move(930, 120)
        self.wait(0.22)
        if not is_exploring(self.capture()):
            raise InterruptedError("没有进入探索模式，请检查游戏画面")
        self.place(i, plan, center)
        im = self.capture()
        if not is_exploring(im):
            raise InterruptedError("探索界面已变化，已保留棋盘")
        if bright(im, (1089, 505, 1250, 539)) < 200:
            self.wait(0.55)
            im = self.capture()
            if is_exploring(im) and bright(im, (1089, 505, 1250, 539)) < 200:
                self._press(1020, 30, 0.56)
                self.log("探索未生效，已撤销本轮试摆")
                self.return_to_board(i, moved=tuple(center) != (640, 360))
                return
            if not is_exploring(im):
                raise InterruptedError("未核实探索状态")
        self._press(1169, 521, 0.58)
        if not is_confirm(self.capture()):
            raise InterruptedError("未识别到探索确认框，未提交")
        if (
            read_fog(file).get(i) != before
            or read_stock(file).counts != stock
            or read_progress(file) != done
        ):
            raise InterruptedError("已切换进度或库存发生变化，未确认探索")
        if not is_confirm(self.capture()):
            raise InterruptedError("探索确认框已变化")
        self._press(783, 390, 2.4)
        expected = stock - Counter(m[0] for m in plan)
        for _ in range(22):
            after = read_fog(file).get(i)
            uncovered = None
            expanded = False
            if after is not None and not after < before and file:
                # 一组色区可能分两轮露出。色区尚未生效时核实本轮新开的格子。
                uncovered = read_fog(file, tiles_only=True).get(i)
                expanded = (
                    after == before and uncovered == tiles and grid < read_grid(file, i)
                )
            if (
                after is not None
                and (
                    after < before
                    or (uncovered is not None and uncovered < tiles)
                    or expanded
                )
                and read_stock(file).counts == expected
            ):
                break
            self.wait(0.18)
        else:
            raise InterruptedError("探索进度或豆子用量与预期不符，已停止，未重复提交")
        self.hidden = after
        if expanded:
            self.log("探索范围已扩大，继续解锁剩余色区")
        elif uncovered is not None:
            self.log(f"新开 {len(tiles - uncovered)} 格，还有色区未激活")
        else:
            self.log(f"已探索 {len(before) - len(after)} 格，剩余 {len(after)} 格")
        self.return_to_board(i)
        return True

    def return_to_board(self, i, moved=False):
        for _ in range(40):
            im = self.capture()
            if is_result(im):
                self.wait(0.45)
                if is_result(self.capture()):
                    self._press(637, 495, 1.2)
                continue
            if is_exploring(im) or matches(im, "棋盘"):
                break
            self.wait(0.18)
        else:
            raise InterruptedError("请查看游戏的探索结果")
        self.move(930, 120)
        self.wait(0.25)
        if is_exploring(self.capture()):
            self._press(282, 28, 0.65)
            self.move(930, 120)
        self.until("棋盘")
        self.zoom_out()
        if self.verify_open(i):
            return
        if moved:
            # 撤销无效试摆只移除粒子，游戏保留了拖拽偏移。核实是同张空盘后重新进入。
            from .identity import _empty, _title_distance

            im = self.capture()
            distance = _title_distance(im, BOARDS[i])
            if (
                matches(im, "棋盘")
                and _empty(im)
                and distance is not None
                and distance <= 20
            ):
                self.log("重新进入配方，恢复棋盘位置")
                self.leave_board()
                super().locate(i)
                return
        raise InterruptedError("探索结束后无法确认棋盘，请检查配方")

    def explore_board(self, file, i, key, done):
        used = set()
        missed = 0
        while self.hidden and (key is None or not self.sufficient(key)):
            plan, center = choose_reveal(
                i, self.hidden, done, read_stock(file).counts, key, used
            )
            used.add(tuple(plan))
            before = self.hidden
            progress = self.reveal_once(i, key, file, validate(i, plan), center)
            missed = missed + 1 if before == self.hidden and progress is not True else 0
            if missed >= 3:
                raise Unavailable("连续三轮没有解锁色区，先做其他配方")

    def execute_with_exploration(
        self, keys, file, explore_only=False, finish_map=False
    ):
        """一条龙先拿技能和卡位。每次制成和探索都核实存档，再做下一步。"""
        from .model import skills_ready, title

        self.cache = {}
        self.automatic_queue = True
        pending = [] if explore_only else list(dict.fromkeys(keys))
        total = len(pending)
        initial = read_progress(file)
        while pending:
            before = read_progress(file)
            deferred = []
            for key in pending:
                i = index(key)
                done = read_progress(file)
                if key in done:
                    continue
                if not skills_ready(key, done):
                    deferred.append(key)
                    continue
                fog = read_fog(file)
                if i not in fog:
                    self.log(f"暂缓 {title(key)}，未读到配方")
                    deferred.append(key)
                    continue
                self.hidden = fog[i]
                self.log(f"{len(done - initial) + 1}/{total}   正在查找 {title(key)}")
                missing = materials([key]) - read_stock(file).counts
                if missing:
                    self.log(f"暂缓 {title(key)}，缺少 " + format_missing(missing))
                    deferred.append(key)
                    continue
                self.locate(i)
                try:
                    self.explore_board(file, i, key, done)
                except Unavailable as exc:
                    self.log(f"暂缓 {title(key)}，{exc}")
                    self.leave_board()
                    deferred.append(key)
                    continue
                task = TASKS[key]
                self.run(i, task["plan"], task["center"])
                original = read_cards(file)
                self.finish(key, file)
                confirmed_card(original, read_cards(file), i)
                self.log("已验证完成  " + title(key))
            if not deferred:
                break
            if read_progress(file) == before:
                return f"仍有 {len(deferred)} 项暂缓，首先检查 {title(deferred[0])} 的材料和解锁条件。"
            pending = deferred
        done = read_progress(file)
        if finish_map and not TASKS.keys() <= done:
            return "仍有未完成的精通，已保留后续需要的豆子。"
        if explore_only or finish_map:
            fog = read_fog(file)
            boards = (
                list(range(len(BOARDS)))
                if finish_map
                else list(dict.fromkeys(index(k) for k in keys))
            )
            todo = [i for i in boards if fog.get(i)]
            if todo:
                self.log(f"补齐探索，剩余 {len(todo)} 张配方")
            for n, i in enumerate(todo, 1):
                self.hidden = read_fog(file).get(i)
                if self.hidden is None:
                    raise InterruptedError(f"无法读取「{BOARDS[i]['name']}」的探索进度")
                if not self.hidden:
                    continue
                name = BOARDS[i]["name"]
                self.log(f"{n}/{len(todo)}   正在探索 {name}")
                self.locate(i)
                try:
                    self.explore_board(file, i, None, done)
                except Unavailable as exc:
                    self.log(f"暂缓 {name}，{exc}")
                self.leave_board()
            left = read_fog(file)
            remaining = [BOARDS[i]["name"] for i in boards if i not in left or left[i]]
            if remaining:
                examples = "、".join(remaining[:3])
                return f"还有 {len(remaining)} 张配方未探索完，请先检查{examples}。"
            complete = sum(not h for h in left.values())
            return f"队列结束，精通 {len(done)}/{len(TASKS)}，完全探索 {complete}/{len(BOARDS)}。"
        return f"队列结束，当前已完成 {len(done)}/{len(TASKS)} 项精通。"
