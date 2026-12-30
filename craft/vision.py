"""16:9，所有位置基于 1280 × 720 客户区。只分析内存中的图像。"""

from collections import Counter
from functools import lru_cache

from PIL import Image, ImageDraw

from .model import BOARDS, SHAPES, project


def color(rgb, threshold=28):
    r, g, b = rgb
    if max(rgb) - min(rgb) < threshold:
        return ""
    if r > g * 1.28 and r > b * 1.12:
        return "r"
    if b > g * 1.38 and r > g * 1.28:
        return "p"
    if min(r, g) > b * 1.35:
        return "y"
    if g > b * (0.86 if threshold == 18 else 1.12) and g > r * 1.55:
        return "g"
    if b > g > r * 1.45:
        return "b"
    return ""


@lru_cache(None)
def colored_points(i):
    return frozenset((q, r, c) for q, r, c in BOARDS[i]["map"] if c)


def visible_cells(i, center, hidden=(), *, identified=False):
    visible = []
    masked = 0
    known = set()
    for q, r, hue in BOARDS[i]["map"]:
        if not hue:
            continue
        x, y = project(q, r, center=center)
        if not (236 < x < 1066 and 50 < y < 554):
            continue
        if (q, r) in hidden:
            masked += 1
        else:
            visible.append(((x, y), hue))
            known.add((q, r, hue))
    # 有迷雾时只核对存档确认已开放的格子，同时要求足够多的色块作为依据。
    if masked and not identified:
        if len(visible) < max(16, masked):
            return []
        # 若其他卡也能对上六成已知色格，宁可跳过，避免把相似的局部当成目标。
        if any(
            len(known & colored_points(j)) >= 0.6 * len(known)
            for j in range(len(BOARDS))
            if j != i
        ):
            return []
    return visible


def board_score(im, i, center, hidden=(), *, identified=False):
    colors = visible_cells(i, center, hidden, identified=identified)
    px = im.load()
    good = 0
    n = len(colors)
    for (x, y), c in colors:
        good += (
            sum(
                color(px[x + u, y + v], 18) == c
                for u, v in [(4, 4), (-4, 4), (4, -4), (-4, -4), (0, 0)]
            )
            >= 2
        )
    return good / max(n, 1) if n >= 6 else 0


def check_board(im, i, center, hidden=(), *, identified=False):
    if im.size != (1280, 720):
        raise ValueError("画面尺寸错误")
    if board_score(im, i, center, hidden, identified=identified) < 0.75:
        raise ValueError("棋盘与方案不符。检查卡名、缩放、位置及探索状态。")
    # 亮度检查可在误入预览、对话框和已有粒子时阻止继续。
    if max(im.crop((260, 14, 309, 42)).convert("L").get_flattened_data()) < 156:
        raise ValueError("请切换到制成面板并关闭弹窗")
    if (
        sum(
            v > 117
            for v in im.crop((170, 349, 201, 362)).convert("L").get_flattened_data()
        )
        > 2
    ):
        raise ValueError("请清空棋盘、关闭浮层后重试")


# 图标外接矩形的测量值。轮廓从粒子坐标计算，无需截图模板。
SIZES = [
    (11, 10),
    (18, 14),
    (18, 22),
    (24, 20),
    (20, 22),
    (20, 26),
    (32, 8),
    (25, 22),
    (11, 10),
    (18, 14),
    (17, 18),
    (17, 16),
    (22, 18),
    (22, 26),
    (6, 30),
    (25, 22),
    (11, 10),
    (9, 18),
    (25, 14),
    (15, 19),
    (13, 28),
    (13, 24),
    (35, 22),
    (20, 22),
    (11, 10),
    (9, 18),
    (22, 11),
    (20, 14),
    (20, 18),
    (27, 20),
    (32, 9),
    (17, 18),
    (11, 10),
    (17, 12),
    (9, 26),
    (21, 24),
    (31, 16),
    (31, 16),
    (35, 22),
    (20, 31),
]


@lru_cache(None)
def template(k):
    im = Image.new("L", (300, 300))
    pen = ImageDraw.Draw(im)
    for q, r in SHAPES[k]:
        x, y = project(q, r, 20, (150, 150))
        pen.ellipse((x - 11, y - 11, x + 11, y + 11), fill=255)
    return mask(im)


def mask(image):
    im = image.crop(image.getbbox()).resize((18, 18))
    return {j for j, v in enumerate(im.get_flattened_data()) if v > 115}


def slot(im, x, y=682):
    patch = im.crop((x - 27, y - 15, x + 28, y + 16))
    codes = [color(p, 65) if max(p) > 92 else "" for p in patch.get_flattened_data()]
    count = Counter(codes)
    count.pop("", None)
    if not count or max(count.values()) < 25:
        return None
    c = count.most_common(1)[0][0]
    bw = Image.new("L", patch.size)
    bw.putdata([255 if a == c else 0 for a in codes])
    left, top, right, bottom = bw.getbbox()
    actual = mask(bw)

    def score(j):
        w, h = SIZES["rygbp".index(c) * 8 + j - 1]
        other = template(c + str(j))
        return (abs(right - left - w) + abs(bottom - top - h)) / 15 + len(
            actual ^ other
        ) / len(actual | other)

    best = min(range(1, 9), key=score)
    return c + str(best) if score(best) < 0.75 else None


def page(im):
    return [slot(im, 135 + 70 * j) for j in range(15)]
