"""制卡界面两翼。卡面来自当前游戏会话，不存盘。"""

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from .board import INK, MID, color, font, hexagon
from .model import BOARDS, TASKS, describe, index, project


def pane(p, x, y, w, h, bg="#0a1823", line="#405560", cut=7):
    p.setBrush(QColor(bg))
    p.setPen(QPen(QColor(line), 1))
    p.drawPolygon(
        QPolygonF(
            [
                QPointF(x, y),
                QPointF(x + w - cut, y),
                QPointF(x + w, y + cut),
                QPointF(x + w, y + h),
                QPointF(x + cut, y + h),
                QPointF(x, y + h - cut),
            ]
        )
    )


def text(p, x, y, w, h, s, ink="#cce4ee", size=14, bold=False, align="left"):
    p.setFont(font(size, bold))
    p.setPen(QColor(ink))
    a = {
        "left": Qt.AlignmentFlag.AlignLeft,
        "right": Qt.AlignmentFlag.AlignRight,
        "center": MID,
    }[align]
    p.drawText(QRectF(x, y, w, h), a | Qt.AlignmentFlag.AlignVCenter, str(s))


class Metrics(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(232, 328)
        self.setMaximumWidth(280)
        self.stats = None
        self.detail = None

    def paintEvent(self, event):
        if self.stats is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width() - 12
        h = min(self.height(), 600)
        p.translate(6, (self.height() - h) / 2)
        stats, cap, bad, key, done, ok = self.stats
        req, orphan, avg, issue = self.detail or ((0, 0, 0, 0), 0, None, "")
        total = sum(bad)
        multiplier = 0 if orphan else max(0, 1 - total**2 / 9)
        accent = INK[BOARDS[index(key)]["color"]]
        size = max(12, min(16, int(h / 31)))
        pane(p, 1, 10, w - 2, h * 0.30 - 10)
        for x, width in [(0, 76), (80, 32), (116, 21)]:
            pane(p, x, 1, width, 8, accent, accent, 5)
        p.fillRect(1, 12, 4, int(0.082 * h), QColor(accent))
        p.fillRect(5, 12, w - 8, int(0.082 * h), color(accent, 32))
        text(
            p,
            15,
            12,
            w - 22,
            h * 0.08,
            BOARDS[index(key)]["name"],
            QColor(accent).lighter(145),
            size + 3,
            True,
        )
        text(
            p,
            15,
            h * 0.12,
            w - 20,
            h * 0.05,
            "精通挑战   " + key.split(".")[1],
            "#effaff",
            size,
            True,
        )
        keys = [a for a in TASKS if index(a) == index(key)]
        for j, k in enumerate(keys):
            ink = accent if k in done else "#182733"
            pane(
                p,
                w - 34 - (len(keys) - 1 - j) * 24,
                h * 0.14,
                15,
                15,
                ink,
                "#ecfbff" if k == key else "#425662",
                2,
            )
        text(p, 15, h * 0.182, w - 31, h * 0.05, describe(key), "#dceaf0", size)
        text(
            p,
            15,
            h * 0.235,
            w - 31,
            h * 0.05,
            "挑战预计达标"
            if ok
            else issue
            or ("有粒子组未接触安全格" if orphan else "达成条件    总惩罚为 0"),
            "#74f6de" if ok else "#9cb7c4",
            size,
        )
        pane(p, 1, h * 0.326, w - 2, h * 0.663)
        lines = [
            ("色彩区域", ""),
            ("基础攻击力", f"{stats['atk']:,}"),
            ("基础防御力", f"{stats['def']:,}"),
            ("粒子", ""),
            (
                "已使用粒子数",
                f"{stats['count']} / {cap[0] - stats['COST_reduce_iota_limit']}",
            ),
            ("特性槽", stats["slots"]),
            (
                "平均粒子效能",
                f"{int(avg + 0.5)}   ×{avg / 100 + 1e-8:.2f}"
                if avg is not None
                else "—",
            ),
            ("惩罚                用量 / 耐性", ""),
            ("粒子过载", bad[0]),
            ("粒子超界", bad[1]),
            ("粒子重叠", bad[2]),
            ("粒子乖离", bad[3]),
            ("虚伪错误", "∞" if orphan else 0),
            ("总惩罚", f"{'∞' if orphan else total}     {multiplier:.0%}"),
        ]
        for j, (tag, v) in enumerate(lines):
            y = h * (0.329 + 0.0469 * j)
            head = v == ""
            if not head:
                p.fillRect(
                    QRectF(7, y, w - 14, h * 0.044),
                    color("#497484", 58 if j % 2 else 37),
                )
            if j == 13:
                p.fillRect(
                    QRectF(7, y, w - 14, h * 0.044),
                    color("#e65251" if total or orphan else "#55d6c6", 50),
                )
            if 9 <= j <= 11 and cap[j - 8]:
                text(
                    p,
                    80,
                    y,
                    w - 140,
                    h * 0.044,
                    f"{req[j - 8]}/{cap[j - 8]}",
                    "#90bdce",
                    size - 1,
                    False,
                    "right",
                )
            text(
                p,
                15 if head else 24,
                y,
                w - 56,
                h * 0.05,
                tag,
                "#7c9ba9" if head else "#c2d7e2",
                size - 1 if head else size,
                head,
            )
            text(
                p,
                72,
                y,
                w - 91,
                h * 0.05,
                v,
                "#ff776c"
                if (8 <= j < 13 and v) or (j == 13 and (total or orphan))
                else "#defaff",
                size,
                True,
                "right",
            )
        p.end()


class Portrait(QWidget):
    def __init__(self):
        super().__init__()
        self.setMinimumSize(175, 228)
        self.art = self.stats = None
        self.estimate = None

    def paintEvent(self, e):
        if self.stats is None:
            return
        key, st, _ = self.stats
        b = BOARDS[index(key)]
        accent = INK[b["color"]]
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        w = self.width() - 16
        h = min((self.height() - 101), w * 1.6)
        width = min(w, h * 0.63)
        x = (self.width() - width) / 2
        y = (self.height() - h - 98) / 2
        text(p, 10, y, w, 20, "卡牌预览", "#a4becb", 13)
        y += 24
        rect = QRectF(x, y, width, h)
        g = QLinearGradient(x, y, x + width, y + h)
        g.setColorAt(0, QColor(accent).darker(165))
        g.setColorAt(0.48, QColor("#182433"))
        g.setColorAt(1, QColor("#031320"))
        p.fillRect(rect, g)
        if self.art is not None:
            p.drawPixmap(rect, self.art, QRectF(self.art.rect()))
        else:
            p.save()
            p.setClipRect(rect)
            for j in range(24):
                p.setPen(QPen(color(accent, 54), 0.8))
                p.drawLine(
                    QPointF(x - 50, y + 12 * j),
                    QPointF(x + width + 40, y + 12 * j - 85),
                )
            pts = [project(q, r, 12, (0, 0)) for q, r, c in b["map"]]
            xs, ys = zip(*pts)
            u = min(
                width * 0.78 / (max(xs) - min(xs) + 15),
                h * 0.63 / (max(ys) - min(ys) + 15),
            )
            for (q, r), (_, _, c) in zip(pts, b["map"]):
                hexagon(
                    p,
                    x + width / 2 + u * (q - (max(xs) + min(xs)) / 2),
                    y + h * 0.46 + u * (r - (max(ys) + min(ys)) / 2),
                    6.3 * u,
                    color(INK[c], 225) if c else color("#c6f9ff", 66),
                )
            p.restore()
            text(p, x, y + h - 43, width, 15, "配 方", "#aecbd8", 11, False, "center")
            text(
                p,
                x - 42,
                y + h - 28,
                width + 84,
                24,
                b["name"],
                "#f1fbff",
                13,
                True,
                "center",
            )
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(QPen(QColor(accent), 2))
        p.drawRect(rect)
        p.fillRect(QRectF(x - 4, y - 4, width * 0.6, 4), QColor(accent))
        p.fillRect(QRectF(x + width - 20, y + h, 24, 4), QColor(accent))
        y += h + 9
        for j, (s, v) in enumerate(
            [
                ("预计攻击力", f"{self.estimate[0]:,}")
                if self.estimate
                else ("基础攻击力", st["atk"]),
                ("预计防御力", f"{self.estimate[1]:,}")
                if self.estimate
                else ("基础防御力", st["def"]),
                ("卡牌范围", f"← {st['left']}    {st['right']} →"),
            ]
        ):
            p.fillRect(QRectF(8, y + j * 22, w, 20), QColor("#102330"))
            text(p, 15, y + j * 22, 96, 20, s, "#aac6d3", 13)
            text(p, 79, y + j * 22, w - 82, 20, v, "#c6f5ff", 13, True, "right")
        p.end()
