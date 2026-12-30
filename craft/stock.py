"""只读 V6 粒子库存。未知布局、截断记录和多义记录均不视为空库存。"""

import re
import struct
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .model import COLORS
from .planning import cleanup, materials

# 普通、进阶各分一组，每色三种。末组为每色两个稀有形状。
KINDS = tuple(
    c + str(j)
    for start, width in [(1, 3), (4, 3), (7, 2)]
    for c in COLORS
    for j in range(start, start + width)
)
ROW = struct.Struct("<IIII")
HEADER = re.compile(rb"\x02\x02(.{4})", re.DOTALL)


@dataclass(frozen=True)
class Stock:
    rows: tuple

    @property
    def counts(self):
        result = Counter(dict.fromkeys(KINDS, 0))
        for key, val, count, special in self.rows:
            result[key] += count
        return result

    def summary(self, keys):
        counts = self.counts
        demand = materials(keys)
        return counts, demand, demand - counts

    def organize(self, keys, quantity, keep=10):
        # 特性粒子一律不计入可清理量，也不拿它们抵扣备料。
        plain = {}
        for key, val, count, special in self.rows:
            if not special:
                plain.setdefault(key, []).extend([val] * count)
        return cleanup(plain, materials(keys), quantity, keep)


# 每色第一屏的前六行无遮挡。游戏以整格为单位删除。
VISIBLE = 48


def ordered(stock, color):
    return sorted(
        (r for r in stock.rows if r[0][0] == color), key=lambda r: (r[1], r[0])
    )


def pick_stacks(stock, keys, quantity, keep=10):
    """在每种豆子的可用余量内凑整组。先取最低效能，数量绝不向上取整。"""
    if not 1 <= quantity <= 9999 or keep < 0:
        return ()
    reserve = materials(keys)
    spare = Counter()
    copies = Counter(row[:2] for row in stock.rows)
    for k, _, n, special in stock.rows:
        if not special:
            spare[k] += n
    for k in spare:
        spare[k] -= reserve[k] + keep
    options = []
    for c in COLORS:
        for row in ordered(stock, c)[:VISIBLE]:
            k, v, n, special = row
            if (
                not special
                and k[1] in "123456"
                and v < 750
                and copies[k, v] == 1
                and n <= min(spare[k], quantity)
            ):
                options.append(row)
    options.sort(key=lambda r: (r[1], -spare[r[0]], r[0]))
    # 低效能项对应高位。每个数量只记录按上述顺序最优的一组。
    groups = {}
    for i, row in enumerate(options):
        k, _, n, _ = row
        choices = groups.setdefault(k, {0: 0})
        bit = 1 << (len(options) - i - 1)
        for count, mask in tuple(choices.items()):
            if count + n <= min(quantity, spare[k]):
                choices[count + n] = max(choices.get(count + n, 0), mask | bit)
    feasible = {0: 0}
    for choices in groups.values():
        updated = dict(feasible)
        for add, group in choices.items():
            if not add:
                continue
            for base, mask in feasible.items():
                if add + base <= quantity:
                    updated[add + base] = max(updated.get(add + base, 0), mask | group)
        feasible = updated
    chosen = feasible[max(feasible)]
    return tuple(
        row for i, row in enumerate(options) if chosen & (1 << (len(options) - i - 1))
    )


def parse_stock(data):
    if len(data) > 32_000_000:
        raise ValueError("存档过大")
    found = None
    for match in HEADER.finditer(data):
        n = int.from_bytes(match[1], "little")
        if not 16 <= n <= 16384 or n & (n - 1):
            continue
        start = match.end()
        end = start + ROW.size * n
        if end + 4 > len(data):
            continue
        seen = set()
        total = 0
        rows = []
        padded = False
        for packed, first, second, count in ROW.iter_unpack(
            memoryview(data)[start:end]
        ):
            if not (packed or first or second or count):
                padded = True
                continue
            kind = packed >> 12
            val = (packed >> 2) & 1023
            if (
                padded
                or packed in seen
                or not 1 <= kind <= len(KINDS)
                or not 1 <= val <= 999
                or not 1 <= count <= 9999
                or total + count > 9999
            ):
                break
            seen.add(packed)
            total += count
            rows.append(
                (
                    KINDS[kind - 1],
                    val,
                    count,
                    bool(first or second or (packed & 3) != 3),
                )
            )
        else:
            if not rows or int.from_bytes(data[end : end + 4], "little") != len(rows):
                continue
            if found is not None:
                raise ValueError("发现多组库存记录")
            found = Stock(tuple(rows))
    if found is None:
        raise ValueError("尚未识别到 V6 粒子库存")
    return found


def read_stock(file):
    p = Path(file)
    if p.name != "savestate_V6.sav" or p.stat().st_size > 32_000_000:
        raise ValueError("仅支持 V6 存档")
    return parse_stock(p.read_bytes())
