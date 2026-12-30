"""识别当前装备配置的四项合计，计算遭遇要求。只使用画面，不上传。"""

import math
from dataclasses import dataclass

import numpy as np
from PIL import Image

from .recall import match_recall


@dataclass(frozen=True)
class Loadout:
    attack: int
    defense: int
    enemy_attack: int
    enemy_defense: int
    mode: str = "CONNECT"
    song: str = ""
    notes: int = 0
    slots: tuple = ()


@dataclass(frozen=True)
class Forecast:
    result: str
    score: int
    misses: int
    limit: int
    notes: int
    output: float
    survival: float


def forecast(v, near_pct=0):
    """保守基线不依赖暴击。生存使用严格大于零，伤害允许刚好击倒。"""
    a, h, b, d = v.attack, v.defense, v.enemy_attack, v.enemy_defense
    if min(a, h, b, d) <= 0 or not 0 <= near_pct <= 100 or v.notes < 0:
        raise ValueError("攻防数值异常")
    n = v.notes or 10000
    near = math.ceil(n * near_pct / 100)
    limit = (n * (h - b) - 1) // (4 * b)
    limit = min(n - near, limit)
    damage = (2 * a * n - 2 * d * n - a * near) // (2 * a)
    misses = min(limit, damage)
    # 这是基础分（忽略 Shiny 额外加分）对应的输出要求。生存另列。
    score = (d * 100_000_000 + a - 1) // a
    if h <= b:
        result = "生存不足，优先加防"
    elif 9 * a < 5 * d:
        result = "输出不足，优先加攻"
    elif d > a:
        result = "需要共鸣或增伤"
    elif misses < 0:
        result = "需要减少 NEAR 或靠共鸣"
    elif misses * 5 >= n:
        result = "预计能过，余量充足"
    elif misses * 20 >= n:
        result = "预计能过，注意失误"
    else:
        result = "容错很低，建议换卡"
    return Forecast(result, score, misses, limit, n, d / a, (h - b) / (4 * b))


@dataclass(frozen=True)
class Advice:
    title: str
    attack: str
    defense: str
    action: str
    target_attack: int
    target_defense: int


def advice(v, near_pct=0, break_pct=10):
    """以能承受的漏键数量判断余量。换卡目标按可调整的漏键比例计算。"""
    z = forecast(v, near_pct)
    n = z.notes
    near = math.ceil(n * near_pct / 100)
    miss = math.ceil(n * break_pct / 100)
    if miss < 0 or miss + near > n or miss == n:
        raise ValueError("预计漏键比例过高")
    needed = 2 * n - near - 2 * miss
    attack = (2 * v.enemy_defense * n + needed - 1) // needed
    defense = (v.enemy_attack * (n + 4 * miss)) // n + 1
    strike = (2 * n * (v.attack - v.enemy_defense) - near * v.attack) // (2 * v.attack)

    def grade(margin):
        if margin < 0:
            return "不足"
        if margin * 20 < n:
            return "偏低"
        return "充足" if margin * 5 >= n else "够用"

    if z.limit < 0 and strike < 0:
        title, action = "攻防都需要加强", "先换防御高的卡，再补攻击。"
    elif z.limit < 0:
        title, action = "可能撑不到最后", "先换防御高的卡，减少掉血。"
    elif strike < 0:
        title, action = "可能打不倒对手", "优先加攻击，或靠共鸣补伤害。"
    elif z.misses * 20 < n:
        stat = "防御" if z.limit <= strike else "攻击"
        title, action = "能赢，但容易翻车", f"建议换一张{stat}更高的卡。"
    elif z.misses * 5 < n:
        title, action = "预计能赢", "可保留当前配卡。"
    else:
        title, action = "预计轻松获胜", "不用换卡。"
    return Advice(title, grade(strike), grade(z.limit), action, attack, defense)


def battle_lines(v, near_pct=0):
    """两项条件要同时达到。基础分只决定伤害，能否存活还要看 BREAK。"""
    z = forecast(v, near_pct)
    if z.misses >= 0:
        result = "预计能赢" if z.misses * 20 >= z.notes else "能赢，容错低"
        limit = (
            f"BREAK ≤ {z.misses:,} 个 / 共 {z.notes:,} 个音符"
            if v.notes
            else f"BREAK 占比 ≤ {z.misses / 100:.2f}%"
        )
    else:
        result = "预计打不过"
        if z.limit < 0:
            limit = f"零 BREAK 仍差 {v.enemy_attack + 1 - v.defense:,} 防御"
        else:
            limit = (
                f"零 BREAK 时至少要 {z.score:,} 基础分"
                if z.output <= 1
                else "满分仍需技能或共鸣补伤害"
            )
    if z.output > 1:
        score = f"满分还差 {v.enemy_defense - v.attack:,} 攻击"
        if z.limit >= 0:
            limit = (
                f"仅看生存，BREAK ≤ {z.limit:,} 个"
                if v.notes
                else f"仅看生存，BREAK 占比 ≤ {z.limit / 100:.2f}%"
            )
    elif z.misses < 0 and z.limit >= 0:
        score = f"{near_pct}% NEAR 最多得 {100_000_000 - math.ceil(50_000_000 * math.ceil(z.notes * near_pct / 100) / z.notes):,} 分"
    else:
        score = f"击败对手需基础分 ≥ {z.score:,}"
    return result, score, limit


def recommend(v, a):
    """只按本次识别的在场卡给换位建议，不假定玩家持有某张卡。"""
    lack_atk = max(0, a.target_attack - v.attack)
    lack_def = max(0, a.target_defense - v.defense)
    if not (lack_atk or lack_def):
        return "保留这套配卡"
    if lack_atk and lack_def:
        return "先补防御，再补攻击。优先换攻防都低的卡。"
    stat, idx = ("攻击", 0) if lack_atk else ("防御", 1)
    if len(v.slots) != 5:
        return f"换上{stat}更高的卡，留意另一项别掉太多。"
    slot = min(range(5), key=lambda i: (v.slots[i][idx], sum(v.slots[i])))
    return f"从左数第 {slot + 1} 张{stat}最低，先试换一张{stat}更高的卡。"


# 手写 6×7 字形，避免依赖外部 OCR。先忽略千分位，再检查笔画和宽高。
GLYPHS = {
    0: [".####.", "#....#", "#....#", "#....#", "#....#", "#....#", ".####."],
    1: [".#####", "##..##", "....##", "....##", "....##", "....##", "....##"],
    2: [".####.", "#....#", "....##", "..###.", ".##...", "##....", "######"],
    3: [".####.", "#....#", "....##", "..###.", ".....#", "#....#", ".####."],
    4: ["...##.", "..###.", "..#.#.", ".#..#.", "##.##.", "######", "....#."],
    5: ["######", "#.....", "#####.", "....##", ".....#", "#....#", ".####."],
    6: [".####.", "#....#", "#.###.", "##..##", "#....#", "#....#", ".####."],
    7: ["######", "....##", "....#.", "...#..", "..##..", "..#...", "..#..."],
    8: [".####.", "#....#", "#....#", ".####.", "#....#", "#....#", ".####."],
    9: [".####.", "#....#", "#....#", "#...##", ".#####", "#....#", ".####."],
}
PATTERNS = np.array(
    [[[cell == "#" for cell in row] for row in shape] for shape in GLYPHS.values()]
)


def digit(block):
    h, w = block.shape
    if not 0.21 < w / h < 1.05:
        return None
    if w / h < 0.52:
        return 1 if block[:, w // 2 :].mean() > 0.29 else None
    # 用格内墨量而不是单点，适配不同 DPI。
    density = (
        np.asarray(
            Image.fromarray(block.astype("uint8") * 255).resize(
                (6, 7), Image.Resampling.BOX
            )
        )
        / 255
    )
    diff = np.mean((np.clip(density * 1.7, 0, 1) - PATTERNS) ** 2, axis=(1, 2))
    best = int(diff.argmin())
    if diff[best] > 0.19 or best == 1:
        return None
    # 0/6/8/9 都是封闭轮廓，区分腰线及两侧笔画。
    if best in (0, 6, 8, 9):
        waist = block[int(h * 0.36) : int(h * 0.64), int(w * 0.28) : int(w * 0.72)]
        if waist.mean(axis=1).max() < 0.45:
            return 0
        left = block[round(h * 0.63) : round(h * 0.73), : int(w * 0.3)].mean()
        right = block[round(h * 0.27) : round(h * 0.37), int(w * 0.7) :].mean()
        if min(left, right) > 0.23:
            return 8
        return 6 if left > right else 9
    return best


def read_number(raw, box):
    w, h = raw.size
    bounds = [round(v * s) for v, s in zip(box, [w / 2560, h / 1440] * 2)]
    area = np.asarray(raw.crop(bounds).convert("RGB"))
    votes = []
    for threshold in [148, 174, 128]:
        mask = (area[:, :, 1] >= threshold) & (area[:, :, 2] >= threshold)
        # 逗号的下沿不能粘到下一位数字。
        cols = mask[: round(0.85 * len(mask))].any(axis=0)
        spans = np.where(np.diff(np.r_[0, cols, 0]))[0].reshape(-1, 2)
        digits = []
        for x, z in spans:
            part = mask[:, x:z]
            rows = np.where(part.any(axis=1))[0]
            if not len(rows) or len(rows) < len(mask) * 0.34:
                continue
            sub = part[rows[0] : rows[-1] + 1]
            if len(sub) < len(mask) * 0.66:
                break
            number = digit(sub)
            if number is None:
                break
            digits.append(str(number))
        else:
            if 2 <= len(digits) <= 7 and digits[0] != "0":
                votes.append(int("".join(digits)))
    return next((value for value in votes if votes.count(value) >= 2), None)


def distance(im, box, size, ref):
    small = im.crop(box).convert("L").resize(size)
    return np.abs(
        np.frombuffer(small.tobytes(), dtype=np.uint8).astype(float)
        - np.frombuffer(bytes.fromhex(ref), dtype=np.uint8)
    ).mean()


# 低分辨率色块仅用于区分同曲各难度，不包含可显示的曲绘。
def sin_utopia(cover):
    values = np.asarray(cover.resize((4, 4)), dtype=float).reshape(-1, 3)
    ref = np.array(
        [
            (46, 99, 162),
            (156, 170, 211),
            (179, 188, 224),
            (135, 170, 206),
            (89, 99, 131),
            (158, 147, 157),
            (128, 156, 181),
            (76, 97, 114),
            (146, 56, 54),
            (147, 104, 106),
            (46, 55, 67),
            (12, 53, 100),
            (120, 84, 81),
            (106, 88, 85),
            (59, 85, 120),
            (8, 85, 120),
        ]
    )
    return np.abs(values - ref).mean() < 14


def playing(im):
    # 顶部 SCORE 字样及两侧的阶段栏。演奏时临时收起，离开后恢复原状态。
    if (
        distance(
            im,
            (16, 13, 65, 25),
            (10, 3),
            "11191c201e1c1d0c0b0d1144483c50604e0c0b0d1129302d2f292c0d0b0d",
        )
        > 13
    ):
        return False
    left, right = (np.asarray(im.crop((x, 106, x + 27, 113))) for x in (4, 1249))
    return bool(
        left[:, :, 2].mean() > left[:, :, 0].mean() + 8
        and right[:, :, 0].mean() > right[:, :, 1].mean() + 12
    )


def song_screen(im, source=None):
    if (
        distance(
            im,
            (54, 15, 158, 33),
            (20, 4),
            "2292431854891f201f20200d09090c0c0d110f121a88881d9b761d1e1a1e150b090b343a324434471c41ba79b73321221c1d0d0a090c3c413948364822226b71611f242422150a09090a1b1f1816111f",
        )
        > 11
    ):
        return None
    if np.asarray(im.crop((1058, 498, 1150, 523)))[:, :, 1].mean() < 138:
        return None
    cover = im.crop((500, 108, 780, 388))
    active = [
        np.asarray(im.crop((x - 27, 165, x + 27, 178)))[:, :, 1].mean()
        for x in (913, 983, 1053, 1124)
    ]
    diff = int(np.argmax(active))
    difficulty = ("MIN", "EVO", "ULT", "FBD")[diff] if max(active) > 72 else ""
    song = (
        ("Sin Utopia " + difficulty) if sin_utopia(cover) else "当前曲目  " + difficulty
    )
    return song, match_recall(source if source is not None else im) or "当前回想"


def is_loadout(im):
    # 装备页顶部模式名及底部难度倍率框。双重判定，分数页不参与识别。
    tag = im.crop((54, 15, 158, 33))
    bright = (np.asarray(tag)[:, :, 1] > 138).mean()
    center = np.asarray(im.crop((613, 523, 665, 542)), dtype=float).mean(axis=(0, 1))
    return (
        bright > 0.13
        and max(center) - min(center) > 22
        and np.asarray(im.crop((422, 34, 592, 38)))[:, :, 1].mean() > 72
    )


def analyze(raw, im=None):
    if im is None:
        im = raw.convert("RGB").resize((1280, 720), Image.Resampling.BILINEAR)
    if not is_loadout(im):
        return None
    numbers = [
        read_number(raw, box)
        for box in [
            (874, 1039, 1135, 1081),
            (1420, 1039, 1690, 1081),
            (880, 103, 1140, 145),
            (1410, 103, 1680, 145),
        ]
    ]
    if not all(numbers):
        return None
    mode = (
        "CONNECT"
        if distance(
            im,
            (54, 15, 158, 33),
            (20, 4),
            "69a17c72a36f7f427085446e8493658f9b80a490983d6a923795b2908aaf918a9b767c6b4d478e479f3e7599349a9897b29298ad9c707d704f418a3376af7579ad6e70448a754684899c709fa1357230",
        )
        < 24
        else "基础估算"
    )
    song = ""
    notes = 0
    if sin_utopia(im.crop((1173, 9, 1266, 101))):
        song = "Sin Utopia"
        if (
            distance(
                im,
                (1203, 104, 1266, 114),
                (12, 4),
                "898b848283765a46465b3620608a8790816e543f476a351a378a8b998668543f3d6534171b6f727169564d3a31322318",
            )
            < 13
        ):
            song += "  ULT 10"
            notes = 1246
    slots = ()
    if raw.width >= 2400:
        pairs = tuple(
            tuple(
                read_number(raw, (a + round(i * 296.2), 873, b + round(i * 296.2), 892))
                for a, b in ((591, 673), (708, 805))
            )
            for i in range(5)
        )
        if all(all(pair) for pair in pairs) and all(
            0.7 * numbers[j] <= sum(row[j] for row in pairs) <= 1.4 * numbers[j]
            for j in (0, 1)
        ):
            slots = pairs
    return Loadout(*numbers, mode, song, notes, slots)
