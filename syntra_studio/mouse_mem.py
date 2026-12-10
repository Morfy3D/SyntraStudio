"""Leitura (só leitura) da memória do M686: confere os checksums e mostra cada bloco.

Confirmado numa leitura real do mouse (10/12/2026): toda a memória é feita de blocos pequenos cujo último byte é
``(0x55 - soma dos bytes anteriores) & 0xFF`` (pares valor+checksum, grupos de 3 bytes+checksum e o bloco de 6 bytes+checksum
em 0xA0). O que cada bloco *significa* (DPI, cor, botão, luz) é hipótese até alguém comparar com o software do fabricante.
"""
from __future__ import annotations

from dataclasses import dataclass

IMAGE_SIZE = 0xB0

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


def report(blocks: dict[int, bytes | None]) -> str:
    img = image_from_blocks(blocks)
    if img is None:
        return "Leitura incompleta: não deu para conferir os blocos."
    decoded = decode(img)
    good = sum(b.ok for b in decoded)
    head = (f"Blocos conferidos: {good} de {len(decoded)} com checksum 0x55 − soma correto "
            "(estrutura confirmada; o significado de cada bloco ainda é hipótese).")
    return "\n".join([head] + [b.line() for b in decoded])
