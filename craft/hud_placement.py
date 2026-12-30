"""在当前的制成棋盘上校准、检查或摆放，不提交制成。"""

from .automatic import matches
from .desktop import DROP_X, DROP_Y, targets
from .exploration import aligned_center
from .identity import _empty, _minimum_zoom, label_distance, visible_score
from .model import TASKS, cells, index
from .tracking import locate
from .vision import check_board, visible_cells


def _empty_frame(player, request):
    im = player.capture()
    if request.bounds != player.bounds or not matches(im, "棋盘"):
        raise InterruptedError("画面变了，请重新打开制成页。")
    if not _empty(im):
        raise InterruptedError("未确认空棋盘。请清空豆子，露出左侧的已使用粒子数。")
    return im


def _center(im, pose, hidden):
    # 跟随提示允许几像素的抖动。落子前固定为最小格距，在附近用色格边缘细调。
    x, y = round(pose.x), round(pose.y)
    if visible_score(im, pose.board, (x, y), hidden) >= 0.96:
        return x, y
    return max(
        (
            visible_score(im, pose.board, (x + a, y + b), hidden),
            -(a * a + b * b),
            (x + a, y + b),
        )
        for a in range(-6, 7, 2)
        for b in range(-6, 7, 2)
    )[2]


def _verify(im, i, center, hidden):
    # 迷雾遮住大半棋盘时，用卡名和两侧颜色补充身份依据。
    # 仍需至少六格可见，且在边缘采样确认格距与位置。
    distance = label_distance(im, i) if hidden else None
    identified = (
        distance is not None
        and distance <= 18
        and visible_score(im, i, center, hidden) >= 0.8
    )
    check_board(im, i, center, hidden, identified=identified)
    # 大幅裁切时，一簇同色格可能在放大后仍然对上。额外核对整屏网格。
    if len(visible_cells(i, center, hidden, identified=True)) < 16 and not any(
        _minimum_zoom(im, (center[0], center[1] + dy)) for dy in (0, -1, 1)
    ):
        raise InterruptedError("可见色格太少，请把棋盘缩到最小再试。")


def _pan_to_plan(player, request, i, plan, center, preferred, hidden):
    dx, dy = preferred[0] - center[0], preferred[1] - center[1]
    steps = 1 + int(max(abs(dx) / 260, abs(dy) / 190))
    for _ in range(steps):
        player.pan(dx / steps, dy / steps)
    im = _empty_frame(player, request)
    actual = aligned_center(im, i, preferred, hidden)
    try:
        targets(i, plan, actual)
    except ValueError:
        # 例如「英雄」最左和最右的落点只留出约 13 像素余量。
        # 按实测每段拖动损失补偿一次，随后重新测量，仍越界便停止。
        moves = targets(i, plan, preferred)

        def correction(axis, bounds):
            coords = [move[axis + 1] for move in moves]
            low = bounds[0] - min(coords)
            high = bounds[1] - max(coords)
            drift = actual[axis] - preferred[axis]
            if low <= drift <= high:
                return 0
            # 在允许的平移区间内尽量给两侧各留 8 像素。
            margin = min(8, (high - low) // 2)
            aim = min(high - margin, max(low + margin, 0))
            return aim - drift - round(drift / steps)

        mx, my = correction(0, DROP_X), correction(1, DROP_Y)
        player.pan(mx, my)
        im = _empty_frame(player, request)
        actual = aligned_center(im, i, preferred, hidden)
        targets(i, plan, actual)
    _verify(_empty_frame(player, request), i, actual, hidden)
    return actual


def place_tracked(player, request, plan, fog, *, high=False, inspect=False):
    """重新核对两帧位置。全部落点都在操作区内时，不拖动玩家的棋盘。"""
    i = index(request.key)
    preferred = tuple(TASKS[request.key]["center"])
    targets(i, plan, preferred)
    if fog is not None and i not in fog:
        raise InterruptedError("无法核对这张卡的探索进度，请重新读取存档。")
    hidden = player.hidden = (fog or {}).get(i, frozenset())
    if any(cells(move) & hidden for move in plan):
        raise InterruptedError("摆法里还有没探索的格子，请先探索这张卡。")

    previous = request.pose
    center = None
    for _ in range(2):
        player.wait(0.22)
        im = _empty_frame(player, request)
        pose = locate(im, previous=previous, fog=fog)
        if not pose or pose.board != i:
            raise InterruptedError("没认出这张卡，请收起弹窗，让棋盘露出来。")
        if abs(pose.unit - 19.2) > 0.5:
            raise InterruptedError("请先把棋盘缩到最小。")
        current = _center(im, pose, hidden)
        if center and max(abs(a - b) for a, b in zip(center, current)) > 3:
            raise InterruptedError("棋盘还在移动，请等停稳后再试。")
        _verify(im, i, current, hidden)
        previous, center = pose, current

    try:
        targets(i, plan, center)
    except ValueError:
        # 同一方案已在 preferred 通过校验。只有当前偏移让落点越界才需平移。
        center = _pan_to_plan(player, request, i, plan, center, preferred, hidden)
    player.log(f"空棋盘已定位（{center[0]}, {center[1]}），共 {len(plan)} 个落点。")
    player.place(i, plan, center, high, inspect)
