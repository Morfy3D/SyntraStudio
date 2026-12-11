"""Formato dos blocos de luz do Redragon Horus K619 RGB (``258A:0049``): sem Qt e sem USB.

Decifrado do ``KeyboardDrv.exe`` 1.6.6 (só leitura do arquivo, nada executado) e **conferido com uma leitura real do teclado do
usuário** (``tests/fixtures/k619-leitura-real.txt``, 11/12/2026). Ver ``docs/hardware/redragon-k619.md``.

Bloco **C6** (o relatório de dados, ID 6, tem ``06 <op> <bloco> 00 00 00 00 00`` e depois 136 bytes úteis, ``DATA``):

* ``DATA[0]`` = perfil ativo (0). Cada perfil ocupa ``0x7B`` (123) bytes, a partir de ``DATA[6]``; só o perfil 0 cabe nos 136 bytes.
* ``rec`` = ``DATA[6 + 0x7B * perfil:]``: ``rec[0:2]`` = ``5A A5`` (assinatura); ``rec[6]`` = 0 e ``rec[7]`` = o modo de luz atual
  (o mesmo número da linha ``LedOptN`` do ``Cfg.ini``; 0 = desligado). É exatamente o que a função "trocar de modo" do software
  grava (``0x447230``): ``rec[6] = 0``, ``rec[7] = índice do modo``.
* ``rec[22:24]`` = ``FF FF``; a partir de ``rec[24]`` há **um par de bytes por modo** (22 pares, na ordem dos modos; o par do modo 21
  fica sob a assinatura ``5A A5`` em ``rec[64:66]``, então só existem pares reais para os outros): ``byte0 = (direção << 4) | cor``
  (cor 0-6 = posição na paleta do modo, 7 = colorido) e ``byte1 = (velocidade << 4) | brilho`` (velocidade 1-4, brilho 0-9).
  Na leitura do usuário: ``07 39`` (colorido, velocidade 3, brilho 9) em quase todos e ``00 10`` no modo 22 (desligado, brilho 0).

Bloco **C8** (paleta; só escrita no software, não há leitura): cabeçalho ``08 C8 00 40 00 00 00``, 21 bytes zero e, para cada modo,
7 cores de R,G,B (21 bytes). O Syntra só escreve cores que a pessoa escolheu e usa as 7 cores padrão do software nos demais modos.

**Hipóteses ainda não vistas no teclado real:** que ``rec[7] = 0`` desliga a luz (vem de ``LedOpt22`` ter índice 0 e do par ``00 10`` do modo 22),
que velocidade maior é mais rápida e como a paleta C8 aparece de fato.

Nenhum outro bloco (``D8`` = teclas, ``CC``/``D0``, macros) é montado aqui: gravar tecla errada pode deixar o teclado sem teclas.
"""
from __future__ import annotations

from dataclasses import dataclass

DATA_LEN = 136
DATA_AT = 8               # onde os 136 bytes começam dentro do relatório (ID 6 + op + bloco + 5 zeros)
REC0, REC_SIZE = 6, 0x7B
PAIR0 = 24                # primeiro par de modo dentro do registro
MAGIC = b"\x5a\xa5"
CUSTOM, OFF = 21, 22      # "Personalizado" (cor por tecla) e "Desligado"
N_MODES = 22
SPEED_LEVELS, MAX_BRIGHT = 4, 9
MULTI = 7                 # cor "colorido"
PAL_SLOTS = 7
HEAD_C6 = bytes([0x03, 0xC6, 0, 0, 0, 0, 0])     # op de escrita e bloco (igual ao software, função 0x446cd0)
HEAD_C8 = bytes([0x08, 0xC8, 0, 0x40, 0, 0, 0])  # idem, função 0x4470a0

# As 7 cores padrão da paleta do software oficial (``COLORREF`` do código, R,G,B).
DEFAULT_PALETTE = [(255, 0, 0), (0, 0, 255), (0, 255, 0), (128, 0, 255), (250, 198, 3), (250, 3, 106), (250, 0, 250)]


@dataclass(frozen=True)
class ModeOpt:
    """O que o software oficial permite em cada modo (``LedOptN`` do ``Cfg.ini``): velocidade, brilho, direção, colorido, cor."""

    speed: bool
    light: bool
    direction: bool
    multi: bool
    color: bool


def _opt(speed, light, direct, rnd, color) -> ModeOpt:
    return ModeOpt(bool(speed), bool(light), bool(direct), bool(rnd), bool(color))


# idx: (velocidade, brilho, direção, colorido, cor) -- coluna a coluna do Cfg.ini (K916 RGB). Nenhum modo tem direção.
MODE_OPTS: dict[int, ModeOpt] = {
    1: _opt(0, 1, 0, 1, 1), 2: _opt(1, 1, 0, 1, 1), 3: _opt(1, 1, 0, 0, 0), 4: _opt(1, 1, 0, 1, 1), 5: _opt(1, 1, 0, 1, 1),
    6: _opt(1, 1, 0, 0, 0), 7: _opt(1, 1, 0, 1, 1), 8: _opt(1, 1, 0, 1, 1), 9: _opt(1, 1, 0, 1, 1), 10: _opt(1, 1, 0, 1, 1),
    11: _opt(1, 1, 0, 1, 1), 12: _opt(1, 1, 0, 1, 1), 13: _opt(1, 1, 0, 1, 1), 14: _opt(1, 1, 0, 1, 1), 15: _opt(1, 1, 0, 0, 0),
    16: _opt(1, 1, 0, 0, 0), 17: _opt(1, 1, 0, 0, 0), 18: _opt(1, 1, 0, 1, 1), 19: _opt(1, 1, 0, 1, 1), 20: _opt(1, 1, 0, 1, 1),
    CUSTOM: _opt(0, 0, 0, 0, 0), OFF: _opt(0, 0, 0, 0, 0),
}


class ProtocolError(ValueError):
    """O bloco lido não tem a forma que o software oficial espera: nada deve ser gravado."""


def data_of(report: bytes) -> bytes:
    """Os 136 bytes úteis de uma resposta de leitura do C6 (``06 83 C6 00 00 00 00 00`` + dados)."""
    if len(report) < DATA_AT + DATA_LEN:
        raise ProtocolError("resposta do teclado curta demais")
    if report[0] != 6 or report[1] != 0x83 or report[2] != 0xC6:
        raise ProtocolError(f"resposta inesperada ({report[:3].hex(' ')})")
    return bytes(report[DATA_AT:DATA_AT + DATA_LEN])


def validate(data: bytes) -> None:
    """Confere a forma do bloco (assinaturas e perfil 0). Levanta ``ProtocolError`` se não for o formato conhecido."""
    if len(data) != DATA_LEN:
        raise ProtocolError("bloco de luz com tamanho diferente de 136 bytes")
    if data[0] != 0:
        raise ProtocolError(f"perfil ativo {data[0]}: só o perfil 0 é conhecido")
    r = REC0
    if data[r:r + 2] != MAGIC or data[r + 64:r + 66] != MAGIC or data[r + 22:r + 24] != b"\xff\xff":
        raise ProtocolError("assinaturas do bloco de luz não conferem (firmware diferente do conhecido?)")


def mode_of(data: bytes) -> int | None:
    """Modo atual (1-22) ou ``None`` se o byte não for um modo conhecido."""
    idx = data[REC0 + 7]
    if idx == 0:
        return OFF
    return idx if 1 <= idx <= CUSTOM else None


def pair_of(data: bytes, mode: int) -> tuple[int, int] | None:
    """(byte da cor, byte de velocidade/brilho) do modo, ou ``None`` se o modo não tem par próprio (Personalizado)."""
    if mode == CUSTOM or not 1 <= mode <= N_MODES:
        return None
    at = REC0 + PAIR0 + 2 * (mode - 1)
    return data[at], data[at + 1]


@dataclass
class Look:
    """O visual de um modo como o teclado guarda: ``speed`` 1-4, ``bright`` 0-9, ``color`` 0-6 (paleta) ou 7 (colorido)."""

    speed: int
    bright: int
    color: int


def read_look(data: bytes, mode: int) -> Look | None:
    p = pair_of(data, mode)
    if p is None:
        return None
    return Look(speed=p[1] >> 4, bright=p[1] & 0xF, color=p[0] & 0xF)


def speed_level(speed: float) -> int:
    """0-1 (controle na tela) -> 1-4 (teclado)."""
    return 1 + min(SPEED_LEVELS - 1, max(0, round(float(speed) * (SPEED_LEVELS - 1))))


def bright_level(bright: float) -> int:
    return min(MAX_BRIGHT, max(0, round(float(bright) * MAX_BRIGHT)))


def speed_value(level: int) -> float:
    return min(1.0, max(0.0, (level - 1) / (SPEED_LEVELS - 1)))


def bright_value(level: int) -> float:
    return min(1.0, max(0.0, level / MAX_BRIGHT))


def with_mode(data: bytes, mode: int, look: Look | None = None) -> bytes:
    """Cópia de ``data`` com o modo escolhido e, se ``look`` vier, o par de bytes desse modo.

    Mexe só em ``rec[6]``, ``rec[7]`` e nos 2 bytes do modo; todo o resto fica como o teclado devolveu. Em modos que não aceitam cor
    ou velocidade (``MODE_OPTS``) esses campos continuam como estavam. ``Personalizado`` não é gravado (as cores por tecla ainda não
    são conhecidas)."""
    validate(data)
    if mode == CUSTOM:
        raise ProtocolError("o modo Personalizado (cor por tecla) ainda não pode ser gravado")
    if not 1 <= mode <= N_MODES:
        raise ProtocolError(f"modo {mode} desconhecido")
    out = bytearray(data)
    out[REC0 + 6] = 0
    out[REC0 + 7] = 0 if mode == OFF else mode
    opt = MODE_OPTS[mode]
    if look is not None and mode != OFF:
        at = REC0 + PAIR0 + 2 * (mode - 1)
        c, s = out[at], out[at + 1]
        if opt.color or opt.multi:
            if look.color == MULTI and not opt.multi:
                raise ProtocolError("este modo não aceita o colorido")
            if look.color != MULTI and not opt.color:
                raise ProtocolError("este modo não aceita escolher a cor")
            if not 0 <= look.color <= MULTI:
                raise ProtocolError("cor fora da paleta")
            c = (c & 0xF0) | look.color
        speed = s >> 4
        bright = s & 0xF
        if opt.speed:
            if not 1 <= look.speed <= SPEED_LEVELS:
                raise ProtocolError("velocidade fora de 1 a 4")
            speed = look.speed
        if opt.light:
            if not 0 <= look.bright <= MAX_BRIGHT:
                raise ProtocolError("brilho fora de 0 a 9")
            bright = look.bright
        out[at], out[at + 1] = c, (speed << 4) | bright
    return bytes(out)


def c6_report(data: bytes) -> bytes:
    """Relatório completo (ID 6 + 0x407 bytes) que grava o bloco C6, igual ao do software oficial."""
    validate(data)
    body = bytearray(0x407)
    body[:len(HEAD_C6)] = HEAD_C6
    body[7:7 + DATA_LEN] = data
    return bytes([6]) + bytes(body)


def c8_report(custom: dict[int, tuple[int, int, int]]) -> bytes:
    """Relatório que grava a paleta: padrão do software em todos os modos, com a cor 0 trocada nos modos de ``custom``."""
    body = bytearray(0x407)
    body[:len(HEAD_C8)] = HEAD_C8
    at = 7 + 21                       # 21 bytes zero (índice 0) e depois um bloco de 21 bytes por modo
    for mode in range(1, N_MODES + 1):
        pal = list(DEFAULT_PALETTE)
        if mode in custom:
            c = custom[mode]
            if not all(isinstance(v, int) and 0 <= v <= 255 for v in c):
                raise ProtocolError("cor fora de 0-255")
            pal[0] = tuple(c)
        for i, (r, g, b) in enumerate(pal):
            body[at + 3 * i:at + 3 * i + 3] = bytes((r, g, b))
        at += 21
    return bytes([6]) + bytes(body)


# --------------------------------------------------------------------------- só para testes e diagnóstico
def parse_dump(text: str, block: str) -> bytes:
    """Lê de um arquivo ``k619-leitura-*.txt`` o relatório de um bloco (``"C6"`` ou ``"D8"``)."""
    out, on = bytearray(), False
    for line in text.splitlines():
        if line.startswith("Bloco "):
            on = line.startswith(f"Bloco {block}:")
            continue
        if on and ":" in line and line.strip()[:4].isalnum():
            head, _, rest = line.strip().partition(":")
            if len(head) == 4 and all(c in "0123456789ABCDEFabcdef" for c in head):
                out += bytes.fromhex(rest.replace(" ", ""))
    return bytes(out)
