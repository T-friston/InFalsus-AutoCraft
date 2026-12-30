"""只识别中文粒子页。以存档为候选，逐格核对颜色、轮廓、效能与数量。"""

from collections import Counter

import numpy as np
from PIL import Image

from .encounter import digit, distance, read_number
from .model import COLORS
from .vision import SIZES, color, mask, template

# 文本和按钮的低分辨率亮度特征，坐标按 1280×720 计算。
MARKS = {
    "粒子": (
        (670, 21, 723, 40),
        (14, 5),
        10,
        "efefeef0f2f2f1f1f3f2efefefefefeeefe9bcbcd6cfb1c8f2efeff0f0eff2e47e96b7c083b8f2f1eff0eeeff1e59c9cbad2a5e7f0f0f0efeeeff0efe5dde2e6e2f1f0f0f0f0",
    ),
    "批量": (
        (77, 648, 122, 684),
        (10, 6),
        15,
        "4c4b51544f52564f4d4d4c4980aa7d92b76a4b4e4d4a718f7d8aa7674b4e4d4b6f947d859a6a4c4e4d4a7ea79690a8714c4f4e4e5458595453504f4f",
    ),
    "效能": (
        (42, 153, 60, 162),
        (16, 8),
        6,
        "0b0b0d0a0c0d0a0a0a0c0c0b0d0b0b0b0c25451f3238160a123d372f3c2e1d0d175b846477785718367b6b747b6c42101b60677a8e7c741b497f7b867b6849111c5d546169714b0f477f757967683e0e0f40834c3a8a3b0b4c8577877e652f0c124f8566638557144a7167897050461121572b4c5a2f55203d525c62666f420f",
    ),
    "升序": (
        (65, 153, 76, 162),
        (10, 8),
        6,
        "11130b0b0b0b0d0f0d0d42370d2530342f471f0c6f29134b7d7547702a0a6a121430655c2f73421a600e1e517c785c87683367100e286b5728713e176f220c3b6d2b0f672b0b513c195745101257270d",
    ),
    "已选择": (
        (372, 673, 418, 691),
        (14, 4),
        14,
        "e7d7d2d5e6dbd6d6e9d9d4d1dbeddba1b197d8a88582d3988e76b3d1d497cabcce919086b998946fb4cee2b9bbb6d0bfb8b4cac2d5bfdcd0",
    ),
    "删除": (
        (659, 669, 706, 693),
        (11, 4),
        15,
        "f2f2f2f2f2f3f1f2f4f2f2f2f2f59f77a4998ab5f5f2f2f2f5906a999f7caaf5f2f2f2f2e8e7eaeeeaeef2f2",
    ),
    "删除粒子": (
        (598, 285, 681, 307),
        (20, 6),
        12,
        "314341373934402f472a31402c3e2736423f3c303c8e8e7d765e9872964f5c906d9947497782a74044969792825f929098796aa97a6d5f36418e6c36469c9e95815e8a83aa5e5caa6d7a4f647fa6785742888d72776498899069688e5e9a4b2443842628427676626a534c5c6b39355f647c5d287468272a",
    ),
    "确定": (
        (754, 403, 817, 425),
        (12, 4),
        20,
        "cccecfd0cdb4c3c2c2cacbd1cccecfd29d9c8476c0d5d1d2d0d1d1d4a39a8d80bedad6d6d6d6d6d6d7c7d6d8d4dadbdb",
    ),
    "取消": (
        (486, 400, 547, 424),
        (13, 5),
        14,
        "383735333031343434353535353a36345162594c5661423536363936327097865f8aa15a3237383637326d968e5b8d8c5e3237383637353c524c4a4b4d42363638",
    ),
}


def match(im, name):
    box, size, limit, reference = MARKS[name]
    return distance(im, box, size, reference) < limit


def inventory_page(im):
    return match(im, "粒子") and (match(im, "批量") or batch(im))


def ascending(im):
    return match(im, "效能") and match(im, "升序")


def batch(im):
    return match(im, "已选择") and match(im, "删除")


def prompt(im):
    return match(im, "删除粒子") and match(im, "确定") and match(im, "取消")


def center(i):
    return round((740 + 260 * (i % 8)) / 3), round(100 + 260 * (i // 8) / 3)


def checked(im, i):
    x, y = center(i)
    return (
        im.crop((x - 33, y - 33, x - 21, y - 21))
        .convert("L")
        .resize((1, 1))
        .getpixel((0, 0))
        > 148
    )


def active_color(im):
    out = []
    for i, c in enumerate(COLORS):
        y = round(315 + 200 * i / 3)
        # 选中色块的六边形亮边，排除色块中心的图标。
        g = np.asarray(im.crop((28, y - 32, 83, y + 33)))[:, :, 1]
        if (g[:12] > 164).sum() + (g[-12:] > 164).sum() > 78:
            out.append(c)
    return out[0] if len(out) == 1 else None


def silhouette(im, i, key):
    x, y = center(i)
    patch = im.crop((x - 27, y - 25, x + 28, y + 26))
    bw = Image.new("L", patch.size)
    bw.putdata(
        [
            255 if max(p) > 92 and color(p, 65) == key[0] else 0
            for p in patch.get_flattened_data()
        ]
    )
    if not bw.getbbox():
        return False
    left, top, right, bottom = bw.getbbox()
    actual = mask(bw)

    def diff(k):
        other = template(k)
        width, height = SIZES[COLORS.index(k[0]) * 8 + int(k[1]) - 1]
        size_gap = abs(right - left - width * 1.72) + abs(bottom - top - height * 1.72)
        return len(actual ^ other) / len(actual | other) + size_gap / 100

    score = diff(key)
    return score < 0.47 and all(
        score < diff(key[0] + j) for j in "12345678" if j != key[1]
    )


def segments(binary, min_height):
    cols = binary.any(axis=0)
    for x, y in np.where(np.diff(np.r_[0, cols, 0]))[0].reshape(-1, 2):
        part = binary[:, x:y]
        rows = np.flatnonzero(part.any(axis=1))
        if len(rows) >= min_height:
            yield part[rows[0] : rows[-1] + 1]


def number(area, kind):
    # 三种字体的对比度不同。忽略数量前的 × 或已选择后的「个」。
    votes = Counter()
    for t in {
        "value": range(120, 178, 4),
        "count": range(98, 126, 3),
        "checked": range(88, 160, 8),
    }[kind]:
        parts = list(segments(area > t, 7 if kind != "checked" else 13))
        if kind == "count":
            parts = parts[1:]
        if kind == "checked":
            parts = parts[:-1]
        if not parts or len(parts) > 4:
            continue
        chars = []
        for p in parts:
            h, w = p.shape
            if kind == "value" and 1.3 < w / h < 1.8:
                # 紧排的 74 等两位数会粘连，只有多种分割一致时才采用。
                pairs = Counter(
                    (digit(p[:, :j]), digit(p[:, j:]))
                    for j in range(round(w * 0.38), round(w * 0.62) + 1)
                )
                valid = [
                    pair for pair, n in pairs.items() if None not in pair and n >= 2
                ]
                if len(valid) == 1:
                    chars.extend(valid[0])
                    continue
            chars.append(digit(p))
        if None not in chars and (len(chars) == 1 or chars[0] != 0):
            votes[int("".join(map(str, chars)))] += 1
    if not votes:
        return None
    best, n = votes.most_common(1)[0]
    return best if n >= 2 and n > sum(votes.values()) / 2 else None


def selected(raw):
    a = np.asarray(raw.crop((840, 1347, 980, 1383)))[:, :, 1]
    return number(255 - a, "checked")


def total(raw):
    return read_number(raw, (197, 450, 320, 482))


def numbers(raw, i):
    x, y = round((1480 + 520 * (i % 8)) / 3), round(200 + 520 * (i // 8) / 3)
    area = np.asarray(raw.crop((x - 71, y + 50, x + 70, y + 69)))[:, :, 1]
    return number(area[:, :47], "value"), number(area[:, 75:], "count")


def verify(im, raw, i, row):
    k, v, n, special = row
    return not special and silhouette(im, i, k) and numbers(raw, i) == (v, n)
