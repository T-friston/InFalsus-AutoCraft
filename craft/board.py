"""桌面编辑器和游戏内只读引导共用六边形绘制。"""

import ctypes
import math
import os

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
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
        p.setBrush(QColor("#171b23" if self.dark else "#f5f7fb"))
        p.drawRoundedRect(QRectF(self.rect()), 12, 12)
        p.setPen(QPen(QColor("#2b313d" if self.dark else "#dce2eb"), 1.7))
        for x in range(12, self.width(), 22):
            p.drawPoints([QPointF(x, y) for y in range(12, self.height(), 22)])
        u, origin = self.coords()

        def pos(pt):
            return project(*pt, u, origin)

        for a, b, c in BOARDS[self.i]["map"]:
            x, y = pos((a, b))
            if c:
                ink = INK[c]
                hexagon(p, x, y, u * 0.535, color(ink, 50), color(ink, 190), 1.3)
                p.setPen(NONE)
                p.setBrush(color(ink, 210))
                p.drawEllipse(QPointF(x, y), u * 0.085, u * 0.085)
            else:
                hexagon(
                    p,
                    x,
                    y,
                    u * 0.535,
                    QColor("#303847" if self.dark else "#e5eaf2"),
                    QColor("#434b57" if self.dark else "#d1d9e6"),
                )
        used = set()
        for n, m in enumerate(self.plan, 1):
            for pt in cells(m):
                x, y = pos(pt)
                ink = QColor(INK[m[0][0]])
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
            if u > 14:
                x, y = pos(m[1:])
                p.setFont(font(max(9, min(19, round(u * 0.37))), True))
                p.setPen(QColor("#122437" if m[0][0] == "y" else "#ffffff"))
                p.drawText(QRectF(x - u, y - u, u * 2, 2 * u), MID, str(n))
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
    ended = Signal(str)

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

    def start(self, player, plan, center, name):
        self.player = player
        self.plan = plan
        self.name = name
        self.origin = center
        self.step = 0
        self.full = False
        self.down.clear()
        player.guard()
        self.show()
        a, b, c, d = player.bounds
        if os.name == "nt":
            u = ctypes.windll.user32
            # 使用物理像素定位，支持不同系统缩放。
            u.SetWindowPos(int(self.winId()), -1, a, b, c - a, d - b, 0x0010 | 0x0040)
        self.timer.start(40)
        self.update()

    def finish(self, reason):
        self.timer.stop()
        self.hide()
        self.ended.emit(reason)

    def tick(self):
        try:
            self.player.guard()
        except (OSError, ValueError) as ex:
            self.finish(str(ex))
            return
        now = {k for k in (117, 118, 119) if self.player.u.GetAsyncKeyState(k) & 32768}
        for k in now - self.down:
            if k == 119:
                self.full = not self.full
            else:
                self.step = max(
                    0, min(len(self.plan) - 1, self.step + (1 if k == 118 else -1))
                )
            self.update()
        self.down = now

    def paintEvent(self, e):
        if not self.plan:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.scale(self.width() / 1280, self.height() / 720)
        for j, m in enumerate(self.plan):
            if j != self.step and not self.full:
                continue
            for pt in cells(m):
                x, y = project(*pt, center=self.origin)
                hexagon(
                    p,
                    x,
                    y,
                    11,
                    color(INK[m[0][0]], 145 if j == self.step else 72),
                    QColor("white") if j == self.step else QColor(INK[m[0][0]]),
                    1.6,
                )
            x, y = project(*m[1:], center=self.origin)
            p.setPen(QPen(QColor("#122337"), 1))
            p.setBrush(QColor("#ffffff"))
            p.drawEllipse(QPointF(x, y), 4, 4)
        k = self.plan[self.step][0]
        p.setBrush(color("#111827", 236))
        p.setPen(QPen(color("#91a7bc", 145), 1))
        p.drawRoundedRect(QRectF(448, 7, 519, 55), 9, 9)
        p.drawPixmap(
            QRectF(457, 12, 55, 44),
            tile_icon(k).pixmap(QSize(112, 92)),
            QRectF(0, 0, 112, 92),
        )
        p.setPen(color("#ffffff"))
        p.setFont(font(15, True))
        p.drawText(
            519,
            29,
            f"{self.name}      {self.step + 1} / {len(self.plan)}     {NAMES[k[0]]}色 {k[1]} 号",
        )
        p.setFont(font(12))
        p.setPen(color("#cdd7e8"))
        p.drawText(519, 50, "F6 上一步     F7 下一步     F8 全图     Esc 退出")
        p.end()
