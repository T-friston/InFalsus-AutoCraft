"""手动拼豆的下一项建议。只返回进度和缺口，不返回参考摆法。"""

from dataclasses import dataclass
from functools import lru_cache

from .model import BOARDS, NAMES, TAGS, TASKS, cells, index, skills_ready
from .planning import materials


@dataclass(frozen=True, slots=True)
class Recommendation:
    key: str | None
    reason: str
    action: str
    ready: bool


def _action(gap, missing):
    if gap is None and missing is None:
        return "请核对探索进度和库存"
    steps = []
    if gap is None:
        steps.append("请核对探索进度")
    elif gap:
        steps.append(f"先探索 {gap} 格")
    if missing is None:
        steps.append("请核对库存")
    elif missing:
        # 小窗只列最多两种缺料，不列已持有的粒子。
        kinds = sorted(missing, key=lambda k: (-missing[k], k))
        items = "、".join(f"{NAMES[k[0]]}{k[1:]}×{missing[k]}" for k in kinds[:2])
        tail = f"等 {len(kinds)} 种" if len(kinds) > 2 else ""
        steps.append(f"还缺{items}{tail}")
    return "，".join(steps) or "现在能拼"


@lru_cache(maxsize=8)
def _eligible(done, pending):
    # 小窗反复刷新时只复用技能判断。探索和库存每次都按最新输入计算。
    available = {k for k in pending if skills_ready(k, done)}
    blocked = [k for k in pending if k not in available]
    result = []
    for key in pending:
        if key not in available:
            continue
        role = BOARDS[index(key)]["role"]
        reward = TASKS[key]["reward"]
        skill = any(reward.get(name) for name in (*TAGS, "灌输"))
        gained = 0
        if skill:
            # 只数这一步单独能补齐技能的任务，不假设后续精通已经完成。
            after = done | {key}
            gained = sum(
                skills_ready(other, after)
                for other in blocked
                if BOARDS[index(other)]["role"] == role
            )
        result.append((key, gained, skill))
    return tuple(result)


def recommend(done, fog=None, counts=None, current=None) -> Recommendation:
    """只比较当前技能已满足的任务。缺少存档时可给参考，但不确认就绪。

    有探索记录时，只考虑其中的棋盘。手动拼豆只检查实际落子格，
    不要求自动识别棋盘所需的可见色块数量。
    """
    done = frozenset(done)
    pending = tuple(
        k
        for k in TASKS
        if k not in done and (fog is None or fog.get(index(k)) is not None)
    )
    if not pending:
        if TASKS.keys() <= done:
            return Recommendation(None, "精通已全部完成", "无需继续拼豆", False)
        return Recommendation(None, "未读到剩余配方", "请检查配方解锁和存档进度", False)

    available = _eligible(done, pending)
    if not available:
        return Recommendation(
            None, "当前配方还缺前置技能", "请先解锁其他配方或核对进度", False
        )

    choices = []
    for key, gained, skill in available:
        i = index(key)
        reward = TASKS[key]["reward"]
        expansion = bool(reward.get("卡牌库存扩充"))

        gap = None if fog is None else 0
        if fog is not None and fog[i]:
            occupied = {p for move in TASKS[key]["plan"] for p in cells(move)}
            gap = len(occupied & fog[i])
        cost = materials([key])
        missing = None
        if counts is not None:
            missing = {
                kind: n - counts.get(kind, 0)
                for kind, n in cost.items()
                if n > counts.get(kind, 0)
            }
        rare = sum(n for kind, n in cost.items() if int(kind[1:]) >= 7)

        # 先选不缺料、已探明的任务。条件相近时少切棋盘，再看收益和消耗。
        rank = (
            sum(missing.values()) if missing else 0,
            bool(gap),
            i != current,
            gap or 0,
            not expansion,
            -gained,
            not skill,
            rare,
            sum(cost.values()),
            i,
            int(key.split(".")[1]),
        )
        if expansion:
            reason = "可扩充卡牌库存"
        elif gained:
            reason = f"可为 {gained} 项后续精通补齐技能"
        elif reward:
            reason = f"可获得「{next(iter(reward))}」"
        else:
            reason = "可推进精通进度"
        if i == current:
            reason = "优先当前棋盘，" + reason
        ready = gap == 0 and missing is not None and not missing
        choices.append(
            (rank, Recommendation(key, reason, _action(gap, missing), ready))
        )

    return min(choices, key=lambda row: row[0])[1]
