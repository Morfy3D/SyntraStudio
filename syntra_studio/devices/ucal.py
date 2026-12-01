"""Redragon Ucal Pro (258A:010C) direto por USB HID, com os relatórios capturados no software original.

Fatos (captura): Feature Report 0x06 de 520 bytes na interface MI_01.
- Global: 0x84 -> 0x04(global) -> 0x0A, com R/G/B nos offsets 29/30/31 do 0x0A.
- Individual: 0x84 -> 0x04(individual) -> 0x06, três planos de 126 bytes: A=8+N, B=134+N, C=260+N.
Hipóteses (precisam de teste no teclado): A=R, C=G, B=B; valores intermediários (0-255) por canal;
começar do snapshot com os três planos zerados como estado "tudo apagado".
Não se inventa nenhum byte: os relatórios saem dos templates (ucal_pro.json) e só os offsets acima mudam.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from pathlib import Path

from ..color import BLACK, RGB
from .base import Device, HardwareEffect, Zone

log = logging.getLogger(__name__)

VID, PID, INTERFACE, LENGTH = 0x258A, 0x010C, "mi_01", 520
GLOBAL_RGB = (29, 30, 31)
PLANE_A, PLANE_B, PLANE_C, SLOTS = 8, 134, 260, 126
CHANNEL_PLANES = {"r": PLANE_A, "g": PLANE_C, "b": PLANE_B}  # inferência condicional (ver docstring)
TAIL = (386, 520)
MIN_INTERVAL = 1.0  # entre duas gravações
SETTLE = 0.6  # espera a luz parar de mudar (ex.: arrastando a cor) antes de gravar
REPORT_GAP = 0.004  # pausa entre os 3 relatórios de uma transação


def templates() -> dict[str, bytes]:
    """Os 6 relatórios capturados, conferidos pelo SHA-256 antes de qualquer uso."""
    data = json.loads((Path(__file__).with_name("ucal_pro.json")).read_text(encoding="utf-8"))
    out = {}
    for key, t in data["templates"].items():
        body = bytes.fromhex(t["hex"])
        if len(body) != LENGTH or body[0] != 0x06 or hashlib.sha256(body).hexdigest() != t["sha256"]:
            raise ValueError(f"template {key} inválido")
        out[key] = body
    return out


def build_global(t: dict[str, bytes], color: RGB) -> list[bytes]:
    """0x84 -> 0x04 -> 0x0A com os templates globais; só os 3 bytes RGB do 0x0A mudam."""
    body = bytearray(t["global:0x0a"])
    body[GLOBAL_RGB[0]], body[GLOBAL_RGB[1]], body[GLOBAL_RGB[2]] = color.r, color.g, color.b
    return [t["global:0x84"], t["global:0x04"], bytes(body)]


def blank_individual(t: dict[str, bytes]) -> bytes:
    """Snapshot capturado com os três planos zerados (cabeçalho e cauda 386-519 preservados)."""
    body = bytearray(t["individual:0x06"])
    for start in (PLANE_A, PLANE_B, PLANE_C):
        body[start:start + SLOTS] = bytes(SLOTS)
    return bytes(body)


def build_individual(t: dict[str, bytes], base: bytes, slots: dict[int, RGB]) -> list[bytes]:
    """0x84 -> 0x04 -> 0x06 com os templates individuais; só os bytes dos slots pedidos mudam."""
    body = bytearray(base)
    for n, c in slots.items():
        if not 0 <= n < SLOTS:
            raise ValueError(f"slot {n} fora de 0-{SLOTS - 1}")
        body[CHANNEL_PLANES["r"] + n] = c.r
        body[CHANNEL_PLANES["g"] + n] = c.g
        body[CHANNEL_PLANES["b"] + n] = c.b
    return [t["individual:0x84"], t["individual:0x04"], bytes(body)]


# --------------------------------------------------------------- layout físico
# Disposição 75% do Ucal Pro (fileira F, números, letras, navegação à direita, setas). O knob não tem LED.
def _row(y, start, keys):
    """keys: nome ou (nome, largura[, altura]) ou ("+", espaço)."""
    out, x = [], start
    for k in keys:
        name, w, h = (k, 1, 1) if isinstance(k, str) else (k + (1,))[:3] if len(k) == 2 else k
        if name != "+":
            out.append((name, x, y, w, h))
        x += w
    return out


# ABNT2 75% do Ucal Pro K673 (foto oficial vista de cima), em unidades de tecla. 82 LEDs; o knob (acima do Ins)
# não tem LED. F1 começa a 1 tecla do Esc, os grupos de F têm meia tecla entre si, a coluna da direita
# (Ins, Del, PgUp, PgDn) fica meia tecla afastada e as setas um pouco mais baixas.
GEOMETRY = [
    _row(0, 0, ["Escape", ("+", 1), "F1", "F2", "F3", "F4", ("+", .5), "F5", "F6", "F7", "F8", ("+", .5),
                "F9", "F10", "F11", "F12"]),
    _row(1.25, 0, ["'", "1", "2", "3", "4", "5", "6", "7", "8", "9", "0", "-", "=", ("Backspace", 2),
                   ("+", .5), "Insert"]),
    _row(2.25, 0, [("Tab", 1.5), "Q", "W", "E", "R", "T", "Y", "U", "I", "O", "P", "´", "[",
                   ("+", .25), ("Enter", 1.25, 2), ("+", .5), "Delete"]),
    _row(3.25, 0, [("Caps Lock", 1.75), "A", "S", "D", "F", "G", "H", "J", "K", "L", "Ç", "~", "]",
                   ("+", 1.75), "Page Up"]),
    _row(4.25, 0, [("Left Shift", 1.25), "\\", "Z", "X", "C", "V", "B", "N", "M", ",", ".", ";",
                   ("/", 1.75), ("+", .25), "Up Arrow", ("+", .25), "Page Down"]),
    _row(5.25, 0, [("Left Control", 1.25), ("Left Windows", 1.25), ("Left Alt", 1.25), ("Space", 6.25),
                   "Right Alt", "Fn", "Right Control", ("+", .25), "Left Arrow", "Down Arrow", "Right Arrow"]),
]
ARROW_DROP = 0.15  # o bloco das setas fica um pouco abaixo da fileira
GEOMETRY = [[(k, x, y + (ARROW_DROP if k.endswith("Arrow") else 0), w, h) for k, x, y, w, h in r] for r in GEOMETRY]
ROWS = [[k[0] for k in r] for r in GEOMETRY]
SHORT = {"Escape": "Esc", "Insert": "Ins", "Delete": "Del", "Backspace": "Bksp", "Page Up": "PgUp",
         "Page Down": "PgDn", "Caps Lock": "Caps", "Left Shift": "Shift", "Left Control": "Ctrl",
         "Right Control": "Ctrl", "Left Windows": "Win", "Left Alt": "Alt", "Right Alt": "Alt", "Up Arrow": "↑",
         "Down Arrow": "↓", "Left Arrow": "←", "Right Arrow": "→", "Space": ""}
# Os 82 slots que acendem na captura. O firmware usa uma grade de 21 colunas x 6 linhas, por coluna:
# slot = 6 * coluna + linha. Cada linha da grade tem exatamente as teclas da fileira (13, 15, 14, 15, 15, 10);
# o Enter ISO acende pela linha de baixo (a do Caps).
ACTIVE_SLOTS = [0, 1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 24, 25, 26, 27, 28,
                30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 42, 43, 44, 45, 46, 48, 49, 50, 51, 52, 53, 54, 55, 56,
                57, 58, 59, 60, 61, 62, 63, 64, 65, 66, 67, 68, 69, 72, 73, 74, 75, 76, 78, 79, 81, 82, 83, 88, 89,
                91, 92, 93, 94, 95]


def layout_zone() -> Zone:
    cols = max(len(r) for r in GEOMETRY)
    keys, geo = [], []
    for r in GEOMETRY:
        for i in range(cols):
            k = r[i] if i < len(r) else None
            keys.append(k[0] if k else "")
            geo.append(tuple(k[1:]) if k else None)
    labels = [SHORT.get(k, k) for k in keys]
    z = Zone("Teclado", len(keys), (len(GEOMETRY), cols), labels, keys, geo)
    z.knobs = [(15.5, 0, 1, 1)]  # o knob (sem LED) acima do Ins, só no desenho
    z.naming = "abnt"  # nomes pelas legendas ABNT2 (camadas: tecla pressionada -> LED pela posição)
    return z


def default_mapping() -> dict[str, int]:
    """Tecla -> slot pela grade do firmware: em cada linha, as teclas da esquerda para a direita."""
    rows = [list(r) for r in ROWS]
    rows[2].remove("Enter")
    rows[3].insert(rows[3].index("Page Up"), "Enter")
    out = {}
    for r, keys in enumerate(rows):
        slots = sorted(n for n in ACTIVE_SLOTS if n % 6 == r)
        assert len(slots) == len(keys), (r, len(slots), len(keys))
        out.update(zip(keys, slots))
    return out


# ------------------------------------------------------------------- aparelho
class _NoTransport:
    def close(self) -> None:
        pass


class UcalTransport:
    """Abre a coleção certa e escreve transações inteiras, uma de cada vez (sem intercalar)."""

    def __init__(self, path: str) -> None:
        from . import hidwin

        self.hid = hidwin
        self.path = path
        self.handle = None
        self.lock = threading.Lock()

    def send(self, reports: list[bytes]) -> None:
        with self.lock:
            for attempt in (1, 2):  # uma reconexão se o handle caiu (teclado desconectado/reconectado)
                if self.handle is None:
                    self.handle = self.hid.open_path(self.path)
                    if self.handle is None:
                        raise OSError("não foi possível abrir o Ucal Pro (desconectado ou em uso)")
                ok = True
                for r in reports:
                    if len(r) != LENGTH or r[0] != 0x06:
                        raise ValueError("relatório fora do formato capturado")
                    if not self.hid.set_feature(self.handle, r):
                        ok = False
                        break
                    time.sleep(REPORT_GAP)  # o firmware perde relatórios colados um no outro
                if ok:
                    return
                log.warning("Ucal Pro: falha ao escrever o relatório 0x%02X (tentativa %d)", r[1], attempt)
                self.close()
            raise OSError("o Ucal Pro recusou o relatório")

    def close(self) -> None:
        if self.handle is not None:
            self.hid.close(self.handle)
            self.handle = None


def _quant(c: RGB) -> RGB:
    """Arredonda em degraus de 8: diferenças invisíveis não viram uma transação USB a mais."""
    return RGB(min(255, (c.r + 4) & ~7), min(255, (c.g + 4) & ~7), min(255, (c.b + 4) & ~7))


class UcalProDevice(Device):
    """O comando capturado grava a luz na memória do teclado (como o "salvar" do app da Redragon): cada envio
    regrava e o teclado pisca. Por isso ``static_only``: o motor manda só uma imagem quando o efeito muda, e aqui
    ela só é gravada depois que parar de mudar.

    Envio por uma thread própria: só o quadro mais recente, em ritmo fixo, uma transação por vez.

    O motor de efeitos nunca espera o USB (a escrita de Feature Report bloqueia), quadros repetidos não saem
    e, se o teclado cair, a thread reconecta com espera crescente sem travar o app.
    """

    kind = "ucal"
    static_only = True

    def __init__(self, transport, mapping: dict[str, int] | None = None) -> None:
        super().__init__(_NoTransport(), "Redragon Ucal Pro", "258A:010C")
        self.io = transport
        self.t = templates()
        self.base = blank_individual(self.t)
        # nome da tecla -> slot HID (calibrado pela pessoa); o mesmo dicionário da configuração, para salvar
        self.mapping = mapping if mapping is not None else {}
        self._zone = layout_zone()
        self._cv = threading.Condition()
        self._want: dict[int, RGB] | None = None  # quadro mais recente ainda não enviado
        self._sent: dict[int, RGB] | None = None  # último quadro que o teclado recebeu
        self._want_at = 0.0  # quando o quadro pendente mudou pela última vez
        self._stop = False
        self._thread: threading.Thread | None = None

    @property
    def id(self) -> str:
        return "ucal:258A:010C"

    @property
    def type_name(self) -> str:
        return "Teclado"

    @property
    def zones(self) -> list[Zone]:
        return [self._zone]

    def hardware_effects(self) -> list[HardwareEffect]:
        return [HardwareEffect("global", "Cor única (comando global do teclado)", 1, False, False, False)]

    def _drop_pending(self) -> None:
        with self._cv:
            self._want = None
            self._sent = None

    def apply_hardware_effect(self, effect_id, colors=None, speed=2, direction=1) -> None:
        if effect_id == "global":
            self._drop_pending()  # um quadro de efeito na fila não pode sobrescrever a cor única
            self.io.send(build_global(self.t, (colors or [RGB(255, 255, 255)])[0]))

    def slots_for(self, colors: list[RGB]) -> dict[int, RGB]:
        """Cor de cada slot: a calibração da pessoa vale; o resto usa o mapa provisório."""
        used = set(self.mapping.values())
        prov = {k: n for k, n in default_mapping().items() if n not in used}
        out = {}
        for i, key in enumerate(self._zone.keys):
            n = self.mapping.get(key, prov.get(key))
            if n is not None and i < len(colors):
                out[n] = colors[i]
        return out

    def send_slots(self, slots: dict[int, RGB]) -> None:
        """Envio imediato (calibração); descarta o quadro pendente do efeito."""
        self._drop_pending()
        self.io.send(build_individual(self.t, self.base, slots))

    def set_frame(self, frame: dict[int, list[RGB]]) -> None:
        slots = {n: _quant(c) for n, c in self.slots_for(frame.get(0) or []).items()}
        with self._cv:
            if slots == self._sent or slots == self._want:
                return
            self._want = slots
            self._want_at = time.monotonic()
            if self._thread is None or not self._thread.is_alive():
                self._stop = False
                self._thread = threading.Thread(target=self._run, name="ucal-tx", daemon=True)
                self._thread.start()
            self._cv.notify()

    def _run(self) -> None:
        backoff = 0.0
        last = 0.0
        while True:
            with self._cv:
                while not self._stop and (self._want is None or self._want == self._sent):
                    self._cv.wait(1.0)
                if self._stop:
                    return
            wait = MIN_INTERVAL - (time.monotonic() - last)
            if wait > 0:  # no máximo uma gravação a cada MIN_INTERVAL
                time.sleep(wait)
            while True:  # só grava quando a luz parar de mudar
                with self._cv:
                    calm = SETTLE - (time.monotonic() - self._want_at)
                if calm <= 0 or self._stop:
                    break
                time.sleep(min(calm, 0.1))
            with self._cv:
                slots = self._want  # o mais recente (os intermediários foram descartados)
                if slots is None or slots == self._sent:
                    continue
            try:
                self.io.send(build_individual(self.t, self.base, slots))
                with self._cv:
                    self._sent = slots
                    if self._want == slots:
                        self._want = None
                if backoff:
                    log.info("Ucal Pro: conexão de volta")
                backoff = 0.0
            except (OSError, ValueError) as exc:
                if not backoff:
                    log.warning("Ucal Pro: %s; tentando de novo", exc)
                self.io.close()
                backoff = min(5.0, (backoff or 0.5) * 2)  # 1 s, 2 s, 4 s, 5 s...
                time.sleep(backoff)
            last = time.monotonic()

    def flush(self, timeout: float = 2.0) -> None:
        """Espera o quadro pendente sair (usado nos testes)."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            with self._cv:
                if self._want is None:
                    return
            time.sleep(0.01)

    def close(self) -> None:
        with self._cv:
            self._stop = True
            self._cv.notify()
        if self._thread is not None:
            self._thread.join(timeout=1.0)
        self.io.close()


def detect(mapping: dict[str, int] | None = None) -> UcalProDevice | None:
    from . import hidwin

    try:
        info = hidwin.find(VID, PID, INTERFACE, LENGTH)
    except Exception as exc:
        log.warning("Ucal Pro: falha ao listar HID: %s", exc)
        return None
    if info is None:
        return None
    log.info("Ucal Pro encontrado: %s (usage page 0x%04X, usage 0x%04X)", info.path, info.usage_page, info.usage)
    return UcalProDevice(UcalTransport(info.path), mapping)
