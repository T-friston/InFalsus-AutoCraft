"""纯计算，可在非 Windows 电脑离线运行。"""

import json
import math
import re
import struct
from collections import Counter, defaultdict
from pathlib import Path

from .areas import AREA_KEYS

DATA = json.loads(Path(__file__).with_name("data.json").read_text(encoding="utf-8"))
BOARDS = DATA["boards"]
TASKS = DATA["tasks"]
SHAPES = DATA["shapes"]
COLORS = "rygbp"
NAMES = dict(zip(COLORS, "红黄绿蓝紫"))
TAGS = ["粒子上限扩张", "超界耐性", "重叠耐性", "乖离耐性"]
DIRS = ((1, 0), (1, -1), (0, -1), (-1, 0), (-1, 1), (0, 1))


def project(q, r, unit=19.2, center=(640, 360)):
    return (
        round(center[0] + unit * q),
        round(center[1] - 2 * unit / math.sqrt(3) * (r + q / 2)),
    )


def cells(move):
    k, q, r = move
    return {(q + x, r + y) for x, y in SHAPES[k]}


def index(key):
    return int(key.split(".")[0])


def title(key):
    return BOARDS[index(key)]["name"] + "  ·  " + key.split(".")[1]


def describe(key):
    labels = {
        "atk": "攻",
        "defMax": "防",
        "atkMax": "攻",
        "countMax": "粒子",
        "slots": "槽",
        "left": "左",
        "right": "右",
    }
    labels["def"] = "防"
    return "  ".join(
        labels[k] + ("≤" if k.endswith("Max") else "≥") + str(v)
        for k, v in TASKS[key]["goal"].items()
    )


def evaluate(i, plan):
    b = BOARDS[i]
    safe = {(x, y) for x, y, c in b["map"]}
    tiles = defaultdict(list)
    outside = 0
    for move in plan:
        points = cells(move)
        outside += bool(points - safe)
        for pt in points:
            tiles[pt].append(move[0][0])
    remaining = set(tiles)
    parts = 0
    while remaining:
        parts += 1
        stack = [remaining.pop()]
        while stack:
            x, y = stack.pop()
            for dx, dy in DIRS:
                pt = x + dx, y + dy
                if pt in remaining:
                    remaining.remove(pt)
                    stack.append(pt)
    colors = {(q, r): c for q, r, c in b["map"] if c}
    stats = Counter(count=len(plan))
    active = []
    for n, (coords, bonus) in enumerate(b["zones"]):
        if all(colors[x, y] in tiles.get((x, y), ()) for x, y in coords):
            active.append(n)
            for tag, val in bonus.items():
                if tag != "type_change":
                    stats[tag] += val
    need = (
        len(plan) + stats["COST_reduce_iota_limit"],
        outside,
        sum(len(ls) - 1 for ls in tiles.values()),
        max(0, parts - 1 - stats["forgive_discomfort"]),
    )
    return stats, need, active


def passes(key, stats):
    # 游戏还会检查卡牌能否制成，即使精通面板已经全部打勾。
    if not stats["atk"] or not stats["def"]:
        return False
    return all(
        stats[tag[:-3]] <= v if tag.endswith("Max") else stats[tag] >= v
        for tag, v in TASKS[key]["goal"].items()
    )


def levels(i, done):
    role = BOARDS[i]["role"]
    values = [[3, 2, 3, 3, 8][role], 0, int(role == 4), 0]
    for k in done:
        if k in TASKS and BOARDS[index(k)]["role"] == role:
            for j, t in enumerate(TAGS):
                values[j] += TASKS[k]["reward"].get(t, 0)
    values[0] = min(values[0], BOARDS[i]["limit"])
    return values


def shortage(need, limit):
    return tuple(max(0, a - b) for a, b in zip(need, limit))


def needs(key):
    return evaluate(index(key), TASKS[key]["plan"])[1]


INITIAL_COLORS = ("rp", "bg", "gy", "yr", "pb")


def required_infusion(role, plan):
    foreign = [k for k, _, _ in plan if k[0] not in INITIAL_COLORS[role]]
    if not foreign:
        return 0
    return 3 if any(int(k[1:]) >= 7 for k in foreign) else 1


def needs_infusion(key, done):
    role = BOARDS[index(key)]["role"]
    required = required_infusion(role, TASKS[key]["plan"])
    return infusion_level(role, done) < required


def infusion_level(role, done):
    return sum(
        TASKS[k]["reward"].get("灌输", 0)
        for k in done
        if k in TASKS and BOARDS[index(k)]["role"] == role
    )


def skills_ready(key, done):
    return not needs_infusion(key, done) and not any(
        shortage(needs(key), levels(index(key), done))
    )


def route(done=()):
    seen = set(done)
    pending = [k for k in TASKS if k not in seen]
    # 先拿各角色的第一次灌输，再做需要多种颜色的高阶摆法。
    early = {k for k in TASKS if index(k) <= 4 and k != "4.3"}
    first = {"7.1", "8.1", "9.1", "10.1", "11.1"}
    pending.sort(key=lambda k: 0 if k in early else 1 if k in first else 2)
    req = {k: needs(k) for k in pending}
    while pending:
        for k in pending:
            if not needs_infusion(k, seen) and not any(
                shortage(req[k], levels(index(k), seen))
            ):
                yield k
                pending.remove(k)
                seen.add(k)
                break
        else:
            raise ValueError("解锁链不完整 " + str(pending))


def validate(i, plan):
    if (
        type(i) != int
        or not 0 <= i < len(BOARDS)
        or not isinstance(plan, list)
        or len(plan) > 60
    ):
        raise ValueError("配方编号或粒子数量不符")
    safe = {(x, y) for x, y, c in BOARDS[i]["map"]}
    # 英雄需要在起始区和中央紫区间跨过六格空白。
    reach = 6 if i == 39 else 5
    for item in plan:
        if not isinstance(item, (tuple, list)) or len(item) != 3:
            raise ValueError("粒子格式不符")
        k, x, y = item
        if (
            not isinstance(k, str)
            or k not in SHAPES
            or type(x) != int
            or type(y) != int
            or not any(abs(x - q) <= reach and abs(y - r) <= reach for q, r in safe)
        ):
            raise ValueError("未知粒子或超出棋盘")
    return [tuple(x) for x in plan]


def share(i, plan, *, task=None):
    data = {"format": "ifac-1", "board": i, "pieces": validate(i, plan)}
    if task is not None:
        if task not in TASKS or index(task) != i:
            raise ValueError("精通项与配方不符")
        data["task"] = task
    return json.dumps(data, separators=(",", ":"))


def load_draft(text):
    """旧文件没有精通项。能匹配参考摆法时沿用原项，否则沿用旧版的第 1 项。"""
    if len(text) > 16000:
        raise ValueError("方案过大")
    try:
        d = json.loads(text)
    except (ValueError, RecursionError) as exc:
        raise ValueError("无法读取方案，请检查 JSON 文件") from exc
    if not isinstance(d, dict) or d.get("format") != "ifac-1":
        raise ValueError("方案版本不支持")
    i = d.get("board")
    plan = validate(i, d.get("pieces"))
    if "task" in d:
        key = d["task"]
        if not isinstance(key, str) or key not in TASKS or index(key) != i:
            raise ValueError("精通项与配方不符")
    else:
        key = next(
            (
                k
                for k in TASKS
                if index(k) == i and list(map(tuple, TASKS[k]["plan"])) == plan
            ),
            f"{i}.1",
        )
    return key, plan


def load_plan(text):
    task, plan = load_draft(text)
    return index(task), plan


def _recipe_blocks(file):
    """按 V6 配方标识切分记录，缺少的配方不会影响其他编号。"""
    file = Path(file)
    if file.name != "savestate_V6.sav" or file.stat().st_size > 32_000_000:
        raise ValueError("仅支持 V6 存档")
    raw = file.read_bytes()
    codes = {b["code"].encode(): i for i, b in enumerate(BOARDS)}
    pattern = rb"\x11.\xff\xff\xff.\0\0\0(?=[1-4]b?-[1-3]-[ainms])"
    entries = list(re.finditer(pattern, raw, re.DOTALL))
    for n, m in enumerate(entries):
        end = entries[n + 1].start() if n + 1 < len(entries) else len(raw)
        start = m.end() + m[0][5]
        code = raw[m.end() : start]
        yield codes.get(code), raw[start:end]


def _read_hexes(block, offset, limit):
    if offset + 4 > len(block):
        raise ValueError("缺少格子数量")
    count = struct.unpack_from("<I", block, offset)[0]
    offset += 4
    end = offset + 8 * count
    if count > limit or end > len(block):
        raise ValueError("格子数量异常")
    points = frozenset(struct.iter_unpack("<hh4x", block[offset:end]))
    if len(points) != count:
        raise ValueError("格子坐标重复")
    return points, end


def read_grid(file, i):
    """探索还会扩大棋盘显示范围。新增外围格时，色区进度有可能不变。"""
    records = [b for j, b in _recipe_blocks(file) if j == i]
    if len(records) != 1:
        raise ValueError("配方缺失或重复，不能核实探索范围")
    return _read_hexes(records[0], 0, 10000)[0]


def dormant_cells(i, block):
    # 两份色区记录分别对应已发现和已激活的区域。只出现一次时，
    # 有些格子已露出，但整组仍是灰色，不能给精通提供加成。
    counts = Counter(
        re.findall(rb"([0-9a-f]{8})-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", block)
    )
    return frozenset(
        tuple(pt)
        for code, (zone, _) in zip(AREA_KEYS[i], BOARDS[i]["zones"], strict=True)
        if counts[code.encode()] == 1
        for pt in zone
    )


def read_fog(file, *, tiles_only=False) -> dict[int, frozenset[tuple[int, int]]]:
    """未探索格及尚未激活的色区。tiles_only 仅统计未探索格。缺项表示未知。"""
    result = {}
    seen = set()
    for i, block in _recipe_blocks(file):
        if i is None:
            continue
        if i in seen:
            result.pop(i, None)
            continue
        seen.add(i)
        board = {(q, r) for q, r, c in BOARDS[i]["map"]}
        try:
            # 跳过显示范围坐标。已探索格与未探索格之间另有一个四字节字段。
            visible = struct.unpack_from("<I", block)[0]
            safe, end = _read_hexes(block, 4 + visible * 8, len(board))
            fog, end = _read_hexes(block, end + 4, len(board))
        except (struct.error, ValueError):
            continue
        if safe.isdisjoint(fog) and safe | fog == board:
            result[i] = fog if tiles_only else fog | dormant_cells(i, block[end:])
    return result


def read_progress(file):
    """只提取可识别的 V6 配方记录，拒绝多义、截断或异常数据。"""
    seen = set()
    done = set()
    for i, block in _recipe_blocks(file):
        if i is None or i in seen:
            raise ValueError("存档配方记录异常")
        seen.add(i)
        ids = list(re.finditer(rb"[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}", block))
        if not ids or ids[-1].end() + 24 > len(block):
            raise ValueError("缺少精通记录")
        mask = struct.unpack_from("<I", block, ids[-1].end() + 20)[0]
        tasks = [k for k in TASKS if index(k) == i]
        if mask >= 2 ** len(tasks):
            raise ValueError("精通记录异常")
        done.update(k for j, k in enumerate(tasks) if mask & (1 << j))
    if not seen:
        raise ValueError("没有识别到 V6 配方")
    return done
