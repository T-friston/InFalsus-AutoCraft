"""从已揭开的攻防区域出发，为零散缺格临时补一颗普通粒子。"""

from collections import Counter

from .model import BOARDS, SHAPES, cells, evaluate, project


def safe_cores(i, safe, options, surplus):
    """提取已知摆法中用于点亮攻防区的粒子。保留不同配色的替代方案。"""
    bases = set()
    for plan, _ in options:
        inside = [tuple(m) for m in plan if cells(m) <= safe]
        if not inside:
            continue
        stats, _, active = evaluate(i, inside)
        if not (stats["atk"] > 0 and stats["def"] > 0):
            continue
        for a in active:
            if not BOARDS[i]["zones"][a][1].get("atk"):
                continue
            for d in active:
                if not BOARDS[i]["zones"][d][1].get("def"):
                    continue
                required = {
                    tuple(pt) for n in {a, d} for pt in BOARDS[i]["zones"][n][0]
                }
                core = tuple(sorted(m for m in inside if cells(m) & required))
                if not (Counter(m[0] for m in core) - surplus):
                    bases.add(core)
    return sorted(bases, key=lambda b: (len(b), b))


def fit_center(plan):
    xs, ys = zip(*(project(q, r) for _, q, r in plan))

    def slide(coords, lo, hi):
        return max(lo - min(coords), min(0, hi - max(coords)))

    if max(xs) - min(xs) > 740 or max(ys) - min(ys) > 418:
        return None
    return 640 + slide(xs, 280, 1020), 360 + slide(ys, 85, 503)


def probes(i, hidden, safe, options, surplus, allowed, targets):
    """只试能直接覆盖雾格并接上已知格的摆法。外部仍核对惩罚与消耗。"""
    bases = safe_cores(i, safe, options, surplus)
    if not bases:
        return
    pieces = sorted(
        (k for k in SHAPES if k[0] in allowed and int(k[1]) <= 6 and surplus[k] > 0),
        key=lambda k: (-surplus[k], k),
    )[:12]
    tested = set()
    wanted = targets or hidden
    for q, r in sorted(hidden, key=lambda p: (p not in wanted, p)):
        for k in pieces:
            for dx, dy in SHAPES[k]:
                probe = (k, q - dx, r - dy)
                if probe in tested:
                    continue
                tested.add(probe)
                tiles = cells(probe)
                if not (tiles & safe):
                    continue
                for base in bases[:6]:
                    plan = [*base, probe]
                    center = fit_center(plan)
                    if center is not None:
                        yield plan, center
