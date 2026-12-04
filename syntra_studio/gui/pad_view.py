"""Desenho ao vivo do controle (DualSense, Xbox Series e genérico), em escala, com QPainter.

Coordenadas de desenho fixas em 1000 x 640, escaladas para o tamanho do widget. Os corpos são curvas
de Bézier da metade direita espelhadas. O que está apertado acende com o gradiente do Syntra; gatilhos e
analógicos mostram a porcentagem. Com correção de drift ligada, o analógico mostra também a posição crua
(anel vazado) além da corrigida.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient)
from PySide6.QtWidgets import QWidget

from .widgets import ThemedWidget

W, H = 1000.0, 640.0

PS_COLORS = {"north": "#3DDC97", "east": "#FF5D73", "south": "#6FA8FF", "west": "#FF8AD8"}
XB_FACE = {"north": ("Y", "#FFC83D"), "east": ("B", "#FF5D5D"), "south": ("A", "#5BD67A"), "west": ("X", "#4DA3FF")}
FACE_OFF = {"north": (0, -1), "south": (0, 1), "west": (-1, 0), "east": (1, 0)}

# metade direita do contorno (início no topo central), espelhada para a esquerda
PS_HALF = [((580, 128), (650, 120), (720, 116)), ((800, 112), (868, 126), (898, 174)),
           ((928, 221), (942, 306), (957, 396)), ((976, 504), (986, 588), (932, 614)),
           ((882, 636), (836, 606), (812, 552)), ((787, 498), (760, 468), (700, 466)),
           ((640, 464), (560, 484), (500, 484))]
XB_HALF = [((560, 168), (606, 156), (664, 138)), ((744, 114), (832, 120), (872, 170)),
           ((912, 220), (936, 310), (950, 400)), ((968, 496), (962, 576), (908, 602)),
           ((862, 622), (822, 596), (792, 552)), ((754, 496), (704, 472), (624, 476)),
           ((572, 478), (540, 492), (500, 492))]


def mirror_path(half, top: float) -> QPainterPath:
    path = QPainterPath(QPointF(500, top))
    for c1, c2, end in half:
        path.cubicTo(QPointF(*c1), QPointF(*c2), QPointF(*end))
    pts = [(500, top)] + [pt for seg in half for pt in seg]
    back = [(1000 - x, y) for x, y in reversed(pts)]
    for i in range(1, len(back), 3):
        path.cubicTo(QPointF(*back[i]), QPointF(*back[i + 1]), QPointF(*back[i + 2]))
    path.closeSubpath()
    return path


class PadView(QWidget, ThemedWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("clear")
        self.setMinimumHeight(560)
        self.pad = None
        self.state = None
        self.raw = None
        self.light: QColor | None = None
        self.players: int | None = None
        self.mute: int | None = None

    def set_pad(self, pad, state=None, raw=None, light: QColor | None = None, players: int | None = None,
                mute: int | None = None) -> None:
        self.pad = pad
        self.state = state if state is not None else (pad.state if pad is not None else None)
        self.raw = raw
        self.light, self.players, self.mute = light, players, mute
        self.update()

    # ================================================================== peças comuns
    def _grad(self, r: QRectF) -> QLinearGradient:
        p = self.palette_
        g = QLinearGradient(r.topLeft(), r.topRight())
        g.setColorAt(0, QColor(p.accent))
        g.setColorAt(1, QColor(p.amber))
        return g

    def _font(self, g: QPainter, px: int, bold: bool = True) -> None:
        f = QFont(self.font())
        f.setPixelSize(px)
        f.setBold(bold)
        g.setFont(f)

    def _text(self, g: QPainter, r: QRectF, text: str, px: int = 18, color=None, align=Qt.AlignCenter,
              bold: bool = True) -> None:
        self._font(g, px, bold)
        g.setPen(QColor(color) if color else QColor(self.palette_.text))
        g.drawText(r, align, text)

    def _button(self, g: QPainter, r: QRectF, on: bool, base: str = "#12161C", rim: str = "#3A434F",
                radius: float | None = None) -> None:
        """Botão com volume: degradê de cima para baixo, aro e brilho; aceso = gradiente do Syntra."""
        rad = min(r.width(), r.height()) / 2 if radius is None else radius
        if on:
            g.setPen(QPen(QColor("#FFFFFF"), 2))
            g.setBrush(self._grad(r))
        else:
            fill = QLinearGradient(r.topLeft(), r.bottomLeft())
            c = QColor(base)
            fill.setColorAt(0, c.lighter(150))
            fill.setColorAt(1, c)
            g.setPen(QPen(QColor(rim), 1.6))
            g.setBrush(fill)
        g.drawRoundedRect(r, rad, rad)

    def _trigger(self, g: QPainter, r: QRectF, value: float, name: str, left: bool) -> None:
        """Gatilho de verdade (peça curva atrás do ombro) enchendo de cima para baixo, com a % em cima."""
        p = self.palette_
        path = QPainterPath()
        k = 26
        if left:
            path.moveTo(r.left() + k, r.top())
            path.lineTo(r.right() - 10, r.top() + 6)
            path.quadTo(r.right(), r.top() + 8, r.right(), r.top() + 22)
            path.lineTo(r.right(), r.bottom())
            path.lineTo(r.left(), r.bottom())
            path.lineTo(r.left(), r.top() + k)
            path.quadTo(r.left(), r.top(), r.left() + k, r.top())
        else:
            path.moveTo(r.right() - k, r.top())
            path.lineTo(r.left() + 10, r.top() + 6)
            path.quadTo(r.left(), r.top() + 8, r.left(), r.top() + 22)
            path.lineTo(r.left(), r.bottom())
            path.lineTo(r.right(), r.bottom())
            path.lineTo(r.right(), r.top() + k)
            path.quadTo(r.right(), r.top(), r.right() - k, r.top())
        path.closeSubpath()
        shade = QLinearGradient(r.topLeft(), r.bottomLeft())
        shade.setColorAt(0, QColor("#3A424D"))
        shade.setColorAt(1, QColor("#1A1F26"))
        g.setPen(QPen(QColor("#4C5663"), 1.6))
        g.setBrush(shade)
        g.drawPath(path)
        if value > 0.004:
            g.save()
            g.setClipPath(path)
            vis = r.height() * 0.62  # parte que aparece acima do corpo do controle
            fill = QRectF(r.left(), r.top(), r.width(), vis * value)
            grad = QLinearGradient(fill.topLeft(), fill.topRight())
            grad.setColorAt(0, QColor(p.accent))
            grad.setColorAt(1, QColor(p.amber))
            g.setPen(Qt.NoPen)
            g.setBrush(grad)
            g.drawRect(fill)
            g.restore()
        chip = QRectF(r.center().x() - 62, r.top() - 40, 124, 32)
        g.setPen(QPen(QColor(p.tint(.6, p.accent)), 1.5))
        g.setBrush(self._grad(chip) if value > 0.004 else QColor(p.bg))
        g.drawRoundedRect(chip, 16, 16)
        self._text(g, chip, f"{name}  {round(value * 100)}%", 17, "#FFFFFF")

    def _bumper(self, g: QPainter, r: QRectF, on: bool, text: str, left: bool) -> None:
        """L1/R1 (LB/RB): faixa curva no ombro."""
        path = QPainterPath()
        if left:
            path.moveTo(r.right(), r.top() + 8)
            path.cubicTo(QPointF(r.left() + r.width() * .45, r.top() - 6), QPointF(r.left() + 6, r.top() + 2),
                         QPointF(r.left() - 4, r.bottom()))
            path.lineTo(r.right(), r.bottom() - 4)
        else:
            path.moveTo(r.left(), r.top() + 8)
            path.cubicTo(QPointF(r.left() + r.width() * .55, r.top() - 6), QPointF(r.right() - 6, r.top() + 2),
                         QPointF(r.right() + 4, r.bottom()))
            path.lineTo(r.left(), r.bottom() - 4)
        path.closeSubpath()
        if on:
            g.setPen(QPen(QColor("#FFFFFF"), 2))
            g.setBrush(self._grad(r))
        else:
            sh = QLinearGradient(r.topLeft(), r.bottomLeft())
            sh.setColorAt(0, QColor("#4A535F"))
            sh.setColorAt(1, QColor("#20262E"))
            g.setPen(QPen(QColor("#5A6470"), 1.5))
            g.setBrush(sh)
        g.drawPath(path)
        if text:
            self._text(g, r.adjusted(0, 4, 0, 0), text, 15, "#FFFFFF" if on else "#C9D2DC")

    def _stick(self, g: QPainter, c: QPointF, x: float, y: float, pressed: bool, name: str,
               rx: float | None = None, ry: float | None = None, light_shell: bool = False) -> None:
        """Poço + capa emborrachada que se desloca; marcador da direção; % de inclinação embaixo."""
        p = self.palette_
        well = 64
        g.setPen(QPen(QColor(0, 0, 0, 120), 2))
        wg = QRadialGradient(c, well)
        wg.setColorAt(0, QColor("#05070A"))
        wg.setColorAt(1, QColor("#1D232B") if not light_shell else QColor("#9AA5B1"))
        g.setBrush(wg)
        g.drawEllipse(c, well, well)
        # marcas de fundo (alcance)
        g.setPen(QPen(QColor(255, 255, 255, 28), 1, Qt.DashLine))
        g.setBrush(Qt.NoBrush)
        g.drawEllipse(c, well - 12, well - 12)
        travel = well - 24
        if rx is not None and (abs(rx - x) > 0.01 or abs(ry - y) > 0.01):  # posição crua (antes da correção)
            raw = QPointF(c.x() + rx * travel, c.y() + ry * travel)
            g.setPen(QPen(QColor("#FFB020"), 2, Qt.DotLine))
            g.drawEllipse(raw, 9, 9)
        cap = QPointF(c.x() + x * travel * 0.55, c.y() + y * travel * 0.55)
        mag = min(1.0, math.hypot(x, y))
        # capa
        g.setPen(QPen(QColor("#FFFFFF") if pressed else QColor("#56606C"), 2.2))
        cg = QRadialGradient(QPointF(cap.x() - 10, cap.y() - 12), 52)
        if pressed:
            cg.setColorAt(0, QColor(p.accent))
            cg.setColorAt(1, QColor(p.amber))
        else:
            cg.setColorAt(0, QColor("#3B434E"))
            cg.setColorAt(1, QColor("#14181E"))
        g.setBrush(cg)
        g.drawEllipse(cap, 42, 42)
        g.setPen(QPen(QColor(255, 255, 255, 40), 1.4))
        g.setBrush(Qt.NoBrush)
        g.drawEllipse(cap, 32, 32)
        # ponto da direção (posição real dentro do curso)
        dot = QPointF(c.x() + x * travel, c.y() + y * travel)
        dr = QRectF(dot.x() - 9, dot.y() - 9, 18, 18)
        g.setPen(QPen(QColor("#FFFFFF"), 1.6))
        g.setBrush(self._grad(dr) if mag > 0.02 else QColor("#5A6470"))
        g.drawEllipse(dr)
        chip = QRectF(c.x() - 54, c.y() + well + 8, 108, 26)
        g.setPen(Qt.NoPen)
        g.setBrush(QColor(0, 0, 0, 140))
        g.drawRoundedRect(chip, 13, 13)
        self._text(g, chip, f"{name}  {round(mag * 100)}%", 15, "#FFFFFF")

    # ================================================================== desenho
    def paintEvent(self, _ev) -> None:  # noqa: N802
        g = QPainter(self)
        g.setRenderHint(QPainter.Antialiasing)
        g.setRenderHint(QPainter.TextAntialiasing)
        scale = min(self.width() / W, self.height() / H)
        g.translate((self.width() - W * scale) / 2, (self.height() - H * scale) / 2)
        g.scale(scale, scale)
        if self.pad is None or self.state is None:
            self._text(g, QRectF(0, 0, W, H), "Controle desconectado", 24, self.palette_.muted)
            return
        fam = self.pad.family
        if fam in ("ps5", "ps4"):
            self._dualsense(g)
        else:
            self._xbox(g, generic=fam == "generic")

    # ------------------------------------------------------------------ DualSense
    def _dualsense(self, g: QPainter) -> None:
        s, b = self.state, self.state.buttons
        raw = self.raw
        self._trigger(g, QRectF(205, 58, 150, 90), s.lt, "L2", True)
        self._trigger(g, QRectF(645, 58, 150, 90), s.rt, "R2", False)
        body = mirror_path(PS_HALF, 128)
        shell = QLinearGradient(0, 110, 0, 620)
        shell.setColorAt(0, QColor("#F2F5F8"))
        shell.setColorAt(0.55, QColor("#D9DFE6"))
        shell.setColorAt(1, QColor("#AEB8C3"))
        g.setPen(QPen(QColor("#7D8894"), 2))
        g.setBrush(shell)
        g.drawPath(body)
        # placa central preta
        plate = QPainterPath(QPointF(318, 128))
        plate.lineTo(682, 128)
        plate.cubicTo(QPointF(700, 216), QPointF(720, 316), QPointF(712, 396))
        plate.cubicTo(QPointF(706, 456), QPointF(690, 468), QPointF(640, 466))
        plate.cubicTo(QPointF(580, 482), QPointF(420, 482), QPointF(360, 466))
        plate.cubicTo(QPointF(310, 468), QPointF(294, 456), QPointF(288, 396))
        plate.cubicTo(QPointF(280, 316), QPointF(300, 216), QPointF(318, 128))
        dark = QLinearGradient(0, 128, 0, 482)
        dark.setColorAt(0, QColor("#20262F"))
        dark.setColorAt(1, QColor("#0A0D11"))
        g.setPen(Qt.NoPen)
        g.setBrush(dark)
        g.drawPath(body.intersected(plate))
        self._bumper(g, QRectF(190, 92, 170, 34), "l1" in b, "L1", True)
        self._bumper(g, QRectF(640, 92, 170, 34), "r1" in b, "R1", False)
        # touchpad + faixas de luz
        tp = QPainterPath(QPointF(340, 130))
        tp.lineTo(660, 130)
        tp.cubicTo(QPointF(658, 206), QPointF(650, 264), QPointF(618, 278))
        tp.lineTo(382, 278)
        tp.cubicTo(QPointF(350, 264), QPointF(342, 206), QPointF(340, 130))
        on = "touch" in b
        tg = QLinearGradient(0, 130, 0, 278)
        tg.setColorAt(0, QColor("#2E3540"))
        tg.setColorAt(1, QColor("#161B22"))
        g.setPen(QPen(QColor("#FFFFFF") if on else QColor("#3A424E"), 2 if on else 1.4))
        g.setBrush(self._grad(QRectF(340, 130, 320, 148)) if on else tg)
        g.drawPath(tp)
        light = self.light or QColor(self.palette_.accent)
        for side in (-1, 1):
            strip = QPainterPath()
            x0 = 500 + side * 166
            strip.moveTo(x0, 134)
            strip.cubicTo(QPointF(x0 + side * 2, 210), QPointF(500 + side * 152, 262), QPointF(500 + side * 120, 282))
            glow = QColor(light)
            glow.setAlpha(80)
            g.setBrush(Qt.NoBrush)
            g.setPen(QPen(glow, 14, Qt.SolidLine, Qt.RoundCap))
            g.drawPath(strip)
            g.setPen(QPen(light, 5, Qt.SolidLine, Qt.RoundCap))
            g.drawPath(strip)
        if s.touch is not None:
            x, y = s.touch
            dot = QPointF(366 + x * 268, 138 + y * 132)
            g.setPen(QPen(QColor("#FFFFFF"), 2))
            g.setBrush(self._grad(QRectF(dot.x() - 13, dot.y() - 13, 26, 26)))
            g.drawEllipse(dot, 13, 13)
        # LEDs de jogador
        lit = {0: [], 1: [2], 2: [1, 3], 3: [0, 2, 4], 4: [0, 1, 3, 4], 5: [0, 1, 2, 3, 4]}.get(self.players or 0, [])
        for i in range(5):
            r = QRectF(472 + i * 12, 286, 7, 3)
            g.setPen(Qt.NoPen)
            g.setBrush(QColor("#FFFFFF") if i in lit else QColor("#2A313A"))
            g.drawRoundedRect(r, 1.5, 1.5)
        # Create / Options
        for name, cx, ang in (("select", 314, -22), ("start", 686, 22)):
            g.save()
            g.translate(cx, 160)
            g.rotate(ang)
            self._button(g, QRectF(-7, -20, 14, 40), name in b, base="#1A1F26", rim="#59636F", radius=7)
            g.restore()
        self._ps_dpad(g, QPointF(232, 254), b)
        for name, color in PS_COLORS.items():
            dx, dy = FACE_OFF[name]
            r = QRectF(768 + dx * 56 - 27, 254 + dy * 56 - 27, 54, 54)
            on = name in b
            self._button(g, r, on, base="#1C2129", rim="#6B7480")
            if on:
                g.setPen(Qt.NoPen)
                halo = QColor(color)
                halo.setAlpha(90)
                g.setBrush(halo)
                g.drawEllipse(r.center(), 33, 33)
                self._button(g, r, True)
            self._ps_symbol(g, r, name, QColor("#FFFFFF") if on else QColor(color))
        self._stick(g, QPointF(378, 380), s.lx, s.ly, "l3" in b, "L", raw.lx if raw else None, raw.ly if raw else None)
        self._stick(g, QPointF(622, 380), s.rx, s.ry, "r3" in b, "R", raw.rx if raw else None, raw.ry if raw else None)
        # PS, mudo e alto-falante
        r = QRectF(479, 344, 42, 42)
        self._button(g, r, "home" in b, base="#1E242C", rim="#6B7480")
        self._ps_logo(g, r.center(), QColor("#FFFFFF") if "home" in b else QColor("#C7D0DA"))
        mute_r = QRectF(474, 398, 52, 14)
        if self.mute in (1, 2):
            g.setPen(Qt.NoPen)
            g.setBrush(QColor(255, 120, 40, 120))
            g.drawRoundedRect(mute_r.adjusted(-5, -5, 5, 5), 10, 10)
        self._button(g, mute_r, "mute" in b, base="#E57A2E" if self.mute in (1, 2) else "#1E242C",
                     rim="#6B7480", radius=7)
        g.setPen(Qt.NoPen)
        g.setBrush(QColor("#0B0E12"))
        for i in range(7):
            for j in range(2):
                g.drawEllipse(QPointF(470 + i * 10 + j * 5, 428 + j * 7), 1.7, 1.7)
        if getattr(self.pad, "edge", False):
            self._button(g, QRectF(330, 470, 52, 22), "fn_l" in b, radius=11)
            self._button(g, QRectF(618, 470, 52, 22), "fn_r" in b, radius=11)
            self._button(g, QRectF(170, 556, 70, 28), "paddle_l" in b, radius=14)
            self._button(g, QRectF(760, 556, 70, 28), "paddle_r" in b, radius=14)
            self._text(g, QRectF(170, 556, 70, 28), "Pá", 12, "#C9D2DC")
            self._text(g, QRectF(760, 556, 70, 28), "Pá", 12, "#C9D2DC")

    def _ps_dpad(self, g: QPainter, c: QPointF, b: set[str]) -> None:
        """D-pad do DualSense: quatro setas separadas, apontando para o centro."""
        for name, ang in (("up", 0), ("right", 90), ("down", 180), ("left", 270)):
            g.save()
            g.translate(c)
            g.rotate(ang)
            arm = QPainterPath(QPointF(-18, -64))
            arm.lineTo(18, -64)
            arm.quadTo(22, -64, 22, -60)
            arm.lineTo(22, -26)
            arm.lineTo(0, -8)
            arm.lineTo(-22, -26)
            arm.lineTo(-22, -60)
            arm.quadTo(-22, -64, -18, -64)
            on = name in b
            if on:
                g.setPen(QPen(QColor("#FFFFFF"), 2))
                g.setBrush(self._grad(QRectF(-22, -64, 44, 56)))
            else:
                sh = QLinearGradient(0, -64, 0, -8)
                sh.setColorAt(0, QColor("#3A424D"))
                sh.setColorAt(1, QColor("#161A20"))
                g.setPen(QPen(QColor("#6B7480"), 1.5))
                g.setBrush(sh)
            g.drawPath(arm)
            tri = QPainterPath(QPointF(0, -52))
            tri.lineTo(7, -42)
            tri.lineTo(-7, -42)
            tri.closeSubpath()
            g.setPen(Qt.NoPen)
            g.setBrush(QColor("#FFFFFF") if on else QColor("#8C96A2"))
            g.drawPath(tri)
            g.restore()

    @staticmethod
    def _ps_symbol(g: QPainter, r: QRectF, name: str, color: QColor) -> None:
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

    def _ps_logo(self, g: QPainter, c: QPointF, color: QColor) -> None:
        self._text(g, QRectF(c.x() - 20, c.y() - 12, 40, 24), "PS", 14, color.name())

    # ------------------------------------------------------------------ Xbox Series (e genérico)
    def _xbox(self, g: QPainter, generic: bool) -> None:
        s, b = self.state, self.state.buttons
        raw = self.raw
        self._trigger(g, QRectF(200, 78, 155, 92), s.lt, "Gatilho E" if generic else "LT", True)
        self._trigger(g, QRectF(645, 78, 155, 92), s.rt, "Gatilho D" if generic else "RT", False)
        body = mirror_path(XB_HALF, 168)
        shell = QLinearGradient(0, 120, 0, 620)
        shell.setColorAt(0, QColor("#343B45"))
        shell.setColorAt(0.5, QColor("#232931"))
        shell.setColorAt(1, QColor("#14181D"))
        g.setPen(QPen(QColor("#545E6A"), 2))
        g.setBrush(shell)
        g.drawPath(body)
        # brilho do plástico na parte de cima
        gloss = QPainterPath()
        gloss.addEllipse(QRectF(250, 150, 500, 120))
        gl = QLinearGradient(0, 150, 0, 270)
        gl.setColorAt(0, QColor(255, 255, 255, 22))
        gl.setColorAt(1, QColor(255, 255, 255, 0))
        g.setPen(Qt.NoPen)
        g.setBrush(gl)
        g.drawPath(gloss.intersected(body))
        self._bumper(g, QRectF(188, 112, 178, 34), "l1" in b, "" if generic else "LB", True)
        self._bumper(g, QRectF(634, 112, 178, 34), "r1" in b, "" if generic else "RB", False)
        self._stick(g, QPointF(290, 268), s.lx, s.ly, "l3" in b, "L", raw.lx if raw else None, raw.ly if raw else None)
        self._xb_dpad(g, QPointF(400, 404), b)
        self._stick(g, QPointF(612, 404), s.rx, s.ry, "r3" in b, "R", raw.rx if raw else None, raw.ry if raw else None)
        if generic:
            pressed = set(s.raw_buttons)
            count = max(12, max(pressed, default=0))
            for i in range(count):
                r = QRectF(668 + (i % 4) * 48, 196 + (i // 4) * 48, 40, 40)
                self._button(g, r, (i + 1) in pressed, base="#1A1F26", rim="#6B7480")
                self._text(g, r, str(i + 1), 14, "#FFFFFF" if (i + 1) in pressed else "#C9D2DC")
            return
        for name, (sym, color) in XB_FACE.items():
            dx, dy = FACE_OFF[name]
            r = QRectF(728 + dx * 52 - 25, 268 + dy * 52 - 25, 50, 50)
            on = name in b
            self._button(g, r, on, base="#15191F", rim="#5E6874")
            self._text(g, r, sym, 22, "#FFFFFF" if on else color)
        # View, Menu e Share
        for name, cx in (("select", 444), ("start", 556)):
            r = QRectF(cx - 15, 262, 30, 30)
            on = name in b
            self._button(g, r, on, base="#15191F", rim="#5E6874")
            g.setPen(QPen(QColor("#FFFFFF") if on else QColor("#C9D2DC"), 1.8))
            g.setBrush(Qt.NoBrush)
            if name == "select":
                g.drawRoundedRect(QRectF(cx - 7, 271, 10, 8), 1.5, 1.5)
                g.drawRoundedRect(QRectF(cx - 3, 275, 10, 8), 1.5, 1.5)
            else:
                for dy in (-5, 0, 5):
                    g.drawLine(QPointF(cx - 7, 277 + dy), QPointF(cx + 7, 277 + dy))
        share = QRectF(487, 312, 26, 16)
        self._button(g, share, "share" in b, base="#15191F", rim="#5E6874", radius=8)
        # botão Xbox com a esfera
        r = QRectF(464, 176, 72, 72)
        on = "home" in b
        if on:
            g.setPen(Qt.NoPen)
            g.setBrush(QColor(255, 255, 255, 60))
            g.drawEllipse(r.center(), 46, 46)
        self._button(g, r, on, base="#1B2027", rim="#C8D2DC")
        c = r.center()
        col = QColor("#FFFFFF") if on else QColor("#DCE3EA")
        g.setPen(QPen(col, 2.4))
        g.setBrush(Qt.NoBrush)
        g.drawEllipse(c, 20, 20)
        for sx in (-1, 1):
            arc = QPainterPath(QPointF(c.x() + sx * 15, c.y() - 13))
            arc.quadTo(QPointF(c.x(), c.y() - 2), QPointF(c.x() - sx * 15, c.y() + 13))
            g.drawPath(arc)

    def _xb_dpad(self, g: QPainter, c: QPointF, b: set[str]) -> None:
        """D-pad do Xbox Series: disco facetado com a cruz em relevo."""
        disc = QRadialGradient(c, 52)
        disc.setColorAt(0, QColor("#2C333C"))
        disc.setColorAt(1, QColor("#0F1216"))
        g.setPen(QPen(QColor("#56606C"), 1.6))
        g.setBrush(disc)
        g.drawEllipse(c, 50, 50)
        for name, ang in (("up", 0), ("right", 90), ("down", 180), ("left", 270)):
            g.save()
            g.translate(c)
            g.rotate(ang)
            arm = QPainterPath()
            arm.addRoundedRect(QRectF(-15, -44, 30, 36), 5, 5)
            on = name in b
            if on:
                g.setPen(QPen(QColor("#FFFFFF"), 1.8))
                g.setBrush(self._grad(QRectF(-15, -44, 30, 36)))
            else:
                sh = QLinearGradient(0, -44, 0, -8)
                sh.setColorAt(0, QColor("#4A535E"))
                sh.setColorAt(1, QColor("#20262D"))
                g.setPen(QPen(QColor("#6B7480"), 1.2))
                g.setBrush(sh)
            g.drawPath(arm)
            g.restore()
        g.setPen(Qt.NoPen)
        g.setBrush(QColor("#20262D"))
        g.drawRect(QRectF(c.x() - 14, c.y() - 14, 28, 28))
