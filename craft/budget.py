"""只读预演到全精通为止的探索。制成豆子按参考方案另算，不含精通后的补图。"""

from collections import Counter
from dataclasses import dataclass

from .automatic import exploration_issue
from .exploration import Unavailable, choose_reveal, nearby, schedule
from .model import BOARDS, SHAPES, TASKS, cells, index, route, skills_ready
from .planning import materials


@dataclass(frozen=True)
class ExplorationBudget:
    extra: Counter
    rounds: int
    pending: frozenset


def estimate_exploration(done, fog, counts):
    """沿用一条龙的选豆顺序。余量不够时假设补齐，无法规划的项标为未估。"""
    known = set(done)
    boards = {i: frozenset(h) for i, h in (fog or {}).items()}
    queue, _ = schedule(list(route()), known, boards)
    extra = Counter()
    rounds = 0
    abundant = Counter(dict.fromkeys(SHAPES, 9999))
    spare = Counter(counts) - materials(TASKS.keys() - known)
    while queue:
        deferred = []
        for key in queue:
            if not skills_ready(key, known):
                deferred.append(key)
                continue
            i = index(key)
            grid = {(x, y) for x, y, _ in BOARDS[i]["map"]}
            reserved = materials(TASKS.keys() - known)
            used = set()
            while exploration_issue(key, boards):
                # 先用现有余量，避免推荐本来就不必刷的粒子。
                try:
                    plan, _ = choose_reveal(
                        i, boards[i], known, reserved + spare, key, used
                    )
                except Unavailable:
                    try:
                        plan, _ = choose_reveal(
                            i, boards[i], known, abundant, key, used
                        )
                    except Unavailable:
                        deferred.append(key)
                        break
                occupied = {pt for move in plan for pt in cells(move)}
                revealed = nearby(occupied - (grid - boards[i])) & boards[i]
                if not revealed:
                    deferred.append(key)
                    break
                boards[i] -= revealed
                used.add(tuple(plan))
                cost = Counter(m[0] for m in plan)
                extra += cost
                spare -= cost
                rounds += 1
            else:
                known.add(key)
        if len(deferred) == len(queue):
            break
        queue = deferred
    return ExplorationBudget(extra, rounds, frozenset(TASKS.keys() - known))
