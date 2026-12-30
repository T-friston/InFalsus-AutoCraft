"""迷雾棋盘的身份检查。只处理已归一到 1280 × 720 的画面。"""

from functools import lru_cache

import numpy as np
from PIL import ImageStat

from .model import BOARDS, project
from .vision import color, colored_points

# 简体中文卡名按行比较明暗，保留每个标题的 128 位特征，不保存卡面。
# 缺少字形样本的卡必须通过更严格的棋盘核对。
_TITLES = {
    "终焉尽头": 0x27727656E772E666662727326747B325,
    "脱离常轨的自由": 0xD7285729D4A1952DD423D48851C3C0EF,
    "找寻伙伴的温暖目光": 0x227C83F5CBB40A11A1B52274C97500FD,
    "冷酷的督导": 0x0D3F0DB24DB60D376DB30C374D300DB2,
    "凌晨四点": 0x27732773764677657675671726557770,
    "无序的指挥者": 0x4A5A5B5B1A5BCA4B1ADB486B425B63E3,
    "心中的疑虑": 0x49BB4DBB0DB3813F8DB20C32413761FF,
    "新朋友": 0x5BC873CF73C87BCE7BCA73C6739643CB,
    "夏日的最后时光": 0xD1B0D6A8C7AD518B55A9C1E8D5A8D3A1,
    "混浊的大海": 0xF1976D836DB26D136D93E51765036C89,
    "崭新黎明": 0x05676677667767676667666766646463,
    "永恒记录仪": 0x4DB24CB35C166CBC4D3E6D3225334C94,
    "不毛之处": 0x772466660677662F7726DF4403C7037B,
    "机灵的朋友": 0x6DBA4DB7CDB2CD33C9B2CD326D3230B3,
    "非日常服装": 0x4DBF69B341B76DB24DB761B36C974CBB,
    "穿行于城市中": 0xDB28C27BE0CB4B58424360E3C2E8DA68,
    "日常的一丝裂痕": 0x542D7E0F1E2F55AB542F102FDC2FD62F,
    "片刻的安宁": 0x09B209B76D800D3F4DB36FB08F320DFA,
    "褪作黑白": 0x7676266776717E61F067F37162777067,
    "天生的领袖": 0x69BC49B30DB7E1134DB7493F69338C93,
    "必要的武力": 0x4DB24DB20DB3ED30CDB04D30CD3D48B9,
    "羁绊的失落花园": 0xC02FD4ADD7A1D42345A9D83BC4A30627,
    "窥见深渊": 0x6675F477703770676673662764777B04,
    "天穹之下": 0x662767672F72F72267236F4273C29372,
    "天之枷，地之锁": 0xD42B562F1E3FC6235623562B767B1E3F,
    "通往现实之路": 0xC3434ACB4A4BE3437B436353C353498B,
    "重归于好的拥抱": 0xD48DD42BC13F568940EBC12FD168D4BF,
    "新的一天，新的决心": 0xE670E27CE07FEE72E076E27FE27DE07D,
    "本色": 0x183C7E7C387C385E7C7E5E403C42107E,
    "无双": 0x3E7E187E187A7E6A182E3874295E4E5B,
    "自惭形秽": 0x67476667064767460667664F77527326,
    "永远陪在你身旁": 0x5E2B07AB542B562955AF5E2DB4A91AA9,
    "自我的价值": 0x4D976D930DA36D270D87EC132D336CA3,
    "混沌的王座": 0xE5B36DB36D866D176D92ED07E11664B7,
    "追寻飘渺的身影": 0x570B54AB54AAD48B54ED560EC78BC53B,
    "丑陋的告白": 0xEDB24DB20DB56D304D970D30690764B7,
    "痛楚与憎恨": 0x6D336DB2EC3761B3EC1365936C132C92,
    "不屈之力": 0x77206566077767357725FF450FC5077B,
    "英雄": 0x3E6C3E6E3C7E3E7E7A6E7E2E3C7E661E,
    "命令": 0x1C183E3C7E627E5B7E3E7A267E1C4E1C,
    "毕业": 0x6E3C7E1C6C5E7E760E7E7E3C183C187F,
}


# 1080p 原始画面缩小后，少数卡名的细笔画与 1440p 有明显差异。
_SMALL_TITLES = {
    "英雄": 0x6C4C7C7C3C5E7C7E56DC7E5E387CE63E,
    "自惭形秽": 0x47CE66660E4F67460667664EE662E266,
    "混沌的王座": 0xE1824DB6ED86E9174DB6ED07E336E4B7,
    "痛楚与憎恨": 0x4C334DB2CC3769B6EC12E992E8B36CB2,
    "不毛之处": 0xF64266664676662FE62EDE4605C6037B,
    "窥见深渊": 0x6665E647E067E067E667E627E467FB08,
    "天穹之下": 0x66076E664F70F62266236E46E7C09270,
    "无双": 0x7C6E387E18FA7E68386C386C6A5ECE92,
}


def _glyph_distance(value, name):
    d = (value ^ _TITLES[name]).bit_count()
    if name in _SMALL_TITLES:
        d = min(d, (value ^ _SMALL_TITLES[name]).bit_count())
    return d


def _title_distance(im, board):
    name = board["name"]
    strip = np.asarray(im.crop((40, 92, 225, 111))).max(axis=2)
    xs = np.nonzero(strip > 135)[1]
    width = round(len(name) * 40 / 3)
    if len(xs) < 14 or not 1 <= xs.min() <= 9 or abs(xs.max() - 2 - width) > 4:
        return 128
    if name not in _TITLES:
        return None
    glyph = im.crop((43, 96, 43 + width, 108)).convert("L").resize((16, 8))
    a = np.asarray(glyph)
    bits = np.packbits(a > a.mean(axis=1, keepdims=True))
    value = int.from_bytes(bits.tobytes(), "big")
    distance = _glyph_distance(value, name)
    # 同色、同字数的近似标题至少再拉开 4 位，避免图像模糊时两张都能通过。
    for other in BOARDS:
        label = other["name"]
        if (
            other["color"] == board["color"]
            and label != name
            and len(label) == len(name)
            and label in _TITLES
            and _glyph_distance(value, label) < distance + 4
        ):
            return 128
    return distance


def _empty(im):
    # 已使用数右对齐。检查十位留白，避免把 10、20 末尾的 0 当成空盘。
    count = np.asarray(im.crop((176, 332, 192, 341)).convert("L"))
    digit = count[:, 7:]
    # 1080p 缩小后，0 的竖笔可能偏一像素。分别找两侧最亮的整列，
    # 仍要求上下横笔完整、中间三点全暗，避免放过 8 的细横笔。
    sides = digit[3:6].mean(axis=0)
    return (
        np.count_nonzero(count[:, :7] > 117) <= 2
        and digit[1, 3:6].mean() > 110
        and digit[7, 3:6].mean() > 110
        and sides[1:3].max() > 120
        and sides[5:8].max() > 120
        and digit[3:6, 3].mean() < 95
        and digit[3:6, 4].max() < 85
        and np.count_nonzero(
            np.asarray(im.crop((170, 349, 201, 362)).convert("L")) > 117
        )
        <= 2
    )


@lru_cache(None)
def _grid():
    return tuple(
        (q, r, x, y)
        for q in range(-22, 23)
        for r in range(-25, 26)
        for x, y in [project(q, r)]
        if 240 < x < 1060 and 64 < y < 540
    )


def _minimum_zoom(im, center=(640, 360)):
    # 最小缩放的六边形横距为 19.2 px，上下边距中心约 11 px。
    # 检查整屏边线是否在预期位置，避免只见一两个色格时误认放大图。
    gray = np.asarray(im.convert("L")).clip(0, 85)
    _, _, x, y = np.asarray(_grid()).T
    # 只需要网格相位。按两列、一个纵向格距取余，避免平移后采样出界。
    x = np.rint(x + ((center[0] - 640 + 19.2) % 38.4 - 19.2)).astype(int)
    height = 2 * 19.2 / 3**0.5
    y = np.rint(y + ((center[1] - 360 + height / 2) % height - height / 2)).astype(int)

    def band(start, stop):
        dy = np.arange(start, stop)[:, None] * np.array([-1, 1])
        rows = y[:, None, None] + dy.reshape(1, -1, 1)
        cols = x[:, None, None] + np.arange(-3, 4)
        return gray[rows, cols].mean(axis=(1, 2))

    delta = band(9, 12) - band(4, 8)
    return np.median(delta) > 0.4 and delta.clip(-2, 2).mean() > 0.20


_OFFSETS = ((4, 4), (-4, 4), (4, -4), (-4, -4), (0, 0))


def _revealed(im):
    # 从实际显色格反查配方。还在雾里的色格不计为失配。
    px = im.load()
    seen = set()
    for q, r, x, y in _grid():
        samples = [px[x + u, y + v] for u, v in _OFFSETS]
        rgb = tuple(sorted(channel)[2] for channel in zip(*samples))
        if max(rgb) < 40 or max(rgb) - min(rgb) < 29:
            continue
        hue = color(rgb, 18)
        # 光标周围的暗蓝光会覆盖相邻数格。真实蓝格更偏青，扣除共同的
        # 灰色分量后，绿色强度超过蓝色的六成。只对暗蓝色样本做区分。
        red, green, blue = rgb
        if hue == "b" and blue < 120 and green - red <= 0.6 * (blue - red):
            continue
        if hue:
            seen.add((q, r, hue))
    return seen


def label_distance(im, i):
    """核对左上卡名及两侧颜色。被置顶挑战遮住、没有字形样本时不能作为依据。"""
    board = BOARDS[i]
    if color(im.getpixel((36, 77)), 18) != board["color"]:
        return 128
    icon = ImageStat.Stat(im.crop((1091, 125, 1108, 143))).mean
    if (color(icon) or color(icon, 18)) != board["color"]:
        return 128
    return _title_distance(im, board)


def matches_identity(im, i, hidden=None):
    """仅用于查找待探索配方。要求制成页、空棋盘、初始中心、最小缩放。"""
    from .automatic import matches

    if (
        im.size != (1280, 720)
        or im.mode != "RGB"
        or type(i) is not int
        or not 0 <= i < len(BOARDS)
    ):
        return False
    if not matches(im, "棋盘") or not _empty(im):
        return False
    distance = label_distance(im, i)
    if distance is not None and distance > 18:
        # 缩放会改变字形。仅在存档预计可见的色格实际出现时允许小幅文字偏差。
        if distance > 28 or hidden is None:
            return False
        if visible_score(im, i, (640, 360), hidden) < 0.84:
            return False
    if not _minimum_zoom(im):
        return False

    seen = _revealed(im)
    hits = len(seen & colored_points(i))
    if hits < 6:
        # 初始只露出一两格时，必须有明确的卡名字形，且不允许其他颜色冲突。
        return (
            distance is not None and distance <= 15 and hits > 0 and hits == len(seen)
        )
    if hits < 0.85 * len(seen):
        return False
    return all(
        len(seen & colored_points(j)) < 0.7 * hits for j in range(len(BOARDS)) if j != i
    )


# 区域计数可能覆盖中心。用内外两圈采样点区分几像素的平移误差。
_ALIGN_OFFSETS = tuple((x, y) for d in (4, 6) for x in (-d, d) for y in (-d, d))


def visible_score(im, i, center, hidden):
    """已确认身份后用于平移对齐。仅对当前画面内已开放的目标色格评分。"""
    px = im.load()
    hits = count = 0
    for q, r, hue in colored_points(i):
        if (q, r) in hidden:
            continue
        x, y = project(q, r, center=center)
        if 236 < x < 1066 and 50 < y < 554:
            count += len(_ALIGN_OFFSETS)
            for u, v in _ALIGN_OFFSETS:
                rgb = px[x + u, y + v]
                # 空白格偏蓝，先过滤低饱和度的灰色底纹。
                hits += max(rgb) - min(rgb) >= 28 and color(rgb, 18) == hue
    return hits / count if count else 0.0
