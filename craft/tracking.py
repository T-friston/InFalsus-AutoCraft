"""只读游戏引导。每一帧用标题、色区和坐标共同判断，不向游戏发送输入。"""

import time
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import ImageChops, ImageStat

from .automatic import matches
from .binview import inventory_page
from .desktop import Player
from .encounter import Loadout, analyze, is_loadout, playing, song_screen
from .model import (
    BOARDS,
    COLORS,
    TASKS,
    cells,
    index,
    read_fog,
    read_progress,
    route,
    skills_ready,
    title,
)
from .recommend import recommend as recommend_mastery
from .stock import read_stock
from .vision import color


@dataclass(frozen=True)
class Pose:
    board: int
    x: float
    y: float
    unit: float


@dataclass
class Frame:
    text: str
    bounds: tuple = ()
    pose: Pose | None = None
    key: str = ""
    plan: tuple = ()
    card: object = None
    progress: frozenset | None = None
    scene: str = "拼豆"
    loadout: Loadout | None = None
    detail: object = None
    auto_key: str = ""
    draft: bool = False


def reference_frame(frame, key, done, fog, *, auto_key=""):
    """在同一张已定位的棋盘上切换参考方案。前置不足时保留卡名与位置供换项。"""
    i = frame.pose.board
    if index(key) != i:
        raise ValueError("精通与当前卡牌不符")
    plan = tuple(TASKS[key]["plan"])
    issue = ""
    if key not in done:
        if fog is not None:
            if i not in fog:
                issue = "暂时读不到探索进度"
            else:
                missing = {p for m in plan for p in cells(m)} & fog[i]
                if missing:
                    issue = f"还需探索 {len(missing)} 个落子格"
        if not issue and not skills_ready(key, done):
            issue = "还缺前置技能"
    tag = "已完成 · 练习" if key in done else "精通引导"
    return replace(
        frame,
        text=(title(key) + "，" + issue if issue else tag + "   " + title(key)),
        key=key,
        plan=() if issue else plan,
        auto_key=auto_key,
        draft=False,
    )


def candidates(im):
    # 简体中文标题每字约 13.3 像素。只用来缩小范围，绝不作为唯一依据。
    xs = np.nonzero(np.asarray(im.crop((40, 92, 226, 111))).max(axis=2) > 135)[1]
    hue = color(im.getpixel((36, 77)), 18)
    # 置顶精通时左上卡名会被挑战面板覆盖。仅在检测到延伸的蓝色标题栏时
    # 放宽到同色配方，仍须逐格匹配棋盘。
    r, g, b = im.getpixel((240, 107))
    if 24 < r < 65 and 14 < g - r < 43 and 8 < b - g < 32:
        return [i for i, board in enumerate(BOARDS) if board["color"] == hue]
    if len(xs) < 14 or not 1 <= xs.min() <= 9:
        return []
    return [
        i
        for i, b in enumerate(BOARDS)
        if b["color"] == hue and abs(xs.max() - 2 - len(b["name"]) * 13.3) < 5
    ]


@lru_cache(96)
def layout(i, hidden=frozenset()):
    points = [
        (x, -(y + x / 2) * 2 / 3**0.5, COLORS.index(c) + 1 if c else 0)
        for x, y, c in BOARDS[i]["map"]
        if (x, y) not in hidden
    ]
    x, y, c = np.array(points, dtype=np.float32).T
    return x, y, c.astype(np.uint8)


def classified(im):
    # 在缩小的画面上滤掉网格、文字和高光，保留五种区域的色相。
    rgb = np.asarray(im.resize((640, 360)), dtype=np.float32)
    r, g, b = rgb.transpose(2, 0, 1)
    valid = rgb.max(2) - rgb.min(2) >= 29
    ids = np.select(
        [
            r > np.maximum(g * 1.28, b * 1.12),
            np.minimum(r, g) > b * 1.35,
            (g >= b * 0.96) & (g > r * 1.55),
            (b > g) & (g > r * 1.45),
            (b > g * 1.18) & (r > g * 1.08),
        ],
        [1, 2, 3, 4, 5],
        0,
    ).astype(np.uint8)
    ids[~valid] = 0
    return ids


def fit(ids, i, poses, quick=False, fixed=False, hidden=frozenset(), *, cropped=False):
    # 评价可见范围内的多处色块，同时惩罚把空白格误对到其他颜色的情况。
    q, r, c = layout(i, hidden)
    if quick:
        keep = np.where(c != 0)[0]
        keep = keep[np.linspace(0, len(keep) - 1, min(len(keep), 24), dtype=int)]
        q, r, c = q[keep], r[keep], c[keep]
    x, y, u = np.asarray(poses, dtype=np.float32).T[:, :, None]
    a = (x + u * q) * 0.5
    b = (y + u * r) * 0.5
    visible = (a >= 118) & (a < 533) & (b > 29) & (b < 279)
    count = np.sum(visible & (c > 0), 1)
    hits = 0
    offsets = (
        [(0, 0)]
        if quick
        else [(0, 0), (0.15, 0.15), (-0.15, 0.15), (0.15, -0.15), (-0.15, -0.15)]
    )
    for dx, dy in offsets:
        kinds = ids[
            np.clip((b + dy * u).astype(int), 0, 359),
            np.clip((a + dx * u).astype(int), 0, 639),
        ]
        hits += np.sum(visible * (kinds == c) * np.where(c == 0, 0.32, 1.0), 1)
    score = (
        hits
        / len(offsets)
        / np.maximum(1, count + 0.32 * np.sum(visible & (c == 0), 1))
    )
    # 某些长图会移出画面大半。只有已知的配方中心允许少量但精确的可见色格。
    minimum = max(6, np.count_nonzero(c) * 0.30)
    if cropped:
        minimum = 6
    elif fixed:
        minimum = min(minimum, 10)
    score[count < minimum] = 0
    return score


def grid(xs, ys, us):
    return (
        np.array(np.meshgrid(xs, ys, us, indexing="ij"), dtype=np.float32)
        .reshape(3, -1)
        .T
    )


def _locate_cropped(ids, i, anchors, hidden):
    # 超长图在初始位置可能只露出一小角。先确认卡名和两侧颜色，
    # 再在初始中心及各精通中心附近按最小格距找至少六个可见色格。
    coarse = np.concatenate(
        [
            grid(x + np.arange(-120, 121, 8), y + np.arange(-96, 97, 8), [19.2])
            for x, y, _ in anchors
        ]
    )
    score = fit(ids, i, coarse, hidden=hidden, cropped=True)
    if score.max() < 0.65:
        return None
    local = np.concatenate(
        [
            grid(x + np.arange(-5, 6, 2), y + np.arange(-5, 6, 2), [19.2])
            for x, y, _ in coarse[score.argsort()[-8:]]
        ]
    )
    scores = fit(ids, i, local, hidden=hidden, cropped=True)
    j = int(scores.argmax())
    if scores[j] < 0.87:
        return None
    # 近似重复图案不能仅按其中一个局部定位。
    far = np.max(abs(coarse[:, :2] - local[j, :2]), axis=1) >= 14
    if np.any(score[far] >= scores[j] - 0.06):
        return None
    return Pose(i, *map(float, local[j]))


def locate(im, previous=None, fog=None):
    possible = candidates(im)
    if not possible:
        return None
    ids = classified(im)
    if previous and previous.board in possible:
        possible.sort(key=lambda i: i != previous.board)
    best = None
    for i in possible:
        if fog is not None and i not in fog:
            continue
        hidden = frozenset(fog[i]) if fog else frozenset()
        if hidden:
            from .identity import matches_identity

            if matches_identity(im, i, hidden):
                return Pose(i, 640, 360, 19.2)
            if (
                sum(bool(c) and (q, r) not in hidden for q, r, c in BOARDS[i]["map"])
                < 6
            ):
                continue
        prior = previous if previous and previous.board == i else None
        center = [640, 360]
        anchors = [[640, 360, 19.2]]
        for key, t in TASKS.items():
            if index(key) == i and [*t["center"], 19.2] not in anchors:
                anchors.append([*t["center"], 19.2])
        if prior:
            anchors.insert(0, [prior.x, prior.y, prior.unit])
        choices = np.asarray(anchors, dtype=np.float32)
        scores = fit(ids, i, choices, fixed=True, hidden=hidden)
        j = int(scores.argmax())
        if scores[j] > 0.67:
            return Pose(i, *map(float, choices[j]))
        # 目标中心在画面下方很远时，普通全图搜索要求的三成色格可能完全不可见。
        if any(y > 720 for _, y, _ in anchors):
            from .identity import label_distance

            d = label_distance(im, i)
            if d is not None and d <= 18:
                cropped = _locate_cropped(ids, i, anchors, hidden)
                if cropped:
                    return cropped
        poses = [choices, grid([center[0]], [center[1]], np.arange(19.2, 82, 0.65))]
        if prior:
            poses.append(
                grid(
                    np.arange(prior.x - 85, prior.x + 86, 7),
                    np.arange(prior.y - 85, prior.y + 86, 7),
                    [prior.unit],
                )
            )
        coarse = np.concatenate(poses)
        sc = fit(ids, i, coarse, hidden=hidden)
        if sc.max() < 0.78:
            # 缩放或平移后重定位。先抽样少数格子筛选，再精查得分最高的位置。
            for unit in (19.2, 24, 30, 36, 42, 48, 54, 60, 66, 72, 78):
                p = grid(
                    np.arange(390, 891, unit * 0.4),
                    np.arange(112, 610, unit * 0.4),
                    [unit],
                )
                s = fit(ids, i, p, True, hidden=hidden)
                poses.append(p[s.argsort()[-3:]])
            coarse = np.concatenate(poses)
            sc = fit(ids, i, coarse, hidden=hidden)
        for j in sc.argsort()[-3:]:
            x, y, u = coarse[j]
            local = grid(
                x + np.arange(-6, 7, 3),
                y + np.arange(-6, 7, 3),
                u + np.arange(-2.4, 2.41, 0.4),
            )
            score = fit(ids, i, local, hidden=hidden)
            # 多个中心都命中同一色块时，优先保留原中心，避免标记左右抖动。
            distance = np.linalg.norm(local[:, :2] - coarse[j, :2], axis=1)
            a = int((score - distance * 0.001 - abs(local[:, 2] - u) * 0.0003).argmax())
            weight = score[a] - (0.08 if local[a, 2] > 55 else 0)
            if best is None or weight > best[0]:
                best = (weight, Pose(i, *map(float, local[a])))
    return best[1] if best and best[0] >= 0.73 else None


class Tracker:
    def __init__(self, key, plan, follow, done, file):
        self.key = key
        self.plan = tuple(plan)
        self.follow = follow
        self.done = set(done)
        self.file = Path(file) if file else None
        self.counts = None
        self.stamp = None
        self.fog = None
        self.previous = None
        self.portrait = None
        self.last = None
        self.update_route()

    def update_route(self):
        self.order = list(route(self.done))
        self.by_board = {}
        self.advice = recommend_mastery(self.done, self.fog, self.counts)
        self.recommended = self.advice.key

    def refresh(self):
        if self.file:
            try:
                stamp = self.file.stat().st_mtime_ns
                if stamp != self.stamp:
                    self.done, self.fog = read_progress(self.file), read_fog(self.file)
                    self.previous = self.last = None
                    try:
                        self.counts = read_stock(self.file).counts
                    except (OSError, ValueError):
                        self.counts = None
                    self.stamp = stamp
                    self.update_route()
            except (ValueError, OSError):
                pass

    def inspect(self, im, bounds, source=None):
        self.refresh()
        if not matches(im, "棋盘"):
            self.previous = self.last = None
            if inventory_page(im):
                return Frame("粒子库存", bounds, scene="粒子")
            if matches(im, "配方") or matches(im, "大卡片"):
                key = self.recommended if self.follow else self.key
                return Frame(
                    "建议挑战   " + title(key)
                    if key
                    else self.advice.reason + "，" + self.advice.action,
                    bounds,
                    scene="配方",
                    key="" if self.follow else (key or ""),
                )
            if is_loadout(im):
                v = analyze(source if source is not None else im, im)
                return Frame(
                    "已读取双方攻防" if v else "等四个攻防总数清晰后自动重读",
                    bounds,
                    scene="配卡",
                    loadout=v,
                )
            song = song_screen(im, source)
            if song:
                return Frame(
                    "  ·  ".join(song),
                    bounds,
                    scene="选曲",
                    detail=(
                        im.crop((502, 394, 775, 441)),
                        im.crop((454, 621, 602, 659)),
                    ),
                )
            if playing(im):
                return Frame("演奏中", bounds, scene="演奏")
            return Frame("游戏已连接", bounds, scene="游戏")
        sample = im.crop((239, 68, 1066, 551)).resize((116, 68))
        if (
            self.last is not None
            and self.previous
            and self.previous.board in candidates(im)
            and ImageStat.Stat(ImageChops.difference(self.last, sample)).mean[0] < 0.45
        ):
            pose = self.previous
        else:
            pose = locate(im, self.previous, self.fog)
            self.last = sample
        if not pose:
            self.previous = None
            return Frame("正在定位棋盘，请收起弹窗或将棋盘移回中央、缩小一档", bounds)
        self.previous = pose
        i = pose.board
        k = self.key
        if self.follow:
            if i not in self.by_board:
                self.by_board[i] = recommend_mastery(
                    self.done, self.fog, self.counts, i
                )
            local = self.by_board[i].key
            pending = [a for a in self.order if index(a) == i]
            if local and index(local) == i:
                pending = [local]
            k = (
                pending[0]
                if pending
                else self.key
                if index(self.key) == i
                else f"{i}.1"
            )
        if index(k) != i:
            return Frame(
                "当前为「"
                + BOARDS[i]["name"]
                + "」，请打开「"
                + BOARDS[index(k)]["name"]
                + "」",
                bounds,
                pose,
            )
        card = None
        if self.portrait != i:
            # 用同一帧原始像素显示卡面，识别仍使用统一分辨率。
            raw = source if source is not None else im
            sx, sy = raw.width / 1280, raw.height / 720
            box = (round(1091 * sx), round(109 * sy), round(1256 * sx), round(377 * sy))
            card = raw.crop(box).convert("RGB")
            self.portrait = i
        frame = Frame("", bounds, pose, k, card=card)
        if self.follow:
            return reference_frame(frame, k, self.done, self.fog)
        if not self.plan:
            frame.text = "锁定的工坊草稿为空。请先在工坊放置粒子，或切回精通参考摆法。"
            return frame
        tag = "已完成 · 练习" if k in self.done else "精通引导"
        frame.text = tag + "   " + title(k)
        frame.plan = self.plan
        return frame


def watch(stop, tracker, send, connect=Player):
    """被动跟随。如失焦、窗口重建或帧暂不可用，保留会话等下一帧。"""
    previous = None
    last_sent = 0
    last_done = None
    if isinstance(tracker, Tracker):
        tracker.refresh()
    while not stop.is_set():
        try:
            p = connect(stop, lambda text: None)
            im, source = p.capture_pair()
            frame = tracker.inspect(im, p.bounds, source)
            del im, source
            p.guard()
        except (OSError, ValueError) as ex:
            tracker.portrait = None
            frame = Frame(
                "等待游戏进入前台" if isinstance(ex, InterruptedError) else str(ex)
            )
        if stop.is_set():
            break
        if last_done != tracker.done:
            last_done = frozenset(tracker.done)
            frame.progress = last_done
        state = (
            frame.text,
            frame.bounds,
            frame.pose,
            frame.key,
            last_done,
            frame.scene,
            frame.loadout,
        )
        if (
            previous != state
            or frame.card is not None
            or time.monotonic() - last_sent > 1.5
        ):
            send(frame)
            last_sent = time.monotonic()
            previous = state
        stop.wait(0.24 if frame.bounds and frame.scene in ("拼豆", "配卡") else 0.52)
