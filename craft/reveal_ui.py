"""探索页的只读识别。输入为客户区统一缩放后的 1280×720 RGB 图。"""

# 简体中文固定文字的灰度特征，每格 4 位。避开卡名、粒子数和探索进度。
_MODE = (
    (374, 12, 429, 30),
    16,
    "22222222222212212566467457634741157737846773652114442553355344411111111111111111",
)
_CONFIRM = (
    (576, 269, 704, 296),
    20,
    "223222223323233323213795452776697786586238965737966a668637622775665675586686556222222222222222232222",
)
_QUESTION = (602, 321, 678, 341), 12, "232322222222264545555432354445545322232322222222"
_BACK = (492, 378, 536, 400), 10, "3345445533348967884335996788433445444433"
_OK = (774, 378, 807, 400), 8, "ccbbccbcc99887bdd99987bdddccddcd"
_COMPLETE = (
    (560, 620, 720, 652),
    24,
    "ccccdcdcccdccddcddccdcddb699a7aba9b88b98b989a68cb67ba8aaaab88b97b878a58db88aaaaaaaa99aa8ba9aa89cccccccddccddcddddddddddd",
)


def _matches(im, mark, limit):
    box, width, code = mark
    size = width, len(code) // width
    values = im.crop(box).convert("L").resize(size).get_flattened_data()
    return sum(abs(v - 17 * int(c, 16)) for v, c in zip(values, code)) < limit * len(
        code
    )


def _bright(im, box):
    # 同一个图标随角色换色，取最亮通道以兼容红、绿、蓝、黄、紫。
    return sum(max(p) > 170 for p in im.crop(box).get_flattened_data())


def is_exploring(im):
    """只判断是否处在探索模式。空盘时右侧的探索按钮可能仍不可用。"""
    return (
        im.size == (1280, 720)
        and im.mode == "RGB"
        and _matches(im, _MODE, 17)
        and _bright(im, (310, 13, 342, 44)) > 210
        and _bright(im, (268, 18, 292, 40)) < 120
    )


def is_confirm(im):
    """仅接受“确认探索配方”弹窗，且须同时有“是否继续？”、返回和 OK。"""
    return (
        im.size == (1280, 720)
        and im.mode == "RGB"
        and _matches(im, _CONFIRM, 13)
        and _matches(im, _QUESTION, 11)
        and _matches(im, _BACK, 13)
        and _matches(im, _OK, 14)
        and _bright(im, (719, 377, 768, 400)) > 950
    )


def is_complete(im):
    """只接受“配方已完全探索”奖励页，同时核对书本图标和横幅。"""
    return (
        im.size == (1280, 720)
        and im.mode == "RGB"
        and _matches(im, _COMPLETE, 14)
        and _bright(im, (629, 549, 651, 565)) > 240
        and _bright(im, (495, 616, 547, 645)) > 1100
    )


_PARTIAL = (
    (578, 646, 709, 678),
    24,
    "233332333232222222222111248774877488558774786111228964887598759885887211246764666576544463566111333222222221111121222111",
)
_HEX = (623, 566, 659, 594), 8, "1113a81114899a8838d955be56899a873456872233442222"


def is_result(im):
    """发现新网格和完全探索各有一种结算页。"""
    return is_complete(im) or (
        im.size == (1280, 720)
        and im.mode == "RGB"
        and _matches(im, _PARTIAL, 15)
        and _matches(im, _HEX, 20)
        and _bright(im, (310, 13, 342, 44)) < 40
    )
