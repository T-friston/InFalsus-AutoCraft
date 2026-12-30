"""只读 V6 成品卡。快照长度是持卡数，存储数组长度不代表游戏卡位上限。"""

import re
import struct
from dataclasses import dataclass, field
from pathlib import Path

from .model import BOARDS, COLORS

_HEADER = b"\x0a\x03\x02"
_ROW = struct.Struct("<ii4xi2d32x")
_RECIPE = re.compile(
    rb"\x11.\xff\xff\xff.\0\0\0(?P<code>[1-4]b?-[1-3]-[ainms])", re.DOTALL
)
_BOARDS = {b["code"].encode(): i for i, b in enumerate(BOARDS)}
_MAX_BYTES = 32_000_000


@dataclass(frozen=True)
class Card:
    id: int
    board: int
    attack: int
    defense: int
    color: str
    # 编号和攻防相同也可能是不同的卡，比较时保留技能、生成时间等原始字段。
    _record: bytes = field(repr=False)


def _recipe_ids(data, start):
    # 配方表中的整数键并非配方顺序。按存档内的配方代码映射到本地编号。
    by_id = {}
    seen = set()
    expected = None
    previous_end = start + 8
    for match in _RECIPE.finditer(data, start):
        offset = match.start()
        if offset < previous_end or match.end() + 4 > len(data):
            raise ValueError("配方记录缺失或重叠")
        if expected is None:
            expected = struct.unpack_from("<i", data, offset - 8)[0]
        key = struct.unpack_from("<i", data, offset - 4)[0]
        code = match["code"]
        board = _BOARDS.get(code)
        if (
            board is None
            or board in seen
            or key <= 0
            or key in by_id
            or struct.unpack_from("<ii", data, offset + 1) != (~len(code), len(code))
        ):
            raise ValueError("配方编号重复或无法核实")
        # 标识后紧跟可视格数量和坐标。至少要能容纳这些格子及后续格子数量。
        visible = struct.unpack_from("<I", data, match.end())[0]
        previous_end = match.end() + 8 + 8 * visible
        if previous_end > len(data):
            raise ValueError("配方记录截断")
        by_id[key] = board
        seen.add(board)
    if not by_id or len(by_id) != expected:
        raise ValueError("配方表缺失或不完整")
    return by_id


def parse_cards(data: bytes) -> tuple[Card, ...]:
    if not 7 <= len(data) <= _MAX_BYTES or not data.startswith(_HEADER):
        raise ValueError("无法识别 V6 卡片表")
    capacity = struct.unpack_from("<i", data, 3)[0]
    end = 7 + capacity * _ROW.size
    if capacity <= 0 or end + 4 > len(data):
        raise ValueError("卡片表长度异常")
    count = struct.unpack_from("<i", data, end)[0]
    if not 0 <= count <= capacity or any(data[7 + count * _ROW.size : end]):
        raise ValueError("持卡数与卡片记录不符")
    recipes = _recipe_ids(data, end + 4)
    cards = []
    seen = set()
    for offset in range(7, 7 + count * _ROW.size, _ROW.size):
        ident, recipe, color, attack, defense = _ROW.unpack_from(data, offset)
        if (
            ident <= 0
            or ident in seen
            or recipe not in recipes
            or not 1 <= color <= len(COLORS)
            or not all(
                v.is_integer() and 1 <= v <= 2**31 - 1 for v in (attack, defense)
            )
        ):
            raise ValueError("卡片编号、配方、颜色或攻防异常")
        seen.add(ident)
        cards.append(
            Card(
                ident,
                recipes[recipe],
                int(attack),
                int(defense),
                COLORS[color - 1],
                bytes(data[offset : offset + _ROW.size]),
            )
        )
    return tuple(cards)


def read_cards(file) -> tuple[Card, ...]:
    path = Path(file)
    if path.name != "savestate_V6.sav" or path.stat().st_size > _MAX_BYTES:
        raise ValueError("仅支持 V6 存档")
    data = path.read_bytes()
    cards = parse_cards(data)
    if path.read_bytes() != data:
        raise ValueError("正在存盘，请稍后重读")
    return cards


def new_cards(before, after) -> tuple[Card, ...]:
    """按成品卡唯一编号比较。只能证明新增，不能单凭时间范围认定是脚本生成。"""
    old = {card.id: card for card in before}
    current = {card.id: card for card in after}
    if len(old) != len(before) or len(current) != len(after):
        raise ValueError("卡片编号重复")
    if any(current.get(i) != card for i, card in old.items()):
        raise ValueError("原卡缺失或发生变化，无法核实新增卡片")
    added = tuple(card for card in after if card.id not in old)
    latest = max(old, default=0)
    if any(card.id <= latest for card in added):
        raise ValueError("新增卡片编号未超过原有最大编号")
    return added


def confirmed_card(before, after, board: int) -> Card:
    """只用于一次制成前后的快照，必须恰好增加一张目标配方的卡。"""
    added = new_cards(before, after)
    if len(added) != 1 or added[0].board != board:
        raise ValueError("无法核实本次制成的唯一目标卡片")
    return added[0]
