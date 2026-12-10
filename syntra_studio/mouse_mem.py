"""Leitura (só leitura) da memória do M686: confere os checksums e mostra cada bloco.

Confirmado numa leitura real do mouse (10/12/2026): toda a memória é feita de blocos pequenos cujo último byte é
``(0x55 - soma dos bytes anteriores) & 0xFF`` (pares valor+checksum, grupos de 3 bytes+checksum e o bloco de 6 bytes+checksum
em 0xA0). O que cada bloco *significa* (DPI, cor, botão, luz) é hipótese até alguém comparar com o software do fabricante.
"""
from __future__ import annotations

from dataclasses import dataclass

IMAGE_SIZE = 0xB0

# Tabela DPI -> byte do sensor PMW3335 (100 a 16000, passo 100), copiada do OemDrv.exe (0x5CA670 / 0x5CA8F0).
# Corrobora a leitura real: 1000->0x0B, 4000->0x2F, 8000->0x5F, 16000->0xBD, e 2000->0x17.
DPI_STEP = 100
DPI_MIN, DPI_MAX = 100, 16000
DPI_BYTES: tuple[int, ...] = (
    0, 2, 3, 4, 5, 6, 7, 9, 10, 11, 12, 13, 14, 16, 17, 18,
    19, 20, 22, 23, 24, 25, 26, 27, 29, 30, 31, 32, 33, 35, 37, 38,
    39, 40, 41, 42, 44, 45, 46, 47, 48, 50, 51, 52, 53, 54, 56, 57,
    58, 59, 60, 62, 63, 64, 65, 66, 68, 69, 70, 71, 72, 74, 75, 76,
    77, 78, 80, 81, 82, 83, 84, 86, 87, 88, 89, 90, 92, 93, 94, 95,
    96, 98, 99, 100, 101, 102, 104, 105, 106, 107, 108, 110, 111, 112, 113, 114,
    116, 117, 118, 119, 120, 122, 123, 124, 125, 126, 128, 129, 130, 131, 132, 134,
    135, 136, 137, 138, 140, 141, 142, 143, 144, 146, 147, 148, 149, 150, 152, 153,
    154, 155, 156, 158, 159, 160, 161, 162, 164, 165, 166, 167, 168, 170, 171, 172,
    173, 174, 176, 177, 178, 179, 180, 181, 182, 183, 184, 185, 186, 187, 188, 189,
)


def dpi_to_byte(dpi: int) -> int:
    """Byte do sensor para o DPI (arredondado ao passo de 100 e limitado a 100..16000)."""
    n = max(DPI_MIN, min(DPI_MAX, int(dpi / DPI_STEP + 0.5) * DPI_STEP))
    return DPI_BYTES[n // DPI_STEP - 1]


def byte_to_dpi(value: int) -> int | None:
    """DPI para o byte guardado no mouse (None se o byte não existe na tabela)."""
    try:
        return (DPI_BYTES.index(value) + 1) * DPI_STEP
    except ValueError:
        return None

# (endereço inicial, quantidade, bytes de dado por bloco, rótulo da hipótese)
REGIONS: tuple[tuple[int, int, int, str], ...] = (
    (0x00, 6, 1, "valores de 1 byte (taxa de polling? ainda não identificado)"),
    (0x0C, 8, 3, "DPI por estágio? (x, y, 0)"),
    (0x2C, 8, 3, "cor do estágio de DPI? (R, G, B)"),
    (0x4C, 1, 1, "DpiRGB (o software lê aqui ao trocar de DPI)"),
    (0x4E, 1, 1, "valor"),
    (0x50, 1, 1, "valor"),
    (0x52, 1, 1, "valor"),
    (0x54, 1, 3, "cor? (R, G, B)"),
    (0x58, 1, 1, "LogoRGB (o software lê aqui)"),
    (0x5A, 1, 1, "valor"),
    (0x5C, 1, 1, "valor"),
    (0x5E, 1, 1, "valor"),
    (0x60, 12, 3, "botões? (tipo, parâmetro, 0)"),
    (0xA0, 1, 6, "luz principal: modo, R, G, B, código do efeito, código de velocidade"),
    (0xA7, 1, 1, "valor"),
    (0xA9, 1, 1, "valor"),
)


@dataclass
class Block:
    addr: int
    data: bytes
    check: int
    ok: bool
    note: str

    def line(self) -> str:
        shown = " ".join(f"{b:02x}" for b in self.data)
        return f"{self.addr:04x}: {shown} | {self.check:02x} {'ok' if self.ok else 'CHECKSUM NÃO CONFERE'}  ({self.note})"


def checksum(data: bytes) -> int:
    return (0x55 - sum(data)) & 0xFF


def image_from_blocks(blocks: dict[int, bytes | None]) -> bytes | None:
    """Junta os blocos lidos numa imagem 0x00..0xAF; None se faltar algum trecho."""
    img = bytearray(IMAGE_SIZE)
    seen = bytearray(IMAGE_SIZE)
    for addr, data in blocks.items():
        if data is None:
            continue
        for i, b in enumerate(data):
            if addr + i < IMAGE_SIZE:
                img[addr + i] = b
                seen[addr + i] = 1
    return bytes(img) if all(seen) else None


def decode(img: bytes) -> list[Block]:
    out: list[Block] = []
    for start, count, size, note in REGIONS:
        for i in range(count):
            a = start + i * (size + 1)
            if a + size + 1 > len(img):
                continue
            data = bytes(img[a:a + size])
            chk = img[a + size]
            out.append(Block(a, data, chk, chk == checksum(data), note))
    return out


def summary(img: bytes) -> list[str]:
    """Leitura dos estágios de DPI e das cores, pela tabela do sensor (corroborada, não testada com escrita)."""
    out = []
    for i in range(8):
        x, y, flag, _ = img[0x0C + 4 * i: 0x10 + 4 * i]
        r, g, b, _ = img[0x2C + 4 * i: 0x30 + 4 * i]
        dx, dy = byte_to_dpi(x), byte_to_dpi(y)
        out.append(f"estágio {i + 1}: DPI {dx if dx else '?'}" + ("" if dx == dy else f"/{dy if dy else '?'}")
                   + f", cor #{r:02x}{g:02x}{b:02x}")
    return out


def report(blocks: dict[int, bytes | None]) -> str:
    img = image_from_blocks(blocks)
    if img is None:
        return "Leitura incompleta: não deu para conferir os blocos."
    decoded = decode(img)
    good = sum(b.ok for b in decoded)
    head = (f"Blocos conferidos: {good} de {len(decoded)} com checksum 0x55 − soma correto "
            "(estrutura confirmada; o significado de cada bloco ainda é hipótese).")
    return "\n".join([head, "Estágios de DPI lidos (pela tabela do sensor):"] + summary(img) + [b.line() for b in decoded])
