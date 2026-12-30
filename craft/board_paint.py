"""工坊编辑画布。只根据当前帧计算占用、警示和色区计数。"""

from collections import defaultdict
from functools import lru_cache
from math import ceil, sqrt

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QLinearGradient,
    QPainterPath,
    QPainterPathStroker,
    QPen,
    QPolygonF,
    QRadialGradient,
    QTransform,
)

from .model import COLORS, SHAPES, cells

_LIGHT = dict(zip(COLORS, ("#b81841", "#a36200", "#00765f", "#0062ae", "#752ab2")))
_DARK = dict(zip(COLORS, ("#ff526b", "#fbe653", "#28f1b1", "#26d8ff", "#ea75ff")))
_CORNERS = ((2, 0), (1, 1), (-1, 1), (-2, 0), (-1, -1), (1, -1))


@lru_cache(4)
def _grid(columns, rows):
    # 一次描完整片底纹，鼠标每移动一格不必重算数千个六边形的顶点。
    cell = QPainterPath()
    cell.addPolygon(QPolygonF([QPointF(x / 3, y / sqrt(3)) for x, y in _CORNERS]))
    cell.closeSubpath()
    cell = QTransform.fromScale(0.925, 0.925).map(cell)
    grid = QPainterPath()
    for x in range(-2, columns + 1):
        for y in range(-1, rows + 2):
            grid.addPath(cell.translated(x, (2 * y - x % 2) / sqrt(3)))
    return grid


def paint_grid(p, size, u, origin, dark):
    if u < 7:
        return
    step = 2 * u / sqrt(3)
    x, y = origin[0] % (2 * u), origin[1] % step
    grid = _grid(ceil(size.width() / u), ceil(size.height() / step))
    path = QTransform().translate(x, y).scale(u, u).map(grid)
    line = QColor("#355567" if dark else "#adc3d5")
    line.setAlpha(60)
    p.strokePath(path, QPen(line, 0.8))


@lru_cache(None)
def footprint(piece):
    """用整数顶点消掉共边，再整体内缩。蓝 8 等空心形状保留内孔。"""
    path = QPainterPath()
    for q, r in SHAPES[piece]:
        path.addPolygon(
            QPolygonF([QPointF(3 * q + dx, -2 * r - q + dy) for dx, dy in _CORNERS])
        )
        path.closeSubpath()
    # 在较大坐标下做布尔运算，避免小尺寸的凹角被舍入，再按当前格距缩放。
    shape = QTransform.fromScale(100 / 3, 100 / sqrt(3)).map(path.simplified())
    margin = QPainterPathStroker()
    margin.setWidth(21)
    margin.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    inside = shape.subtracted(margin.createStroke(shape))
    return QTransform.fromScale(0.01, 0.01).map(inside)


def _pen(ink, width, style=Qt.PenStyle.SolidLine):
    return QPen(ink, width, style, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)


def _piece(p, move, pos, u, dark, mode):
    key, q, r = move
    center = pos((q, r))
    path = (
        QTransform().translate(center.x(), center.y()).scale(u, u).map(footprint(key))
    )
    ink = QColor((_DARK if dark else _LIGHT)[key[0]])
    rim = min(4, max(0.75, 0.087 * u))
    contrast = QColor("#f6fbff" if dark else "#0b1d34")
    if mode == "hint":
        ink.setAlpha(62)
        p.fillPath(path, ink)
        p.strokePath(path, _pen(contrast, rim, Qt.PenStyle.DotLine))
        return

    preview = mode == "preview"
    if not preview:
        # 隔开相邻粒子的描边，但不切断同一颗内部的连接。
        p.strokePath(
            path, _pen(QColor("#07101c" if dark else "#ffffff"), rim + u * 0.12)
        )
    bounds = path.boundingRect()
    fill = QLinearGradient(bounds.topLeft(), bounds.bottomLeft())
    for stop, shade in (
        (0, ink.darker(200) if dark else ink.lighter(155)),
        (1, ink.darker(395) if dark else ink.lighter(115)),
    ):
        shade.setAlpha(115 if preview else 255)
        fill.setColorAt(stop, shade)
    p.fillPath(path, fill)
    p.strokePath(path, _pen(ink, rim))
    if mode == "hover":
        p.strokePath(path, _pen(contrast, rim * 0.67))
    elif preview:
        p.strokePath(path, _pen(contrast, rim, Qt.PenStyle.DashLine))
    # 亮点标记实际占用的格心，不在中空粒子的定位点额外画一格。
    p.setPen(Qt.PenStyle.NoPen)
    for pt in cells(move):
        at = pos(pt)
        radius = u * 0.32
        glow = QRadialGradient(at, radius)
        glow.setColorAt(0, QColor("#ffffff"))
        glow.setColorAt(0.16, QColor("#edffff"))
        glow.setColorAt(0.36, ink.lighter(117))
        glow.setColorAt(1, Qt.GlobalColor.transparent)
        p.setBrush(glow)
        p.drawEllipse(at, radius, radius)


def _warning(p, at, u, outside, overlap):
    """越界画橙色斜纹，重叠画带深色底的叉。两者可出现在同一格。"""
    p.save()
    p.translate(at)
    p.scale(u, u)
    if outside:
        # 标记只占格心，即使整颗超界也保留原有连桥和外轮廓。
        amber = QColor("#ffb737")
        p.setPen(_pen(amber, 0.075) if overlap else Qt.PenStyle.NoPen)
        p.setBrush(QColor("#471d06"))
        p.drawEllipse(QPointF(), 0.37, 0.37)
        p.setPen(_pen(amber, 0.085))
        for d in (-0.28, 0, 0.28):
            half = 0.24 if not d else 0.16
            x = d / 2
            p.drawLine(QPointF(x - half, x + half), QPointF(x + half, x - half))
    if overlap:
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#30091f"))
        p.drawEllipse(QPointF(), 0.32, 0.32)
        p.setPen(_pen(QColor("#ff719a"), 0.12))
        for d in (-0.16, 0.16):
            p.drawLine(QPointF(-0.16, d), QPointF(0.16, -d))
    p.restore()


def _badge(points, width, height, taken, pos, u):
    choices = [pos(pt) for pt in points]
    center = sum(choices, QPointF()) / len(points)
    choices.sort(key=lambda pt: (pt - center).manhattanLength())
    # 优先保持在色区内。单格色区发生冲突时，向旁边挪出小叉和斜纹。
    dx, dy = width / 2 + u * 0.4, height / 2 + u * 0.4
    anchor = choices[0]
    box = QRectF(0, 0, width, height)
    for pt in choices:
        box.moveCenter(pt)
        if not any(box.intersects(b) for b in taken):
            return box
    for y in (-dy, dy, 0, -2 * dy, 2 * dy, -3 * dy, 3 * dy):
        for x in (0, -dx, dx, -2 * dx, 2 * dx):
            box.moveCenter(anchor + QPointF(x, y))
            if not any(box.intersects(b) for b in taken):
                return box
    box.moveCenter(anchor)
    return box


def _counts(p, board, mapping, occupied, marked, pos, u, dark, hidden):
    if u < 8:
        return
    font = QFont("Microsoft YaHei UI")
    font.setPixelSize(max(8, min(16, round(0.48 * u))))
    font.setBold(True)
    p.setFont(font)
    height = font.pixelSize() + 4
    reserved = []
    for pt in marked:
        marker = QRectF(0, 0, u * 0.72, u * 0.72)
        marker.moveCenter(pos(pt))
        reserved.append(marker)
    for zone, _ in board["zones"]:
        points = [tuple(pair) for pair in zone]
        if any(pt in hidden for pt in points):
            continue
        hue = mapping[points[0]]
        count = sum(mapping[pt] in occupied.get(pt, ()) for pt in points)
        complete = count == len(zone)
        ink = QColor((_DARK if dark else _LIGHT)[hue])
        width = p.fontMetrics().horizontalAdvance(f"{len(zone)}/{len(zone)}") + 10
        size = _badge(points, width, height, reserved, pos, u)
        reserved.append(size.adjusted(-1, -1, 1, 1))
        p.setPen(_pen(ink, 1))
        p.setBrush(ink if complete else QColor("#101d30" if dark else "#ffffff"))
        p.drawRoundedRect(size, 2, 2)
        p.setPen(
            QColor("#101d30" if dark else "#ffffff")
            if complete
            else QColor("#eefaff" if dark else "#14283c")
        )
        p.drawText(size, Qt.AlignmentFlag.AlignCenter, f"{count}/{len(zone)}")


def paint_editor(
    p, board, plan, u, origin, dark, hint, preview, moving, hover, *, hidden=()
):
    def pos(pt):
        q, r = pt
        return QPointF(origin[0] + q * u, origin[1] - (2 * r + q) * u / sqrt(3))

    # 有有效落点时才用拟放的新位置替代原粒子。按索引排除，保留同位置副本。
    visible = [(j, m) for j, m in enumerate(plan) if preview is None or j != moving]
    layers = [(m, "placed") for j, m in visible if j != hover]
    layers += [(m, "hover") for j, m in visible if j == hover]
    if preview is not None:
        layers.append((preview, "preview"))
    mapping = {(q, r): c for q, r, c in board["map"]}
    occupied = defaultdict(list)
    for m, mode in layers:
        _piece(p, m, pos, u, dark, mode)
        for pt in cells(m):
            occupied[pt].append(m[0][0])
    if hint:
        _piece(p, hint, pos, u, dark, "hint")
    marked = set()
    for pt, colors in occupied.items():
        outside, overlap = pt not in mapping or pt in hidden, len(colors) > 1
        if outside or overlap:
            _warning(p, pos(pt), u, outside, overlap)
            marked.add(pt)
    if hint:
        anchor = tuple(hint[1:])
        marked.add(anchor)
        # 即使蓝 8 的中心不占格，也要明确提示锚点。
        if not preview or tuple(preview[1:]) != anchor:
            p.setPen(_pen(QColor("#0a2030"), 1.6))
            p.setBrush(QColor("white"))
            radius = max(3, min(7, u * 0.16))
            p.drawEllipse(pos(anchor), radius, radius)
    _counts(p, board, mapping, occupied, marked, pos, u, dark, hidden)
