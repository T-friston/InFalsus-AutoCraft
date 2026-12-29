"""材料与无技能对战的估算。"""

from collections import Counter
from math import ceil

from .model import SHAPES, TASKS


def materials(keys):
    return Counter(m[0] for k in dict.fromkeys(keys) for m in TASKS[k]["plan"])


def cleanup(stock, need, limit, keep=10):
    """按已知单颗效能升序，同档先从余量多的种类中取。保留队列和稀有粒子。"""
    candidates = []
    for k, values in stock.items():
        if k not in SHAPES or int(k[1]) > 6:
            continue
        spare = max(0, len(values) - need.get(k, 0) - keep)
        candidates.extend((v, -spare, k) for v in sorted(values)[:spare] if v < 750)
    return Counter((k, v) for v, _, k in sorted(candidates)[: max(0, limit)])


def battle(atk, hp, enemy_atk, enemy_hp, notes, near, miss):
    """输入为对战面板的有效合计值。无技能、五段均分，按每段八成共鸣近似。"""
    if (
        min(atk, hp, enemy_atk, enemy_hp, notes) <= 0
        or min(near, miss) < 0
        or near + miss > notes
    ):
        raise ValueError("请检查数值，NEAR 与 BREAK 合计不能超过音符数")
    # 用整数比较避免恰好归零被误报存活。
    limit = min(notes - near, (hp * notes - enemy_atk * notes - 1) // (4 * enemy_atk))
    left = hp - enemy_atk * (notes + 4 * miss) / notes

    def outgoing(m):
        base = atk * (notes - m - near / 2) / notes
        crit = 4 * atk * max(0, notes / 5 - m - near) / notes
        return base, base + crit

    base, estimate = outgoing(miss)
    lo, hi = -1, limit + 1
    while hi - lo > 1:
        mid = (lo + hi) // 2
        if outgoing(mid)[1] >= enemy_hp:
            lo = mid
        else:
            hi = mid
    phase = (
        min(5, max(1, ceil(5 * hp * notes / (enemy_atk * (notes + 4 * miss)))))
        if left <= 0
        else None
    )
    return {
        "limit": max(-1, limit),
        "left": left,
        "base": base,
        "estimate": estimate,
        "cap": lo,
        "phase": phase,
    }
