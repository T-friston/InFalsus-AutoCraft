"""按配方、技能和库存寻找零惩罚拼法。只读输入，不执行游戏操作。"""

from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import chain
from math import ceil
from struct import pack, unpack
from time import monotonic

from .model import (
    BOARDS,
    DATA,
    DIRS,
    SHAPES,
    TASKS,
    cells,
    evaluate,
    index,
    infusion_level,
    levels,
    passes,
    required_infusion,
    shortage,
    validate,
)

GOALS = {
    "mastery": "当前精通",
    "attack": "基础攻击优先",
    "defense": "基础防御优先",
    "balance": "攻防均衡",
}


def components(points):
    remaining = set(points)
    while remaining:
        stack = [remaining.pop()]
        group = set(stack)
        while stack:
            x, y = stack.pop()
            for a, b in DIRS:
                p = x + a, y + b
                if p in remaining:
                    remaining.remove(p)
                    group.add(p)
                    stack.append(p)
        yield group


def safe_tiles(i, hidden=()):
    return {(q, r) for q, r, _ in BOARDS[i]["map"]} - set(hidden)


def orphan_count(i, plan, hidden=()):
    safe = safe_tiles(i, hidden)
    return sum(
        group.isdisjoint(safe)
        for group in components(pt for m in plan for pt in cells(m))
    )


def efficiency(stock, plan, high=False):
    """模拟按同形状最低/最高效能逐颗取用。缺少任何一颗时不外推。"""
    if stock is None or not plan:
        return None
    need = Counter(m[0] for m in plan)
    total = 0
    for k, val, n, _ in sorted(stock.rows, key=lambda row: row[1], reverse=high):
        if need[k]:
            take = min(need[k], n)
            total += take * val
            need[k] -= take
    return None if any(need.values()) else total / len(plan)


def estimated_values(stats, average, penalties):
    """按实机结算反推。倍率按单精度，展示时才舍入，不能直接乘显示的百分比。"""
    if average is None:
        return None

    def single(n):
        return unpack("<f", pack("<f", n))[0]

    strength = single(single(average) / 100)
    factor = max(0, 1 - penalties**2 / 9)
    return tuple(ceil(stats[k] * strength * factor) for k in ("atk", "def"))


@dataclass(frozen=True)
class Request:
    key: str
    goal: str = "mastery"
    done: frozenset = frozenset(TASKS)
    fixed: tuple = ()
    counts: dict | None = None
    hidden: frozenset = frozenset()
    rare: bool = True
    excluded: frozenset = frozenset()


@dataclass(frozen=True)
class Result:
    plans: tuple
    note: str


def allowed(request):
    role = BOARDS[index(request.key)]["role"]
    infusion = infusion_level(role, request.done)
    return {
        k
        for k in SHAPES
        if k not in request.excluded
        and (request.rare or int(k[1:]) < 7)
        and (request.counts is None or request.counts.get(k, 0) > 0)
        and required_infusion(role, [(k, 0, 0)]) <= infusion
    }


def score(goal, stats, plan):
    a, d = stats["atk"], stats["def"]
    n_rare = sum(int(m[0][1:]) >= 7 for m in plan)
    if goal == "mastery":
        return -n_rare, -len(plan), a + d
    main = {"attack": a, "defense": d, "balance": min(a, d)}[goal]
    return main, a + d, -n_rare, -len(plan)


def solve(request, stop=None, seconds=4):
    """候选均按游戏规则复算。保留输入顺序，固定粒子不参与重新选位。"""
    key, goal = request.key, request.goal
    i = index(key)
    if goal not in GOALS:
        raise ValueError("未知求解目标")
    fixed = tuple(validate(i, list(request.fixed)))
    cap = levels(i, request.done)
    kinds = allowed(request)
    stock = request.counts
    safe = safe_tiles(i, request.hidden)
    if not safe:
        return Result((), "还没有可用的安全格，请先探索配方。")
    if not kinds:
        return Result((), "没有可用的豆子，请检查库存、灌输技能或稀有豆设置。")
    if any(m[0] not in kinds for m in fixed):
        return Result((), "已放的豆子受形状、库存或灌输技能限制。")
    if stock is not None and Counter(m[0] for m in fixed) - Counter(stock):
        return Result((), "库存不足以保留已放的豆子。")
    if any(cells(m) & request.hidden for m in fixed):
        return Result((), "已放的豆子占用了未探索格，请先探索或取消保留。")
    stats, need, _ = evaluate(i, fixed)
    if any(shortage(need, cap)[:3]):
        return Result((), "已放的豆子超出数量、超界或重叠耐性，请移走几颗再试。")
    if goal == "mastery" and any(
        stats[k[:-3]] > v for k, v in TASKS[key]["goal"].items() if k.endswith("Max")
    ):
        return Result((), "当前摆法已经超过精通要求的上限，请取消保留或移走几颗。")
    found = {}

    def consider(plan):
        if len(plan) > cap[0] or any(m[0] not in kinds for m in plan):
            return
        if stock is not None and Counter(m[0] for m in plan) - Counter(stock):
            return
        if request.hidden and any(cells(m) & request.hidden for m in plan):
            return
        st, req, _ = evaluate(i, plan)
        if not st["atk"] or not st["def"] or any(shortage(req, cap)):
            return
        if goal == "mastery" and not passes(key, st):
            return
        if orphan_count(i, plan, request.hidden):
            return
        found[tuple(sorted(plan))] = (score(goal, st, plan), tuple(plan))

    consider(fixed)
    # 参考解可用于快速给出保底结果。漏一颗、改了一颗时也尝试补余下的部分。
    seeds = [t["plan"] for k, t in TASKS.items() if index(k) == i]
    if str(i) in DATA["extras"]:
        seeds.append(DATA["extras"][str(i)])
    for seed in seeds:
        seen = Counter(fixed)
        additions = []
        for step in map(tuple, seed):
            if seen[step]:
                seen[step] -= 1
            else:
                additions.append(step)
        consider(fixed + tuple(additions))
    if seconds > 0 and len(fixed) < cap[0] and not (stop and stop.is_set()):
        _search(request, fixed, kinds, cap, safe, consider, stop, seconds)
    if stop and stop.is_set():
        return Result((), "已停止求解。")
    best = tuple(plan for _, plan in sorted(found.values(), reverse=True)[:4])
    if not best:
        note = "本次没找到零惩罚摆法。"
        if request.hidden:
            note += "还有未探索格，建议先补探索。"
        elif fixed:
            note += "可取消「保留已放豆子」再试。"
        elif stock is not None:
            note += "可取消库存限制，再核对缺少的豆子。"
        else:
            note += "请检查角色技能，或换个目标再试。"
        return Result((), note)
    return Result(best, "")


def _options(i, kinds, cap, safe, hidden, fixed):
    """按实际形状反推锚点。保留少量只负责连接色区的过桥豆。"""
    colors = {(q, r): c for q, r, c in BOARDS[i]["map"] if c and (q, r) in safe}
    anchors = defaultdict(set)
    for pt, c in colors.items():
        anchors[c].add(pt)
    fixed_tiles = Counter(p for m in fixed for p in cells(m))
    used_outside = sum(bool(cells(m) - safe) for m in fixed)
    spare_overlap = cap[2] - sum(n - 1 for n in fixed_tiles.values())
    for k in sorted(kinds):
        shape = SHAPES[k]
        choices = {(q - a, r - b) for q, r in anchors[k[0]] for a, b in shape}
        if len(shape) <= 3 or len(shape) == 6:
            choices.update(safe)
        for q, r in sorted(choices):
            m = k, q, r
            pts = cells(m)
            if pts & hidden or (pts - safe and used_outside >= cap[1]):
                continue
            if fixed_tiles and sum(p in fixed_tiles for p in pts) > spare_overlap:
                continue
            # 纯连接粒子允许占用其他颜色的空格。只有被其他粒子占据才算重叠。
            if not pts & anchors[k[0]] and not pts <= safe:
                continue
            yield m, pts


def _search(request, fixed, kinds, cap, safe, consider, stop, seconds):
    import highspy

    i = index(request.key)
    board = BOARDS[i]
    goal = request.goal
    h = highspy.Highs()
    h.silent()
    h.setOptionValue("threads", 2)
    h.setOptionValue("mip_rel_gap", 0.001)
    h.setOptionValue("mip_heuristic_effort", 0.2)
    if stop is not None:

        def interrupt(e):
            if stop.is_set():
                e.interrupt()

        h.cbMipInterrupt += interrupt
        h.cbSimplexInterrupt += interrupt
        h.cbIpmInterrupt += interrupt
    add = h.addConstr
    S = h.qsum
    stock = (
        None
        if request.counts is None
        else Counter(request.counts) - Counter(m[0] for m in fixed)
    )
    if stock is not None:
        kinds = kinds.intersection(stock)
    options = dict(_options(i, kinds, cap, safe, request.hidden, fixed))
    if not options or (stop and stop.is_set()):
        return
    variables = h.addBinaries(len(options))
    placed = dict(zip(options, variables))

    # 整数搜索中间的改进解也可能满足连通规则，留给玩家对比。
    def collect(event):
        values = event.data_out.mip_solution
        if len(values) >= len(options):
            consider(
                fixed + tuple(m for m, v in placed.items() if values[v.index] > 0.5)
            )

    h.cbMipImprovingSolution += collect
    colors = {(q, r): c for q, r, c in board["map"] if c}
    at = defaultdict(list)
    match = defaultdict(list)
    types = defaultdict(list)
    outside = []
    for m, v in chain(((m, 1) for m in fixed), placed.items()):
        pts = cells(m)
        if pts - safe:
            outside.append(v)
        types[m[0]].append(v)
        for pt in pts:
            at[pt].append(v)
            if colors.get(pt) == m[0][0]:
                match[pt].append(v)
    if request.counts is not None:
        for k, vs in types.items():
            if request.counts.get(k, 0) < len(vs):
                add(S(vs) <= request.counts.get(k, 0))
    add(S(outside) <= cap[1])
    occupied = {}
    for pt, vs in at.items():
        v = h.addBinary()
        occupied[pt] = v
        add(v <= S(vs))
        add(S(vs) <= min(1 + cap[2], len(vs)) * v)
    overlap = (
        S(len(SHAPES[m[0]]) * v for m, v in placed.items())
        + sum(len(SHAPES[m[0]]) for m in fixed)
        - S(occupied.values())
    )
    add(overlap <= cap[2])
    # 每一个目标格都被正确颜色覆盖，整区才生效。上限和负面效果也必须生效。
    effects = defaultdict(list)
    for coords, bonus in board["zones"]:
        flags = []
        if any(not match[tuple(p)] for p in coords):
            continue
        for p in coords:
            vs = match[tuple(p)]
            y = h.addBinary()
            add(y <= S(vs))
            add(S(vs) <= min(len(vs), 1 + cap[2]) * y)
            flags.append(y)
        z = h.addBinary()
        for flag in flags:
            add(z <= flag)
        add(z >= S(flags) - len(flags) + 1)
        for name, val in bonus.items():
            effects[name].append(val * z)

    def value(name):
        return S(effects[name])

    count = S(variables) + len(fixed)
    add(count + value("COST_reduce_iota_limit") <= cap[0])
    atk, defense = value("atk"), value("def")
    add(atk >= 1)
    add(defense >= 1)
    rare = S(v for m, v in placed.items() if int(m[0][1:]) >= 7)
    cost = count * 10 + rare * 250 + overlap + S(outside)
    if goal == "mastery":
        for tag, target in TASKS[request.key]["goal"].items():
            expr = count if tag == "countMax" else value(tag.removesuffix("Max"))
            add(expr <= target if tag.endswith("Max") else expr >= target)
        h.setObjective(cost)
    else:
        if goal == "balance":
            target = h.addVariable(lb=0)
            add(target <= atk)
            add(target <= defense)
        else:
            target = atk if goal == "attack" else defense
        h.setObjective(-target * 10000 - (atk + defense) * 0.1 + cost * 0.001)
    # 延迟加入连通约束。每个孤立的块必须包含一个安全根，或通过边缘与外部相连。
    roots = {pt: h.addBinary() for pt in safe if pt in occupied}
    add(S(roots.values()) <= cap[3] + 1 + value("forgive_discomfort"))
    end = monotonic() + seconds
    cuts = set()
    for _ in range(36):
        remaining = end - monotonic()
        if remaining <= 0 or (stop and stop.is_set()):
            return
        h.setOptionValue("time_limit", remaining)
        h.run()
        sol = h.getSolution()
        if not sol.value_valid:
            return
        plan = fixed + tuple(
            m for m, v in placed.items() if sol.col_value[v.index] > 0.5
        )
        groups = list(components(p for m in plan for p in cells(m)))
        st, _, _ = evaluate(i, plan)
        if len(groups) <= 1 + cap[3] + st["forgive_discomfort"] and all(
            g & safe for g in groups
        ):
            consider(plan)
            return
        prev = len(cuts)
        for group in groups:
            code = frozenset(group)
            if code in cuts:
                continue
            cuts.add(code)
            edge = {(x + a, y + b) for x, y in group for a, b in DIRS}
            edge = (edge - group) & occupied.keys()
            connected = S(roots[p] for p in group if p in roots) + S(
                occupied[p] for p in edge
            )
            for p in group:
                add(occupied[p] <= connected)
        if len(cuts) == prev:
            return
