"""中文选曲页的回想标题识别。使用系统字体作本机匹配，不保存游戏图片。"""

from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .model import NAMES

# 游戏回想掉落池，按颜色和对应的档位列出。档位 1 / 2 / 3 对应 1–3 / 4–6 / 7–8 号。
# 对照 https://infalsuswiki.org/wiki/回想
POOLS = {
    "第二步": (1, 133, "r12 p1"),
    "死与夏": (1, 133, "y1 g1 b1"),
    "返校": (1, 133, "y2 g2 b2"),
    "欠缺热情的漫步": (1, 177, "r12 b12"),
    "头顶的大海": (1, 177, "y12 p12"),
    "“过去”的朋友": (2, 177, "b12"),
    "一起玩": (2, 177, "y12"),
    "隐藏的另一只手": (2, 205, "p12"),
    "决裂": (2, 205, "g12"),
    "宛若镜像的愤怒": (2, 237, "r12"),
    "后悔与重逢": (2, 237, "y2 g2 b2"),
    "昏暗天穹": (2, 287, "r1 g1 b1"),
    "内心的光芒": (2, 348, "y1 p12"),
    "遭到毁坏的日常": (2, 383, "r2 g2"),
    "白银的牵绊": (3, 464, "r12 p12"),
    "慢下脚步": (3, 464, "y12 b12"),
    "危险的赌注": (3, 464, "g12"),
    "轻描淡写的操弄": (3, 562, "g123"),
    "牵制": (3, 562, "b123"),
    "宿命与恐惧": (3, 562, "y123"),
    "高亢鼓噪的心": (3, 562, "p123"),
    "受众神玩弄的男人": (3, 562, "r123"),
    "追忆：逝去的昔日": (4, 681, "p123"),
    "在他城的街道上": (4, 681, "r123 y123"),
    "追忆：天穹下的二人": (4, 681, "g123 b123"),
    "邂逅与分裂": (4, 825, "r123 b123"),
    "寒风刺骨的威利基亚": (4, 825, "y123 g123 p123"),
    "无名之女": (4, 999, "r123 b123"),
    "断绝": (4, 999, "y123 g123 p123"),
    "追忆：神明的手掌心": (4, 999, "r1 y1 g1 b1 p1"),
    "无常的风暴": (4, 999, "r1 y1 g1 b1 p1"),
}
SHAPES = {"1": "123", "2": "456", "12": "123456", "123": "12345678"}


def gives(name, key):
    return any(
        key[0] == group[0] and key[1] in SHAPES[group[1:]]
        for group in POOLS[name][2].split()
    )


def sources(key):
    """按回想表的章节顺序列出可掉落该形状的回想及效能上限。"""
    return tuple(
        (chapter, name, cap)
        for name, (chapter, cap, _) in POOLS.items()
        if gives(name, key)
    )


def drops(name):
    _, cap, kinds = POOLS[name]
    by_range = {}
    for group in kinds.split():
        by_range.setdefault(SHAPES[group[1:]], []).append(NAMES[group[0]])
    line = "，".join(
        f"{'、'.join(colors)} {nums[0]}–{nums[-1]} 号"
        for nums, colors in by_range.items()
    )
    return f"{line}   ·   效能 1–{cap}"


def normalize(text):
    patch = np.asarray(text.resize((112, 9), Image.Resampling.BILINEAR), dtype=float)
    patch -= patch.mean()
    return patch / max(1, np.linalg.norm(patch))


@lru_cache(maxsize=1)
def titles():
    try:
        font = ImageFont.truetype("msyhbd.ttc", 36)
    except OSError:
        return {}
    refs = {}
    for name in POOLS:
        im = Image.new("L", (390, 64))
        ImageDraw.Draw(im).text((0, 0), name, 255, font)
        refs[name] = normalize(im.crop(im.getbbox()))
    return refs


def match_recall(raw):
    area = raw.crop(
        tuple(
            round(n * s)
            for n, s in zip(
                (943, 1280, 1183, 1311), [raw.width / 2560, raw.height / 1440] * 2
            )
        )
    ).convert("L")
    ink = area.point(lambda v: max(0, min(255, (v - 105) * 2)))
    bbox = ink.getbbox()
    if (
        not bbox
        or bbox[2] - bbox[0] < area.height
        or bbox[3] - bbox[1] < area.height * 0.5
    ):
        return ""
    template = normalize(ink.crop(bbox))
    length = (bbox[2] - bbox[0]) / area.width * 10
    ranked = sorted(
        (
            (float((ref * template).sum()), name)
            for name, ref in titles().items()
            if abs(len(name) - length) < 1.1
        ),
        reverse=True,
    )
    if (
        ranked
        and ranked[0][0] > 0.48
        and (len(ranked) == 1 or ranked[0][0] - ranked[1][0] > 0.1)
    ):
        return ranked[0][1]
    return ""
