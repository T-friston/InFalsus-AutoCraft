"""桌面编辑器和游戏内只读引导共用六边形绘制。"""

import ctypes
import math
import os
import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QGuiApplication,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from .model import BOARDS, COLORS, NAMES, SHAPES, cells, project

INK = dict(zip(COLORS, ["#ec5169", "#eba321", "#13b488", "#4389ec", "#9962e9"]))
MID = Qt.AlignmentFlag.AlignCenter
NONE = Qt.PenStyle.NoPen


def color(c, a=255):
    v = QColor(c)
    v.setAlpha(a)
    return v


def hexagon(p, x, y, r, fill, line=None, weight=1):
    p.setPen(QPen(line, weight) if line else NONE)
    p.setBrush(fill)
    p.drawPolygon(
        QPolygonF(
            [
                QPointF(
                    x + r * math.cos(j * math.pi / 3), y + r * math.sin(j * math.pi / 3)
                )
                for j in range(6)
            ]
        )
    )


def font(n, bold=False):
    f = QFont("Microsoft YaHei UI")
    f.setPixelSize(n)
    f.setBold(bold)
    return f


def symbol(name, ink):
    # 矢量图标，缩放后仍保持清晰
    pix = QPixmap(72, 72)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(3, 3)
    pen = QPen(
        QColor(ink),
        1.75,
        Qt.PenStyle.SolidLine,
        Qt.PenCapStyle.RoundCap,
        Qt.PenJoinStyle.RoundJoin,
    )
    p.setPen(pen)
    if name == "logo":
        for x, y, c in [(7, 7, "#33c4ba"), (16, 12, "#3379ed"), (7, 17, "#7768ee")]:
            hexagon(p, x, y, 5.55, QColor(c))
    if name == "gear":
        p.drawEllipse(QPointF(12, 12), 3, 3)
        for k in range(8):
            p.drawLine(12, 3, 12, 5)
            p.translate(12, 12)
            p.rotate(45)
            p.translate(-12, -12)
        p.drawEllipse(QPointF(12, 12), 7, 7)
    if name == "grid":
        for x, y in [(8, 7.5), (15.8, 12), (8, 16.5)]:
            hexagon(p, x, y, 5, Qt.GlobalColor.transparent, QColor(ink), 1.6)
    if name == "moon":
        path = QPainterPath()
        path.moveTo(12, 3)
        path.cubicTo(0, 4, 1, 22, 13, 21)
        path.cubicTo(16, 21, 20, 19, 21, 15)
        path.cubicTo(13, 18, 8, 9, 12, 3)
        p.drawPath(path)
    if name == "sun":
        p.drawEllipse(QPointF(12, 12), 4.3, 4.3)
        for k in range(8):
            p.drawLine(12, 2, 12, 5)
            p.translate(12, 12)
            p.rotate(45)
            p.translate(-12, -12)
    if name == "drag":
        for x in [9, 15]:
            for y in [6, 12, 18]:
                p.drawPoint(x, y)
    if name == "check":
        for y in [6, 12, 18]:
            p.drawLine(11, y, 21, y)
            p.drawPolyline(
                QPolygonF([QPointF(2, y), QPointF(4, y + 2), QPointF(7, y - 2)])
            )
    if name == "screen":
        p.drawRoundedRect(QRectF(2, 4, 20, 14), 2, 2)
        p.drawLine(9, 21, 15, 21)
        p.drawLine(12, 18, 12, 21)
        p.drawLine(8, 11, 16, 11)
        p.drawLine(12, 7, 12, 15)
    if name == "play":
        p.setBrush(QColor(ink))
        p.drawPolygon(QPolygonF([QPointF(6, 4), QPointF(19, 12), QPointF(6, 20)]))
    p.end()
    return QIcon(pix)


def tile_icon(k):
    pix = QPixmap(112, 92)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(2, 2)
    pts = [project(x, y, 10, (0, 0)) for x, y in SHAPES[k]]
    xs, ys = zip(*pts)
    s = min(1.25, 50 / (max(xs) - min(xs) + 13), 42 / (max(ys) - min(ys) + 13))
    cx = 28 - (min(xs) + max(xs)) * s / 2
    cy = 23 - (min(ys) + max(ys)) * s / 2
    for x, y in pts:
        hexagon(p, cx + x * s, cy + y * s, 5.4 * s, QColor(INK[k[0]]))
    p.setBrush(QColor("#ffffff"))
    p.setPen(QPen(QColor("#323955"), 0.7))
    p.drawEllipse(QPointF(cx, cy), 2, 2)
    p.end()
    return QIcon(pix)


class Board(QWidget):
    changed = Signal(list)
    trial = Signal(object)

    def __init__(self, editable=False):
        super().__init__()
        self.dark = False
        self.editable = editable
        self.i = 0
        self.plan = []
        self.hint = self.cursor_hex = self.drag = None
        self.piece = "r1"
        self.home()
        self.setMinimumSize(250, 165)
        if editable:
            self.setMouseTracking(True)
            self.setCursor(Qt.CursorShape.CrossCursor)

    def home(self):
        self.zoom = 1.0
        self.offset = QPointF()
        self.update()

    def load(self, i, plan):
        if i != self.i:
            self.home()
        self.i = i
        self.plan = plan
        self.hint = None
        self.cursor_hex = None
        self.update()

    def coords(self):
        pts = [
            (q, -(r + q / 2) * 2 / math.sqrt(3)) for q, r, _ in BOARDS[self.i]["map"]
        ]
        xs, ys = zip(*pts)
        unit = (
            min(
                (self.width() - 38) / (max(xs) - min(xs) + 2),
                (self.height() - 34) / (max(ys) - min(ys) + 2),
            )
            * self.zoom
        )
        return unit, (
            self.width() / 2 + self.offset.x() - unit * (max(xs) + min(xs)) / 2,
            self.height() / 2 + self.offset.y() - unit * (max(ys) + min(ys)) / 2,
        )

    def point(self, ev):
        u, (x, y) = self.coords()
        a = (ev.position().x() - x) / u
        b = (y - ev.position().y()) * math.sqrt(3) / (2 * u) - a / 2
        return min(
            (
                (q, r)
                for q in (math.floor(a), math.ceil(a))
                for r in (math.floor(b), math.ceil(b))
            ),
            key=lambda t: (t[0] - a) ** 2 + (t[1] - b) ** 2 + (t[0] - a) * (t[1] - b),
        )

    def valid(self, pt):
        return any(
            abs(x - pt[0]) <= 5 and abs(y - pt[1]) <= 5
            for x, y, _ in BOARDS[self.i]["map"]
        )

    def wheelEvent(self, e):
        self.zoom = min(
            4, max(0.5, self.zoom * (1.12 if e.angleDelta().y() > 0 else 1 / 1.12))
        )
        self.update()

    def mouseMoveEvent(self, e):
        if self.drag is not None:
            self.offset = e.position() - self.drag
        elif self.editable:
            pt = self.point(e)
            if pt == self.cursor_hex:
                return
            self.cursor_hex = pt if self.valid(pt) else None
            self.trial.emit((self.piece, *pt) if self.cursor_hex else None)
        self.update()

    def leaveEvent(self, e):
        self.cursor_hex = None
        self.trial.emit(None)
        self.update()

    def mouseReleaseEvent(self, e):
        self.drag = None

    def mousePressEvent(self, e):
        pt = self.point(e)
        if e.button() == Qt.MouseButton.MiddleButton:
            self.drag = e.position() - self.offset
        elif (
            self.editable
            and e.button() == Qt.MouseButton.LeftButton
            and len(self.plan) < 60
            and self.valid(pt)
        ):
            self.changed.emit([*self.plan, (self.piece, *pt)])
        elif self.editable and e.button() == Qt.MouseButton.RightButton:
            for j in reversed(range(len(self.plan))):
                if pt in cells(self.plan[j]) or pt == tuple(self.plan[j][1:]):
                    self.changed.emit(self.plan[:j] + self.plan[j + 1 :])
                    return

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(NONE)
        if self.editable and self.dark:
            grad = QRadialGradient(
                self.width() / 2,
                self.height() * 0.85,
                max(self.height(), self.width()) * 0.7,
            )
            grad.setColorAt(0, QColor("#122734"))
            grad.setColorAt(1, QColor("#040d16"))
            p.fillRect(self.rect(), grad)
        p.setBrush(QColor("#171b23" if self.dark else "#f5f7fb"))
        if not (self.editable and self.dark):
            p.drawRoundedRect(QRectF(self.rect()), 12, 12)
        p.setPen(QPen(QColor("#2b313d" if self.dark else "#dce2eb"), 1.7))
        for x in range(12, self.width() if not self.editable else 0, 22):
            p.drawPoints([QPointF(x, y) for y in range(12, self.height(), 22)])
        u, origin = self.coords()

        def pos(pt):
            return project(*pt, u, origin)

        if self.editable:
            p.setPen(QPen(color("#365768" if self.dark else "#95adbe", 65), 0.8))
            p.setBrush(Qt.BrushStyle.NoBrush)
            step = 2 * u / math.sqrt(3)
            for q in range(
                math.floor(-origin[0] / u) - 1,
                math.ceil((self.width() - origin[0]) / u) + 1,
            ):
                for j in range(-1, math.ceil(self.height() / step) + 1):
                    hexagon(
                        p,
                        origin[0] + q * u,
                        (origin[1] - q * step / 2) % step + j * step,
                        0.619 * u,
                        Qt.BrushStyle.NoBrush,
                        color("#355567" if self.dark else "#adc3d5", 64),
                        0.9,
                    )
        for a, b, c in BOARDS[self.i]["map"]:
            x, y = pos((a, b))
            if c:
                ink = INK[c]
                if self.editable:
                    grad = QRadialGradient(x, y, u * 0.64)
                    grad.setColorAt(
                        0, QColor(ink).darker(410) if self.dark else color(ink, 45)
                    )
                    grad.setColorAt(
                        1, QColor(ink).darker(195) if self.dark else color(ink, 110)
                    )
                    hexagon(p, x, y, u * 0.625, grad, color(ink, 176), 1)
                else:
                    hexagon(p, x, y, u * 0.535, color(ink, 50), color(ink, 190), 1.3)
                p.setPen(NONE)
                p.setBrush(color(ink, 210))
                if self.editable and u >= 15:
                    p.setPen(QPen(color(ink, 172), max(0.9, u * 0.042)))
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    motif = "rygbp".index(c)
                    for a in range(3 + motif):
                        ang = a * 2 * math.pi / (3 + motif)
                        p.drawLine(
                            QPointF(
                                x + u * 0.095 * math.cos(ang),
                                y + u * 0.095 * math.sin(ang),
                            ),
                            QPointF(
                                x + u * 0.237 * math.cos(ang + 0.6),
                                y + u * 0.237 * math.sin(ang + 0.6),
                            ),
                        )
                else:
                    p.drawEllipse(QPointF(x, y), u * 0.085, u * 0.085)
            else:
                hexagon(
                    p,
                    x,
                    y,
                    u * (0.621 if self.editable else 0.535),
                    QColor("#213540" if self.dark else "#e5eaf2"),
                    QColor("#434b57" if self.dark else "#d1d9e6"),
                )
        used = set()
        for n, m in enumerate(self.plan, 1):
            points = cells(m)
            ink = QColor(INK[m[0][0]])
            if self.editable:
                # 同一颗粒子内部相邻格有连桥，方便看清取放边界。
                for q, r in points:
                    for dq, dr in ((1, 0), (1, -1), (0, 1)):
                        neighbor = q + dq, r + dr
                        if neighbor in points:
                            a, b = QPointF(*pos((q, r))), QPointF(*pos(neighbor))
                            p.setPen(QPen(ink.lighter(135), u * 0.52))
                            p.drawLine(a, b)
                            p.setPen(QPen(ink.darker(166), u * 0.43))
                            p.drawLine(a, b)
            for pt in points:
                x, y = pos(pt)
                if self.editable:
                    grad = QRadialGradient(x, y, 0.65 * u)
                    grad.setColorAt(0, ink.lighter(125))
                    grad.setColorAt(0.74, ink.darker(190))
                    grad.setColorAt(1, ink)
                    hexagon(p, x, y, u * 0.612, grad, ink.lighter(135), 1.3)
                else:
                    hexagon(p, x, y, u * 0.535, ink, ink.darker(117))
                if pt in used:
                    hexagon(
                        p,
                        x,
                        y,
                        u * 0.38,
                        Qt.GlobalColor.transparent,
                        QColor("white"),
                        2,
                    )
                used.add(pt)
            if self.editable:
                for pt in points:
                    x, y = pos(pt)
                    p.setPen(NONE)
                    p.setBrush(color("#ffffff", 218))
                    p.drawEllipse(QPointF(x, y), u * 0.058, u * 0.058)
            if not self.editable and u > 14:
                x, y = pos(m[1:])
                p.setFont(font(max(9, min(19, round(u * 0.37))), True))
                p.setPen(QColor("#122437" if m[0][0] == "y" else "#ffffff"))
                p.drawText(QRectF(x - u, y - u, u * 2, 2 * u), MID, str(n))
        if self.editable and u >= 12:
            mapping = {(a, b): c for a, b, c in BOARDS[self.i]["map"]}
            occupied = {(a, b, m[0][0]) for m in self.plan for a, b in cells(m)}
            for zone, bonus in BOARDS[self.i]["zones"]:
                c = mapping[tuple(zone[0])]
                count = sum((a, b, mapping[a, b]) in occupied for a, b in zone)
                pts = [pos(pair) for pair in zone]
                x = sum(a for a, b in pts) / len(pts)
                y = sum(b for a, b in pts) / len(pts)
                x, y = min(pts, key=lambda a: (a[0] - x) ** 2 + (a[1] - y) ** 2)
                w = min(68, max(36, u * 2.12))
                h = max(13, min(23, 0.77 * u))
                p.setPen(QPen(QColor(INK[c]).lighter(115), 1))
                p.setBrush(
                    color(INK[c], 238) if count == len(zone) else color("#07111f", 229)
                )
                p.drawRect(QRectF(x - w / 2, y - h / 2, w, h))
                p.setFont(font(int(h * 0.71), True))
                p.setPen(color("#f0faff"))
                p.drawText(
                    QRectF(x - w / 2, y - h / 2, w, h), MID, f"{count}/{len(zone)}"
                )
        for m in [
            self.hint,
            (self.piece, *self.cursor_hex) if self.cursor_hex else None,
        ]:
            if not m:
                continue
            for pt in cells(m):
                x, y = pos(pt)
                ink = INK[m[0][0]]
                hexagon(
                    p,
                    x,
                    y,
                    u * 0.55,
                    color(ink, 88),
                    QColor("#ffffff" if self.dark else "#173450"),
                    2,
                )
            x, y = pos(m[1:])
            p.setBrush(QColor("white"))
            p.setPen(QPen(QColor("#1d3346"), 2))
            p.drawEllipse(QPointF(x, y), 5, 5)
        p.end()


class Guide(QWidget):
    def __init__(self):
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.WindowTransparentForInput
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        for attr in [
            Qt.WidgetAttribute.WA_TranslucentBackground,
            Qt.WidgetAttribute.WA_ShowWithoutActivating,
            Qt.WidgetAttribute.WA_TransparentForMouseEvents,
        ]:
            self.setAttribute(attr)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        self.step = 0
        self.full = False
        self.down = set()
        self.plan = []

        self.key = ""
        self.bounds = ()
        self.paused = False

    def begin(self, stop):
        self.stop = stop
        self.key = ""
        self.bounds = ()
        self.escape_since = None
        self.down.clear()
        self.paused = self.full = False
        self.step = 0
        self.timer.start(40)

    def present(self, frame):
        if not self.timer.isActive() or self.stop.is_set():
            return
        self.name = frame.text
        if not frame.bounds or self.paused or not self.foreground():
            self.hide()
            return
        if frame.pose:
            if frame.key != self.key:
                self.step = 0
                self.key = frame.key
            self.origin = (frame.pose.x, frame.pose.y)
            self.unit = frame.pose.unit
        self.plan = frame.plan
        self.step = (
            min(self.step, max(0, len(self.plan) - 1)) if self.plan else self.step
        )
        if not self.isVisible() or frame.bounds != self.bounds:
            self.bounds = frame.bounds
            a, b, c, d = frame.bounds
            # 游戏报告物理像素，Qt 的窗体和画布使用逻辑像素。先同步两者，
            # 再用原生坐标微调位置，避免高 DPI 下只显示默认 640×480 的画布。
            if os.name == "nt":
                screens = QGuiApplication.screens()

                def overlap(screen):
                    g, ratio = screen.geometry(), screen.devicePixelRatio()
                    return max(
                        0, min(c, g.x() + g.width() * ratio) - max(a, g.x())
                    ) * max(0, min(d, g.y() + g.height() * ratio) - max(b, g.y()))

                screen = max(screens, key=overlap)
                self.setScreen(screen)
                g, ratio = screen.geometry(), screen.devicePixelRatio()
                self.setGeometry(
                    g.x() + round((a - g.x()) / ratio),
                    g.y() + round((b - g.y()) / ratio),
                    round((c - a) / ratio),
                    round((d - b) / ratio),
                )
                u = ctypes.windll.user32
                handle = ctypes.c_void_p(int(self.winId()))
                # 忽略自身半透明图层，避免提示干扰下一帧的棋盘定位。
                u.SetWindowDisplayAffinity(handle, 0x11)
                self.show()
                u.SetWindowPos(
                    handle, ctypes.c_void_p(-1), a, b, c - a, d - b, 0x0010 | 0x0040
                )
            else:
                self.setGeometry(a, b, c - a, d - b)
                self.show()
        self.update()

    def finish(self):
        self.timer.stop()
        self.hide()
        self.plan = []

    def foreground(self):
        if os.name != "nt":
            return False
        u = ctypes.windll.user32
        h = u.FindWindowW("UnityWndClass", "In Falsus")
        return bool(h and u.GetForegroundWindow() == h and not u.IsIconic(h))

    def tick(self):
        if self.stop.is_set():
            self.finish()
            return
        if not self.foreground():
            self.hide()
            self.down.clear()
            self.escape_since = None
            return
        u = ctypes.windll.user32
        now = {k for k in (27, 117, 118, 119, 120) if u.GetAsyncKeyState(k) & 32768}
        if 27 in now:
            if self.escape_since is None:
                self.escape_since = time.monotonic()
            elif time.monotonic() - self.escape_since >= 0.7:
                self.stop.set()
                self.finish()
                return
        else:
            self.escape_since = None
        for k in now - self.down - {27}:
            if k == 120:
                self.paused = not self.paused
                self.hide()
            elif k == 119:
                self.full = not self.full
            elif self.plan:
                self.step = max(
                    0, min(len(self.plan) - 1, self.step + (1 if k == 118 else -1))
                )
            self.update()
        self.down = now

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(self.width() / 1280, self.height() / 720)
        if not self.plan:
            p.setBrush(color("#061722", 232))
            p.setPen(QPen(color("#8ccede", 180), 1))
            p.drawRoundedRect(QRectF(328, 4, 624, 36), 4, 4)
            p.setPen(color("#dcf8ff"))
            p.setFont(font(14, True))
            p.drawText(QRectF(328, 4, 624, 36), MID, self.name + "    ·    F9 隐藏")
            p.end()
            return
        p.save()
        p.setClipRect(QRectF(230, 55, 838, 503))
        for j, m in enumerate(self.plan):
            if j != self.step and not self.full:
                continue
            for pt in cells(m):
                x, y = project(*pt, unit=self.unit, center=self.origin)
                hexagon(
                    p,
                    x,
                    y,
                    self.unit * 0.562,
                    color(INK[m[0][0]], 145 if j == self.step else 72),
                    QColor("white") if j == self.step else QColor(INK[m[0][0]]),
                    1.6,
                )
            x, y = project(*m[1:], unit=self.unit, center=self.origin)
            p.setPen(QPen(QColor("#122337"), 1))
            p.setBrush(QColor("#ffffff"))
            p.drawEllipse(QPointF(x, y), 4, 4)
        p.restore()
        k = self.plan[self.step][0]
        p.setBrush(color("#111827", 236))
        p.setPen(QPen(color("#91a7bc", 145), 1))
        p.drawRoundedRect(QRectF(431, 5, 598, 55), 9, 9)
        p.drawPixmap(
            QRectF(442, 10, 55, 44),
            tile_icon(k).pixmap(QSize(112, 92)),
            QRectF(0, 0, 112, 92),
        )
        p.setPen(color("#ffffff"))
        p.setFont(font(15, True))
        p.drawText(
            504,
            29,
            f"{self.name}      {self.step + 1} / {len(self.plan)}     {NAMES[k[0]]}色 {k[1]} 号",
        )
        p.setFont(font(12))
        p.setPen(color("#cdd7e8"))
        p.drawText(
            504,
            48,
            "F6 上一步     F7 下一步     F8 全图     F9 隐藏 / 显示     长按 Esc 退出",
        )
        p.end()
