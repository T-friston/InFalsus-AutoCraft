"""自动制卡。每次转场均重新判断游戏界面，不盲点、不删卡。"""

import time

from PIL import ImageChops, ImageStat

from .desktop import Player
from .model import TASKS, index, levels, needs, read_progress, shortage, title
from .vision import board_score, check_board

# 固定标题的 16 × 4 灰度特征。另行检查按钮、精通指示灯、游戏写入结果。
STATES = {
    "配方": (
        (307, 16, 396, 42),
        18,
        "edededeeededf1f1f1f1eeeeeeeeeeeeefefefefefeecbcfd6cfedf0efefefefefefefeff0ed95a1b7a6eaf1eff0f0efefefefefefefdedbe0e0eff0f0f0f0ef",
    ),
    "棋盘": (
        (369, 15, 430, 38),
        14,
        "010112593d2f666b31674d29406026000a00073a2727474c204d422c415427000401010100020000000003030104040205050505040605040604040405050406",
    ),
    "最终确认": (
        (52, 36, 186, 79),
        12,
        "0b0c0e0b0b09070b090909090a0a0b0b07175431605b49693c5b4555663139140912462e524c4b673c463851603c47230e0d0c0c0a0607080806080506070609",
    ),
    "空技能槽": (
        (516, 282, 760, 315),
        12,
        "3b4348463c40474b494b4e43413f3e32667b857f797c84868084867d8e7e613a5562706e6c6d72756f777a646d675a30292e34363433322c343d382b28292926",
    ),
    "已获得": (
        (575, 120, 699, 148),
        34,
        "b3ac86ad988eb5baaacbb395b59994aaaf825f96775f95a1a9c39580a4847a9cb2a575a68675a8a8d4c19183b08a749db2b1b1cccad5e3d1c1d3cad6d2d6c2cb",
    ),
    "精通完成": (
        (559, 236, 719, 267),
        17,
        "2a3326302320171a191a1e1a281524185c8751825f734a565844494561426d2d4e7b58795b65575e5a422f465d4a6e2c15221e27221d20171b212718201b2016",
    ),
}


def bright(im, box):
    px = im.crop(box).get_flattened_data()
    return sum(map(max, px)) / len(px)


def matches(im, name):
    area, threshold, ref = STATES[name]
    data = im.crop(area).convert("L").resize((16, 4)).get_flattened_data()
    if sum(abs(a - b) for a, b in zip(data, bytes.fromhex(ref))) >= 64 * threshold:
        return False
    if name == "配方":
        return (
            bright(im, (40, 508, 106, 525)) > 42
            and bright(im, (233, 508, 310, 527)) < 155
        )
    if name == "棋盘":
        return bright(im, (266, 16, 298, 40)) > 120
    if name == "最终确认":
        return (
            bright(im, (1052, 634, 1242, 680)) > 200
            and bright(im, (1199, 28, 1255, 76)) > 38
            and not matches(im, "空技能槽")
        )
    if name == "空技能槽":
        return (
            bright(im, (714, 401, 856, 423)) > 190
            and bright(im, (420, 400, 588, 425)) < 140
        )
    return True


def challenge_lit(im, key):
    x = 157 + 20 * (int(key.split(".")[1]) - 1)
    reward = im.crop((1052, 513, 1072, 532)).get_flattened_data()
    lamp = im.crop((x - 7, 172, x + 7, 187)).get_flattened_data()
    return (
        matches(im, "棋盘")
        and bright(im, (1089, 505, 1250, 539)) > 206
        and sum(min(p) > 190 for p in reward) > 28
        and sum(max(p) > 135 for p in lamp) > 39
    )


def slots(im):
    return [
        x for x in range(135, 1140, 100) if bright(im, (x - 38, 587, x - 25, 604)) > 55
    ]


def planned(keys, done):
    seen = set(done)
    output = []
    for k in keys:
        if k in seen:
            continue
        if any(shortage(needs(k), levels(index(k), seen))):
            raise ValueError(title(k) + " 的前置技能不足，请补齐前置任务或恢复推荐顺序")
        output.append(k)
        seen.add(k)
    return output


class QueuePlayer(Player):
    def until(self, *names):
        for _ in range(24):
            im = self.capture()
            for name in names:
                if matches(im, name):
                    return name, im
            self.wait(0.18)
        raise InterruptedError("无法确认界面 " + " / ".join(names))

    def action(self, name, x, y, delay):
        if not matches(self.capture(), name):
            raise InterruptedError("画面已变化，停止于" + name)
        self._press(x, y, delay)

    def zoom_out(self):
        self.move(640, 360)
        for _ in range(9):
            self.guard()
            self.u.mouse_event(0x800, 0, 0, -120, 0)
            self.wait(0.09)
        self.move(930, 120)
        self.wait(0.42)

    def locate(self, i):
        # 从配方列表首页起逐页识别，位置缓存只加速查找，永远重新核对棋盘。
        _, im = self.until("配方")
        for _ in range(5):
            old = im.crop((92, 570, 1180, 665))
            self.action("配方", 48, 630, 0.65)
            _, im = self.until("配方")
            if (
                ImageStat.Stat(
                    ImageChops.difference(old, im.crop((92, 570, 1180, 665)))
                ).mean[0]
                < 4
            ):
                break
        for pg in range(5):
            _, im = self.until("配方")
            candidates = slots(im)
            if not candidates:
                break
            cached = self.cache.get(i)
            if cached and cached[0] == pg and cached[1] in candidates:
                candidates.remove(cached[1])
                candidates.insert(0, cached[1])
            for x in candidates:
                if self.cache.get(i) and self.cache[i][0] > pg:
                    break
                self.action("配方", x, 618, 0.48)
                _, im = self.until("配方")
                if bright(im, (909, 390, 1097, 445)) < 180:
                    continue
                self.action("配方", 1001, 414, 1.05)
                self.until("棋盘")
                self.zoom_out()
                im = self.capture()
                if board_score(im, i, (640, 360)) >= 0.83:
                    check_board(im, i, (640, 360))
                    self.cache[i] = (pg, x)
                    return
                self.action("棋盘", 197, 28, 0.92)
                self.until("配方")
            _, im = self.until("配方")
            if len(candidates) < 11:
                break
            self.action("配方", 1231, 631, 0.65)
            _, new = self.until("配方")
            box = (92, 570, 1180, 665)
            if (
                ImageStat.Stat(ImageChops.difference(im.crop(box), new.crop(box))).mean[
                    0
                ]
                < 4
            ):
                break
        raise InterruptedError("找不到对应棋盘，请确认配方已解锁、已探索并清除筛选")

    def finish(self, key, file):
        if key in read_progress(file) or not challenge_lit(self.capture(), key):
            raise InterruptedError("精通未亮起或已经完成，已保留棋盘")
        self.confirm()
        end = time.monotonic() + 4
        while key not in read_progress(file):
            if time.monotonic() > end:
                raise InterruptedError("未读到新进度，请手动检查，停止队列")
            self.wait(0.22)
        self.action("已获得", 640, 360, 1.55)
        self.until("精通完成")
        self.action("精通完成", 640, 355, 1.25)
        self.until("配方")

    def confirm(self):
        self._press(1171, 522, 0.56)
        self.until("最终确认")
        self.action("最终确认", 1145, 657, 0.65)
        state, _ = self.until("空技能槽", "已获得")
        if state == "空技能槽":
            self.action("空技能槽", 771, 414, 1.4)
            self.until("已获得")

    def craft_one(self, key, plan, high):
        self.cache = {}
        self.locate(index(key))
        self.run(index(key), plan, TASKS[key]["center"], high)
        im = self.capture()
        if not matches(im, "棋盘") or bright(im, (1089, 505, 1250, 539)) <= 206:
            raise InterruptedError("制成按钮未就绪，已保留棋盘")
        self.confirm()
        self.log("已制成一张卡，请在游戏内查看。")

    def execute(self, keys, file):
        self.cache = {}
        todo = planned(keys, read_progress(file))
        for n, key in enumerate(todo, 1):
            if key in read_progress(file):
                continue
            self.log(f"{n}/{len(todo)}   正在查找 {title(key)}")
            i = index(key)
            self.locate(i)
            t = TASKS[key]
            self.run(i, t["plan"], t["center"])
            self.finish(key, file)
            self.log("已验证完成  " + title(key))
        self.log("队列结束")
