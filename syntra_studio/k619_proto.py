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

**Personalizado (cor por tecla, modo 21)**, decifrado em 11/12/2026 (``0x40e210``/``0x40e0a0`` do ``KeyboardDrv.exe``): é o mesmo
"Gaoshou" do ``Cfg.ini`` (``GaoshouIndex=20``, base 0). Para mostrar uma imagem por tecla o software grava, **antes** do C6, as páginas
``CC`` e ``D0`` (cabeçalho ``09 <bloco> 00 40 00 00 00`` + 1024 bytes; sem leitura no software) e depois o C6 com ``rec[6] = 1``,
``rec[7] = 21`` e ``rec[8] = 0x20 + grupo`` (``StartGp = 0x20``; a leitura real do usuário tem ``rec[8] = 0x20``, grupo 0). A tabela das
duas páginas tem ``GaoshouGroupNum = 5`` grupos de 378 bytes (1890 no total, o resto da página ``D0`` é zero), cada um com três
planos de 126 bytes (R, depois G, depois B), indexados pela posição da tecla na grade de 21 colunas x 6 linhas, ``linha * 21 + coluna``
(o último número de cada linha ``Kn`` do ``Cfg.ini``). Tecla sem cor fica preta.

Nenhum outro bloco (``D8`` = teclas, macros) é montado aqui: gravar tecla errada pode deixar o teclado sem teclas.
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
PAGE_BLOCKS = (0xCC, 0xD0)                       # páginas da imagem por tecla (função 0x446e60: op 9, 1024 bytes cada)
PAGE_LEN = 0x400
GROUPS, PLANE, GROUP_LEN = 5, 126, 378           # grupos de cor por tecla, bytes de um plano e de um grupo (3 planos)
TABLE_LEN = GROUPS * GROUP_LEN                   # 1890
GROUP_BASE = 0x20                                # rec[8] = StartGp (0x20) + grupo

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


# Posição (linha * 21 + coluna) do LED de cada tecla do desenho, tirada das linhas ``Kn`` do ``Cfg.ini`` do software oficial. O
# desenho do Syntra é ANSI e o ``Cfg.ini`` é do teclado completo ABNT/ISO: nas teclas que mudam de formato (Enter, \, Shift) vão as
# posições dos dois formatos (LED que não existe no teclado é só ignorado). G1-G5 e M1-M4/MR não têm posição no software oficial.
KEY_SLOTS: dict[str, tuple[int, ...]] = {
    "Escape": (0,), "F1": (2,), "F2": (3,), "F3": (4,), "F4": (5,), "F5": (6,), "F6": (7,), "F7": (8,), "F8": (9,), "F9": (10,),
    "F10": (11,), "F11": (12,), "F12": (13,), "PrtSc": (14,), "Scroll Lock": (15,), "Pause": (16,),
    "`": (21,), "1": (22,), "2": (23,), "3": (24,), "4": (25,), "5": (26,), "6": (27,), "7": (28,), "8": (29,), "9": (30,),
    "0": (31,), "-": (32,), "=": (33,), "Backspace": (34,), "Insert": (35,), "Home": (36,), "Page Up": (37,),
    "Num Lock": (38,), "Num /": (39,), "Num *": (40,), "Num -": (41,),
    "Tab": (42,), "Q": (43,), "W": (44,), "E": (45,), "R": (46,), "T": (47,), "Y": (48,), "U": (49,), "I": (50,), "O": (51,),
    "P": (52,), "[": (53,), "]": (54,), "\\": (55,), "Delete": (56,), "End": (57,), "Page Down": (58,),
    "Num 7": (59,), "Num 8": (60,), "Num 9": (61,), "Num +": (62,),
    "Caps Lock": (63,), "A": (64,), "S": (65,), "D": (66,), "F": (67,), "G": (68,), "H": (69,), "J": (70,), "K": (71,),
    "L": (72,), ";": (73,), "'": (74,), "Enter": (76, 75), "Num 4": (80,), "Num 5": (81,), "Num 6": (82,),
    "Left Shift": (84, 85), "Z": (86,), "X": (87,), "C": (88,), "V": (89,), "B": (90,), "N": (91,), "M": (92,), ",": (93,),
    ".": (94,), "/": (95,), "Right Shift": (97, 96), "Up Arrow": (99,), "Num 1": (101,), "Num 2": (102,), "Num 3": (103,),
    "Num Enter": (104,),
    "Left Control": (105,), "Left Windows": (106,), "Left Alt": (107,), "Space": (110,), "Right Alt": (113,), "Fn": (114,),
    "Menu": (115,), "Right Control": (118,), "Left Arrow": (119,), "Down Arrow": (120,), "Right Arrow": (121,),
    "Num 0": (122,), "Num .": (124,),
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
        raise ProtocolError("o modo Personalizado (cor por tecla) é gravado por with_custom, junto com as páginas de cor")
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


def with_custom(data: bytes) -> bytes:
    """Cópia de ``data`` no modo Personalizado: ``rec[6] = 1``, ``rec[7] = 21`` e o grupo de cores (``rec[8]``).

    Só é preciso que o grupo escolhido seja um dos 5 conhecidos; se o teclado devolver outro valor, volta ao grupo 0. Todo o resto
    fica como o teclado devolveu. As cores em si vão nas páginas ``CC``/``D0`` (``page_reports``), gravadas antes deste bloco."""
    validate(data)
    out = bytearray(data)
    out[REC0 + 6] = 1
    out[REC0 + 7] = CUSTOM
    if not GROUP_BASE <= out[REC0 + 8] < GROUP_BASE + GROUPS:
        out[REC0 + 8] = GROUP_BASE
    return bytes(out)


def custom_table(colors: dict[str, tuple[int, int, int]]) -> bytes:
    """Tabela das páginas ``CC``/``D0``: a mesma imagem nos 5 grupos, três planos (R, G, B) de 126 posições cada. Sem cor = preto."""
    plane = [bytearray(PLANE) for _ in range(3)]
    for name, rgb in colors.items():
        slots = KEY_SLOTS.get(name)
        if slots is None:
            continue                      # G1-G5, M1-M4 e MR não têm LED conhecido
        if len(rgb) != 3 or not all(isinstance(v, int) and 0 <= v <= 255 for v in rgb):
            raise ProtocolError("cor fora de 0-255")
        for slot in slots:
            for i in range(3):
                plane[i][slot] = rgb[i]
    group = bytes(plane[0]) + bytes(plane[1]) + bytes(plane[2])
    return group * GROUPS


def page_reports(table: bytes) -> list[bytes]:
    """Os dois relatórios (ID 6 + 0x407 bytes) que gravam a tabela: ``CC`` com os 1024 primeiros bytes e ``D0`` com o resto."""
    if len(table) != TABLE_LEN:
        raise ProtocolError("tabela de cores com tamanho inesperado")
    padded = table + bytes(2 * PAGE_LEN - TABLE_LEN)
    out = []
    for n, block in enumerate(PAGE_BLOCKS):
        body = bytearray(0x407)
        body[:7] = bytes([0x09, block, 0, 0x40, 0, 0, 0])
        body[7:7 + PAGE_LEN] = padded[n * PAGE_LEN:(n + 1) * PAGE_LEN]
        out.append(bytes([6]) + bytes(body))
    return out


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
