"""Página de um controle: desenho ao vivo (botões, gatilhos e analógicos em %) e ajustes do DualSense."""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QTransform
from PySide6.QtWidgets import QHBoxLayout, QSlider, QVBoxLayout, QWidget

from .. import gamepad as gp
from .pages import page_base, section
from .widgets import ChipGroup, ColorButton, ThemedWidget, button, label

W, H = 1000.0, 620.0

PS_FACE = {"north": ("△", "#3DDC97"), "east": ("○", "#FF5D73"), "south": ("✕", "#5FA8FF"), "west": ("□", "#FF8AD8")}
XB_FACE = {"north": ("Y", "#FFC83D"), "east": ("B", "#FF5D5D"), "south": ("A", "#4DD67A"), "west": ("X", "#4DA3FF")}

NAMES = {
    "ps": {"south": "✕", "east": "○", "west": "□", "north": "△", "l1": "L1", "r1": "R1", "l2b": "L2", "r2b": "R2",
           "select": "Create", "start": "Options", "l3": "L3", "r3": "R3", "home": "PS", "touch": "Touchpad",
           "mute": "Mudo", "up": "↑", "down": "↓", "left": "←", "right": "→", "fn_l": "Fn esq.", "fn_r": "Fn dir.",
           "paddle_l": "Pá esq.", "paddle_r": "Pá dir."},
    "xbox": {"south": "A", "east": "B", "west": "X", "north": "Y", "l1": "LB", "r1": "RB", "l2b": "LT", "r2b": "RT",
             "select": "View", "start": "Menu", "l3": "LS", "r3": "RS", "home": "Xbox", "up": "↑", "down": "↓",
             "left": "←", "right": "→"},
    "generic": {"up": "↑", "down": "↓", "left": "←", "right": "→"},
}


def style_of(pad) -> str:
    return "ps" if pad.family in ("ps5", "ps4") else "xbox" if pad.family == "xbox" else "generic"


class PadView(QWidget, ThemedWidget):
    """Desenho do controle em escala: acende o que está apertado e mostra as porcentagens."""

    def __init__(self) -> None:
        super().__init__()
        self.pad = None
        self.setMinimumHeight(540)
        self.setObjectName("clear")

    def set_pad(self, pad) -> None:
        self.pad = pad
        self.update()

    # -- ajudantes -------------------------------------------------------------------------
    def _grad(self, r: QRectF) -> QLinearGradient:
        p = self.palette_
        g = QLinearGradient(r.topLeft(), r.topRight())
        g.setColorAt(0, QColor(p.accent))
        g.setColorAt(1, QColor(p.amber))
        return g

    def _key(self, g: QPainter, r: QRectF, on: bool, text: str = "", radius: float | None = None,
             color: str | None = None, font: int = 20) -> None:
        p = self.palette_
        rad = r.height() / 2 if radius is None else radius
        if on:
            g.setPen(QPen(QColor(p.text), 2))
            g.setBrush(QColor(color) if color else self._grad(r))
        else:
            g.setPen(QPen(QColor(color) if color else QColor(p.tint(.7, p.accent)), 2))
            g.setBrush(QColor(p.bg))
        g.drawRoundedRect(r, rad, rad)
        if text:
            g.setPen(QColor("#FFFFFF") if on else QColor(color or p.text))
            f = QFont(self.font())
            f.setPixelSize(font)
            f.setBold(True)
            g.setFont(f)
            g.drawText(r, Qt.AlignCenter, text)

    def _text(self, g: QPainter, r: QRectF, text: str, px: int = 18, color: str | None = None,
              align=Qt.AlignCenter, bold: bool = True) -> None:
        f = QFont(self.font())
        f.setPixelSize(px)
        f.setBold(bold)
        g.setFont(f)
        g.setPen(QColor(color or self.palette_.text))
        g.drawText(r, align, text)

    def _trigger(self, g: QPainter, r: QRectF, value: float, name: str) -> None:
        p = self.palette_
        g.setPen(QPen(QColor(p.tint(.7, p.accent)), 2))
        g.setBrush(QColor(p.bg))
        g.drawRoundedRect(r, 14, 14)
        if value > 0.005:
            fill = QRectF(r.x(), r.y(), r.width() * value, r.height())
            path = QPainterPath()
            path.addRoundedRect(r, 14, 14)
            g.save()
            g.setClipPath(path)
            g.setPen(Qt.NoPen)
            g.setBrush(self._grad(r))
            g.drawRect(fill)
            g.restore()
        self._text(g, r, f"{name}  {round(value * 100)}%", 20, "#FFFFFF" if value > .5 else p.text)

    def _stick(self, g: QPainter, c: QPointF, x: float, y: float, pressed: bool, name: str) -> None:
        p = self.palette_
        rad = 58
        ring = QRectF(c.x() - rad, c.y() - rad, rad * 2, rad * 2)
        g.setPen(QPen(QColor(p.accent) if pressed else QColor(p.tint(.7, p.accent)), 3 if pressed else 2))
        g.setBrush(QColor(p.tint(.25, p.accent)) if pressed else QColor(p.bg))
        g.drawEllipse(ring)
        g.setPen(QPen(QColor(p.tint(.25, p.text)), 1, Qt.DashLine))
        g.drawLine(QPointF(c.x() - rad + 8, c.y()), QPointF(c.x() + rad - 8, c.y()))
        g.drawLine(QPointF(c.x(), c.y() - rad + 8), QPointF(c.x(), c.y() + rad - 8))
        mag = min(1.0, math.hypot(x, y))
        dot = QPointF(c.x() + x * (rad - 18), c.y() + y * (rad - 18))
        r = QRectF(dot.x() - 18, dot.y() - 18, 36, 36)
        g.setPen(QPen(QColor(p.text), 2))
        g.setBrush(self._grad(r) if mag > 0.08 or pressed else QColor(p.raised))
        g.drawEllipse(r)
        self._text(g, QRectF(c.x() - 80, c.y() + rad + 4, 160, 26), f"{name}  {round(mag * 100)}%", 17)

    def _dpad(self, g: QPainter, c: QPointF, b: set[str], ps: bool = False) -> None:
        """Cruz do D-pad. No PlayStation as setas são separadas e apontadas para o centro."""
        p = self.palette_
        for name, ang, arrow in (("up", 0, "▲"), ("right", 90, "▶"), ("down", 180, "▼"), ("left", 270, "◀")):
            g.save()
            g.translate(c)
            g.rotate(ang)
            arm = QPainterPath()
            if ps:
                arm.moveTo(-17, -62)
                arm.lineTo(17, -62)
                arm.quadTo(20, -62, 20, -58)
                arm.lineTo(20, -24)
                arm.lineTo(0, -6)
                arm.lineTo(-20, -24)
                arm.lineTo(-20, -58)
                arm.quadTo(-20, -62, -17, -62)
            else:
                arm.addRoundedRect(QRectF(-17, -50, 34, 40), 6, 6)
            on = name in b
            g.setPen(QPen(QColor(p.text) if on else QColor("#9AA6B2"), 2))
            g.setBrush(self._grad(QRectF(-20, -62, 40, 60)) if on else QColor("#10141A"))
            g.drawPath(arm)
            g.restore()
        if not ps:
            g.setPen(Qt.NoPen)
            g.setBrush(QColor("#10141A"))
            g.drawRect(QRectF(c.x() - 17, c.y() - 17, 34, 34))

    # -- corpos (vista de frente, coordenadas 1000 x 620; só a metade direita, espelhada) ----------
    PS_HALF = [((580, 112), (650, 104), (720, 100)), ((800, 96), (868, 110), (898, 158)),
               ((928, 205), (942, 290), (957, 380)), ((976, 488), (986, 572), (932, 598)),
               ((882, 620), (836, 590), (812, 536)), ((787, 482), (760, 452), (700, 450)),
               ((640, 448), (560, 468), (500, 468))]
    XB_HALF = [((560, 148), (606, 136), (664, 118)), ((744, 94), (832, 100), (872, 150)),
               ((912, 200), (936, 290), (950, 380)), ((968, 476), (962, 556), (908, 582)),
               ((862, 602), (822, 576), (792, 532)), ((754, 476), (704, 452), (624, 456)),
               ((572, 458), (540, 472), (500, 472))]

    @staticmethod
    def _mirror_path(half, top: float) -> QPainterPath:
        path = QPainterPath(QPointF(500, top))
        for c1, c2, end in half:
            path.cubicTo(QPointF(*c1), QPointF(*c2), QPointF(*end))
        pts = [(500, top)] + [pt for seg in half for pt in seg]
        back = [(1000 - x, y) for x, y in reversed(pts)]
        for i in range(1, len(back), 3):
            path.cubicTo(QPointF(*back[i]), QPointF(*back[i + 1]), QPointF(*back[i + 2]))
        path.closeSubpath()
        return path

    def _body(self, g: QPainter, style: str) -> None:
        p = self.palette_
        edge = QPen(QColor(p.tint(.6, p.accent)), 2.5)
        if style == "ps":
            body = self._mirror_path(self.PS_HALF, 112)
            shell = QLinearGradient(0, 100, 0, 600)  # laterais claras como o DualSense
            shell.setColorAt(0, QColor("#E9EEF4"))
            shell.setColorAt(1, QColor("#BFC8D2"))
            g.setPen(edge)
            g.setBrush(shell)
            g.drawPath(body)
            plate = QPainterPath(QPointF(318, 112))  # placa central preta
            plate.lineTo(682, 112)
            plate.cubicTo(QPointF(700, 200), QPointF(720, 300), QPointF(712, 380))
            plate.cubicTo(QPointF(706, 440), QPointF(690, 452), QPointF(640, 450))
            plate.cubicTo(QPointF(580, 466), QPointF(420, 466), QPointF(360, 450))
            plate.cubicTo(QPointF(310, 452), QPointF(294, 440), QPointF(288, 380))
            plate.cubicTo(QPointF(280, 300), QPointF(300, 200), QPointF(318, 112))
            g.setPen(Qt.NoPen)
            dark = QLinearGradient(0, 112, 0, 466)
            dark.setColorAt(0, QColor("#1A1F27"))
            dark.setColorAt(1, QColor("#0B0E13"))
            g.setBrush(dark)
            g.drawPath(body.intersected(plate))
        else:
            body = self._mirror_path(self.XB_HALF, 148)
            shell = QLinearGradient(0, 100, 0, 600)
            shell.setColorAt(0, QColor("#2A313B"))
            shell.setColorAt(1, QColor("#14181E"))
            g.setPen(edge)
            g.setBrush(shell)
            g.drawPath(body)

    def _well(self, g: QPainter, c: QPointF, r: float) -> None:
        g.setPen(QPen(QColor(0, 0, 0, 90), 1.5))
        g.setBrush(QColor(0, 0, 0, 70))
        g.drawEllipse(c, r, r)

    # -- desenho ---------------------------------------------------------------------------
    def paintEvent(self, _ev) -> None:  # noqa: N802
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        g.setRenderHint(QPainter.TextAntialiasing)
        scale = min(self.width() / W, self.height() / H)
        g.translate((self.width() - W * scale) / 2, (self.height() - H * scale) / 2)
        g.scale(scale, scale)
        pad = self.pad
        if pad is None:
            self._text(g, QRectF(0, 0, W, H), "Nenhum controle", 24, self.palette_.muted)
            return
        style = style_of(pad)
        s = pad.state
        b = s.buttons
        names = NAMES.get(style, NAMES["xbox"])
        gen = style == "generic"
        self._trigger(g, QRectF(160, 8, 240, 50), s.lt, "Gatilho E" if gen else names["l2b"])
        self._trigger(g, QRectF(600, 8, 240, 50), s.rt, "Gatilho D" if gen else names["r2b"])
        self._body(g, "ps" if style == "ps" else "xbox")
        top = 72 if style == "ps" else 94
        self._shoulder(g, QRectF(180, top, 175, 34), "l1" in b, "" if gen else names["l1"], left=True)
        self._shoulder(g, QRectF(645, top, 175, 34), "r1" in b, "" if gen else names["r1"], left=False)
        if style == "ps":
            self._ps(g, s, b, pad)
        elif style == "xbox":
            self._xbox(g, s, b)
        else:
            self._generic(g, s, b)

    def _shoulder(self, g: QPainter, r: QRectF, on: bool, text: str, left: bool) -> None:
        """L1/R1 (LB/RB): faixa curva que acompanha o ombro do controle."""
        path = QPainterPath()
        if left:
            path.moveTo(r.right(), r.top() + 6)
            path.cubicTo(QPointF(r.left() + r.width() * .45, r.top() - 4), QPointF(r.left() + 10, r.top() + 4),
                         QPointF(r.left(), r.bottom()))
            path.lineTo(r.right(), r.bottom())
        else:
            path.moveTo(r.left(), r.top() + 6)
            path.cubicTo(QPointF(r.left() + r.width() * .55, r.top() - 4), QPointF(r.right() - 10, r.top() + 4),
                         QPointF(r.right(), r.bottom()))
            path.lineTo(r.left(), r.bottom())
        path.closeSubpath()
        p = self.palette_
        g.setPen(QPen(QColor(p.text) if on else QColor(p.tint(.7, p.accent)), 2))
        g.setBrush(self._grad(r) if on else QColor(p.bg))
        g.drawPath(path)
        if text:
            self._text(g, r.adjusted(0, 6, 0, 0), text, 16, "#FFFFFF" if on else p.text)

    def _ps(self, g: QPainter, s, b: set[str], pad) -> None:
        p = self.palette_
        # touchpad: ocupa o topo da placa, com as faixas de luz dos lados
        tp = QPainterPath(QPointF(338, 112))
        tp.lineTo(662, 112)
        tp.cubicTo(QPointF(660, 190), QPointF(652, 250), QPointF(620, 262))
        tp.lineTo(380, 262)
        tp.cubicTo(QPointF(348, 250), QPointF(340, 190), QPointF(338, 112))
        on = "touch" in b
        g.setPen(QPen(QColor(p.text) if on else QColor("#2C3440"), 2))
        tgrad = QLinearGradient(0, 112, 0, 262)
        tgrad.setColorAt(0, QColor("#262D37") if not on else QColor(p.tint(.6, p.accent)))
        tgrad.setColorAt(1, QColor("#151A21") if not on else QColor(p.tint(.6, p.amber)))
        g.setBrush(tgrad)
        g.drawPath(tp)
        for x0, x1, x2 in ((332, 330, 352), (668, 670, 648)):
            light = QPainterPath(QPointF(x0, 118))
            light.cubicTo(QPointF(x1, 190), QPointF(x2 - (4 if x0 < 500 else -4), 245), QPointF(x2 + (14 if x0 < 500 else -14), 262))
            g.setPen(QPen(self._grad(QRectF(320, 0, 360, 10)), 5, Qt.SolidLine, Qt.RoundCap))
            g.setBrush(Qt.NoBrush)
            g.drawPath(light)
        if s.touch is not None:
            x, y = s.touch
            dot = QRectF(360 + x * 280 - 13, 118 + y * 138 - 13, 26, 26)
            g.setPen(QPen(QColor("#FFFFFF"), 2))
            g.setBrush(self._grad(dot))
            g.drawEllipse(dot)
        # Create / Options: pílulas inclinadas nos cantos do touchpad
        for name, cx, ang in (("select", 312, -20), ("start", 688, 20)):
            g.save()
            g.translate(cx, 150)
            g.rotate(ang)
            self._key(g, QRectF(-7, -19, 14, 38), name in b, radius=7)
            g.restore()
        self._dpad(g, QPointF(238, 240), b, ps=True)
        for name, (sym, color) in PS_FACE.items():
            dx, dy = {"north": (0, -1), "south": (0, 1), "west": (-1, 0), "east": (1, 0)}[name]
            r = QRectF(762 + dx * 56 - 27, 240 + dy * 56 - 27, 54, 54)
            on = name in b
            g.setPen(QPen(QColor(p.text) if on else QColor("#9AA6B2"), 2))
            g.setBrush(QColor(color) if on else QColor("#10141A"))
            g.drawEllipse(r)
            self._ps_symbol(g, r, name, QColor("#FFFFFF") if on else QColor(color))
        self._well(g, QPointF(378, 362), 62)
        self._well(g, QPointF(622, 362), 62)
        self._stick(g, QPointF(378, 362), s.lx, s.ly, "l3" in b, "L")
        self._stick(g, QPointF(622, 362), s.rx, s.ry, "r3" in b, "R")
        self._key(g, QRectF(480, 330, 40, 40), "home" in b, "PS", font=13)
        self._key(g, QRectF(478, 392, 44, 14), "mute" in b, radius=7)
        if pad.edge:
            self._key(g, QRectF(330, 448, 54, 22), "fn_l" in b, "Fn", radius=11, font=12)
            self._key(g, QRectF(616, 448, 54, 22), "fn_r" in b, "Fn", radius=11, font=12)
            self._key(g, QRectF(170, 540, 70, 28), "paddle_l" in b, "Pá", radius=14, font=12)
            self._key(g, QRectF(760, 540, 70, 28), "paddle_r" in b, "Pá", radius=14, font=12)


    @staticmethod
    def _ps_symbol(g: QPainter, r: QRectF, name: str, color: QColor) -> None:
        """Símbolos do PlayStation desenhados (a fonte do sistema deixa △○✕□ minúsculos)."""
        c = r.center()
        k = r.width() * 0.22
        g.setPen(QPen(color, 3.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        g.setBrush(Qt.NoBrush)
        if name == "north":
            path = QPainterPath(QPointF(c.x(), c.y() - k * 1.1))
            path.lineTo(c.x() + k * 1.05, c.y() + k * 0.75)
            path.lineTo(c.x() - k * 1.05, c.y() + k * 0.75)
            path.closeSubpath()
            g.drawPath(path)
        elif name == "east":
            g.drawEllipse(c, k, k)
        elif name == "south":
            g.drawLine(QPointF(c.x() - k, c.y() - k), QPointF(c.x() + k, c.y() + k))
            g.drawLine(QPointF(c.x() + k, c.y() - k), QPointF(c.x() - k, c.y() + k))
        else:
            g.drawRect(QRectF(c.x() - k * 0.9, c.y() - k * 0.9, k * 1.8, k * 1.8))

    def _xbox(self, g: QPainter, s, b: set[str]) -> None:
        p = self.palette_
        # analógico esquerdo em cima, D-pad embaixo; analógico direito embaixo, ABXY em cima
        self._well(g, QPointF(285, 255), 62)
        self._stick(g, QPointF(285, 255), s.lx, s.ly, "l3" in b, "L")
        self._well(g, QPointF(398, 392), 50)
        self._dpad(g, QPointF(398, 392), b, ps=False)
        self._well(g, QPointF(612, 392), 62)
        self._stick(g, QPointF(612, 392), s.rx, s.ry, "r3" in b, "R")
        for name, (sym, color) in XB_FACE.items():
            dx, dy = {"north": (0, -1), "south": (0, 1), "west": (-1, 0), "east": (1, 0)}[name]
            r = QRectF(728 + dx * 52 - 25, 255 + dy * 52 - 25, 50, 50)
            on = name in b
            g.setPen(QPen(QColor(p.text) if on else QColor(color), 2))
            g.setBrush(QColor(color) if on else QColor("#0E1116"))
            g.drawEllipse(r)
            self._text(g, r, sym, 22, "#FFFFFF" if on else color)
        self._key(g, QRectF(432, 250, 30, 30), "select" in b, "⧉", font=13)
        self._key(g, QRectF(538, 250, 30, 30), "start" in b, "≡", font=15)
        self._key(g, QRectF(486, 300, 28, 16), "share" in b, radius=8)
        # botão Xbox: círculo grande no topo
        r = QRectF(466, 162, 68, 68)
        on = "home" in b
        g.setPen(QPen(QColor(p.text) if on else QColor("#C8D2DC"), 2.5))
        g.setBrush(self._grad(r) if on else QColor("#0E1116"))
        g.drawEllipse(r)
        c = r.center()
        g.setPen(QPen(QColor("#FFFFFF") if on else QColor("#C8D2DC"), 4, Qt.SolidLine, Qt.RoundCap))
        k = 13
        g.drawLine(QPointF(c.x() - k, c.y() - k), QPointF(c.x() + k, c.y() + k))
        g.drawLine(QPointF(c.x() + k, c.y() - k), QPointF(c.x() - k, c.y() + k))

    def _generic(self, g: QPainter, s, b: set[str]) -> None:
        self._stick(g, QPointF(290, 250), s.lx, s.ly, False, "Eixo X/Y")
        self._stick(g, QPointF(560, 390), s.rx, s.ry, False, "Eixo 2")
        self._dpad(g, QPointF(400, 385), b)
        pressed = set(s.raw_buttons)
        count = max(12, max(pressed, default=0))
        cols = 4
        for i in range(count):
            n = i + 1
            r = QRectF(640 + (i % cols) * 50, 150 + (i // cols) * 50, 42, 42)
            self._key(g, r, n in pressed, str(n), font=15)


class GamepadPage(QWidget):
    """Uma página por controle conectado (recriada ao trocar de controle, como a página de dispositivo)."""

    def __init__(self, win, pad_id: str) -> None:
        super().__init__()
        self.win = win
        self.pad_id = pad_id
        self._seen = -1.0
        pad = win.gamepads.pad(pad_id)
        self.title = label(pad.name if pad else "Controle", "h1")
        self.sub = label("", "muted")
        page, lay = page_base(self.title, self.sub)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(page)

        live, ll = section("Ao vivo", "Aperte qualquer botão: ele acende no desenho. Gatilhos e analógicos mostram quanto "
                                     "estão apertados/inclinados.")
        self.view = PadView()
        ll.addWidget(self.view)
        self.pressed = label("Nenhum botão apertado", "muted")
        ll.addWidget(self.pressed)
        lay.addWidget(live)

        cfg = self._cfg()
        if pad is not None and pad.has_light:
            box, bl = section("Luz", "A barra de luz pode seguir os efeitos do Syntra (\"Todos os dispositivos\") "
                                     "ou ficar numa cor fixa.")
            self.light = ChipGroup([("sync", "Seguir efeitos do Syntra"), ("color", "Cor fixa"), ("off", "Apagada")],
                                   cfg.get("light", "sync"))
            self.light.changed.connect(lambda v: self._set(light=v))
            bl.addWidget(self.light)
            row = QHBoxLayout()
            row.addWidget(label("Cor fixa", "field"))
            self.color = ColorButton(cfg.get("color", "#5FE1FF"), "Cor da barra de luz",
                                     lambda: self.win.prefs.recent_colors, lambda: self.win.palette)
            self.color.committed.connect(lambda c: self._set(color=c, light="color"))
            self.color.changing.connect(lambda c: self._set(color=c, light="color", save=False))
            row.addWidget(self.color)
            row.addStretch()
            bl.addLayout(row)
            bl.addWidget(label("LEDs de jogador", "field"))
            players = cfg.get("players")
            self.players = ChipGroup([("keep", "Não mexer"), ("0", "Apagados"), ("1", "1"), ("2", "2"), ("3", "3"),
                                      ("4", "4")], "keep" if players is None else str(players))
            self.players.changed.connect(lambda v: self._set(players=None if v == "keep" else int(v)))
            bl.addWidget(self.players)
            bl.addWidget(label("LED do microfone", "field"))
            mute = cfg.get("mute")
            self.mute = ChipGroup([("keep", "Não mexer"), ("0", "Apagado"), ("1", "Aceso"), ("2", "Piscando")],
                                  "keep" if mute is None else str(mute))
            self.mute.changed.connect(lambda v: self._set(mute=None if v == "keep" else int(v)))
            bl.addWidget(self.mute)
            lay.addWidget(box)

        if pad is not None and pad.has_triggers:
            box, tl = section("Gatilhos adaptativos",
                              "\"O jogo controla\" deixa o jogo mandar nos gatilhos. Os outros ficam valendo em tudo, "
                              "inclusive fora dos jogos, até você trocar.")
            for side, name in (("l", "L2"), ("r", "R2")):
                tl.addWidget(self._trigger_row(side, name, cfg.get(f"t{side}") or {}))
            lay.addWidget(box)

        if pad is not None and pad.has_rumble:
            box, rl = section("Vibração")
            row = QHBoxLayout()
            for text, lv, rv in (("Testar fraca", .35, .35), ("Testar forte", 1.0, 1.0)):
                b = button(text)
                b.clicked.connect(lambda _=False, a=lv, c=rv: self.win.gamepads.rumble(self.pad_id, a, c, 0.7))
                row.addWidget(b)
            row.addStretch()
            rl.addLayout(row)
            lay.addWidget(box)

        note, nl = section("Bom saber")
        text = ("Se o Steam (Steam Input) ou o DS4Windows estiverem abertos, eles também mandam no controle e podem "
                "trocar a luz e os gatilhos. ")
        if pad is not None and pad.family == "xbox":
            text = ("Controles no modo Xbox (inclusive GameSir, 8BitDo e outros) usam o desenho do Xbox. Botões extras "
                    "(pás traseiras, M1/M2) são resolvidos pelo próprio controle e não aparecem aqui.")
        elif pad is not None and pad.family == "generic":
            text = ("Este controle não está no modo Xbox: os botões aparecem numerados, na ordem que ele informa. "
                    "Se ele tiver modo Xbox/XInput (geralmente segurando um botão ao ligar), o desenho fica completo.")
        nl.addWidget(label(text, "muted", wrap=True))
        lay.addWidget(note)
        lay.addStretch()

        self.view.set_theme(win.palette)
        self.refresh()

    # -- ajustes -----------------------------------------------------------------------------
    def _cfg(self) -> dict:
        return self.win.prefs.devices.get(self.pad_id, {}).get("pad", {})

    def _set(self, save: bool = True, **values) -> None:
        cfg = dict(self._cfg())
        for k, v in values.items():
            if v is None:
                cfg.pop(k, None)
            else:
                cfg[k] = v
        self.win.prefs.set_device(self.pad_id, pad=cfg)
        if "light" in values and hasattr(self, "light"):
            self.light.set_value(cfg.get("light", "sync"))
        self.win.gamepads.apply(self.pad_id)
        if save:
            self.win.prefs.save()

    def _trigger_row(self, side: str, name: str, t: dict) -> QWidget:
        w = QWidget()
        w.setObjectName("clear")
        col = QVBoxLayout(w)
        col.setContentsMargins(0, 0, 0, 6)
        col.setSpacing(8)
        col.addWidget(label(name, "h2"))
        chips = ChipGroup(list(gp.TRIGGER_PRESETS.items()), t.get("preset", "game"))
        col.addWidget(chips)
        sliders = {}
        row = QHBoxLayout()
        for key, text, lo, hi, val in (("strength", "Força", 1, 8, t.get("strength", 5)),
                                       ("start", "Começa em", 0, 9, t.get("start", 3)),
                                       ("freq", "Frequência", 5, 80, t.get("freq", 30))):
            row.addWidget(label(text, "field"))
            s = QSlider(Qt.Horizontal)
            s.setRange(lo, hi)
            s.setValue(int(val))
            s.setMinimumWidth(120)
            row.addWidget(s, 1)
            sliders[key] = s
        col.addLayout(row)

        def sync(_=None) -> None:
            preset = chips.value() or "game"
            for k, s in sliders.items():
                s.setEnabled(preset not in ("game", "off") and (k != "freq" or preset == "vibrate"))
            self._set(**{f"t{side}": {"preset": preset, **{k: s.value() for k, s in sliders.items()}}})

        chips.changed.connect(sync)
        for s in sliders.values():
            s.sliderReleased.connect(sync)
            s.valueChanged.connect(lambda _v, s=s: None if s.isSliderDown() else sync())
        preset = t.get("preset", "game")
        for k, s in sliders.items():
            s.setEnabled(preset not in ("game", "off") and (k != "freq" or preset == "vibrate"))
        return w

    # -- ao vivo (chamado pelo relógio de 40 ms da janela) ------------------------------------
    def tick(self) -> None:
        self._tick()

    def _tick(self) -> None:
        if not self.isVisible():
            return
        pad = self.win.gamepads.pad(self.pad_id)
        if pad is None:
            self.sub.setText("Controle desconectado")
            self.view.set_pad(None)
            return
        if pad.updated != self._seen:
            self._seen = pad.updated
            self.view.set_pad(pad)
            names = NAMES.get(style_of(pad), {})
            s = pad.state
            parts = [names.get(b, b) for b in sorted(s.buttons)] + [f"Botão {n}" for n in s.raw_buttons]
            self.pressed.setText("Apertado: " + ", ".join(parts) if parts else "Nenhum botão apertado")
            self._update_sub(pad)

    def _update_sub(self, pad) -> None:
        bits = [{"ps5": "PlayStation 5", "ps4": "PlayStation 4", "xbox": "Modo Xbox", "generic": "Genérico"}[pad.family],
                pad.connection]
        s = pad.state
        if s.battery is not None:
            bits.append(f"Bateria {s.battery}%" + (" · carregando" if s.charging else ""))
        elif s.charging:
            bits.append("Com fio")
        self.sub.setText(" · ".join(bits))

    def refresh(self, source=None) -> None:
        pad = self.win.gamepads.pad(self.pad_id)
        if pad is not None:
            self.title.setText(self.win.prefs.device_name(self.pad_id, pad.name))
            self.view.set_pad(pad)
            self._update_sub(pad)

    def set_theme(self, p) -> None:
        self.view.set_theme(p)
