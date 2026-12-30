"""只分享配方、精通项和有序落子。使用游戏配方代号，不依赖列表排序。"""

from base64 import urlsafe_b64decode, urlsafe_b64encode
from binascii import crc32
from struct import iter_unpack, pack

from .model import BOARDS, TASKS, index, load_draft, validate

PREFIX = "IFAC1-"
# 编码顺序固定。每颗豆子用三个字节记录形状和有符号轴坐标。
KINDS = tuple(c + str(n) for c in "rygbp" for n in range(1, 9))
RECIPES = {b["code"]: i for i, b in enumerate(BOARDS)}


def share_code(key, plan):
    if key not in TASKS:
        raise ValueError("未知精通项")
    i = index(key)
    moves = validate(i, plan)
    if not moves:
        raise ValueError("棋盘上还没有豆子")
    header = (BOARDS[i]["code"] + "." + key.split(".")[1] + "|").encode("ascii")
    data = header + b"".join(pack("Bbb", KINDS.index(k), q, r) for k, q, r in moves)
    payload = data + crc32(data).to_bytes(4, "big")
    return PREFIX + urlsafe_b64encode(payload).rstrip(b"=").decode("ascii")


def read_share(text):
    if len(text) > 16000:
        raise ValueError("方案过大")
    if text.lstrip().startswith("{"):
        return load_draft(text)
    code = "".join(text.split())
    if not code.startswith(PREFIX) or len(code) > 300:
        raise ValueError("请粘贴以 IFAC1- 开头的完整分享码")
    token = code[len(PREFIX) :]
    try:
        raw = urlsafe_b64decode(token + "=" * (-len(token) % 4))
        data, check = raw[:-4], raw[-4:]
        if crc32(data).to_bytes(4, "big") != check:
            raise ValueError
        header, _, body = data.partition(b"|")
        recipe, step = header.decode("ascii").split(".")
        key = f"{RECIPES[recipe]}.{step}"
        if not body or len(body) % 3 or len(body) > 180:
            raise ValueError
        plan = [(KINDS[n], x, y) for n, x, y in iter_unpack("Bbb", body)]
        # 重新编码同时校验精通项、坐标、非标准字符与末尾填充位。
        if share_code(key, plan) != code:
            raise ValueError
    except (ValueError, IndexError, KeyError) as exc:
        raise ValueError("分享码有误，请重新复制完整的分享码") from exc
    return key, plan
