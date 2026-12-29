"""纯计算，可在非 Windows 电脑离线运行。"""

import json
import math
import re
import struct
from collections import Counter, defaultdict
from pathlib import Path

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
    return all(
        stats[tag[:-3]] <= v if tag.endswith("Max") else stats[tag] >= v
        for tag, v in TASKS[key]["goal"].items()
    )


def levels(i, done):
    role = BOARDS[i]["role"]
    values = [[3, 2, 3, 3, 8][role], 0, 0, 0]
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


def route(done=()):
    seen = set(done)
    pending = [k for k in TASKS if k not in seen]
    req = {k: needs(k) for k in pending}
    while pending:
        for k in pending:
            if not any(shortage(req[k], levels(index(k), seen))):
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
    for item in plan:
        if not isinstance(item, (tuple, list)) or len(item) != 3:
            raise ValueError("粒子格式不符")
        k, x, y = item
        if (
            not isinstance(k, str)
            or k not in SHAPES
            or type(x) != int
            or type(y) != int
            or not any(abs(x - q) <= 5 and abs(y - r) <= 5 for q, r in safe)
        ):
            raise ValueError("未知粒子或超出棋盘")
    return [tuple(x) for x in plan]


def share(i, plan):
    return json.dumps(
        {"format": "ifac-1", "board": i, "pieces": validate(i, plan)},
        separators=(",", ":"),
    )


def load_plan(text):
    if len(text) > 16000:
        raise ValueError("方案过大")
    d = json.loads(text)
    if not isinstance(d, dict) or d.get("format") != "ifac-1":
        raise ValueError("方案版本不支持")
    i = d.get("board")
    return i, validate(i, d.get("pieces"))


def read_progress(file):
    """只提取可识别的 V6 配方记录，拒绝多义、截断或异常数据。"""
    file = Path(file)
    if file.name != "savestate_V6.sav" or file.stat().st_size > 32_000_000:
        raise ValueError("仅支持 V6 存档")
    raw = file.read_bytes()
    codes = {b["code"].encode(): i for i, b in enumerate(BOARDS)}
    pattern = rb"\x11.\xff\xff\xff.\0\0\0(?=[1-4]b?-[1-3]-[ainms])"
    entries = list(re.finditer(pattern, raw, re.DOTALL))
    seen = set()
    done = set()
    for n, m in enumerate(entries):
        code = raw[m.end() : m.end() + m[0][5]]
        if code not in codes or code in seen:
            raise ValueError("存档配方记录异常")
        seen.add(code)
        i = codes[code]
        block = raw[m.end() : entries[n + 1].start() if n + 1 < len(entries) else None]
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
