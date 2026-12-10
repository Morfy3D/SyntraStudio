"""Moldura dos relatórios do Redragon Vampire Elite M686 (sem Qt, sem I/O).

Tudo vem da leitura estática do ``OemDrv.exe`` do software oficial v3.1 (nada executado); ver
``docs/hardware/redragon-m686-mouse.md``. **Só há montagem de comandos de leitura**: não existe construtor de escrita
aqui de propósito, até o mapa de memória estar confirmado e o usuário concordar com gravações.

- Comando: Feature Report de 17 bytes, ``ID 0x08`` + 16 bytes; o último é ``(0x55 − soma(bytes 0..15)) & 0xFF``.
- Resposta: Input Report de 17 bytes, ``ID 0x09`` + 16 bytes; o primeiro dos 16 repete o comando.
- ``0x0A`` no lugar do comando é um evento que o mouse manda sozinho.
"""
from __future__ import annotations

from dataclasses import dataclass

OUT_REPORT_ID = 0x08
IN_REPORT_ID = 0x09
REPORT_LEN = 17
CMD_READ = 0x08          # "ReadEEPROM" do software oficial
EVENT = 0x0A
READ_CHUNK = 10          # o software lê/escreve em blocos de 10 bytes
USAGE_PAGE_FEATURE, USAGE_FEATURE = 0xFF02, 0x02    # coleção por onde o software envia
USAGE_PAGE_INPUT = 0xFF01                            # coleção de onde o software lê as respostas
SENSORS = {0: 0x3325, 1: 0x3335, 2: 0x3330}          # nibble alto da versão do firmware -> sensor PixArt


def checksum(first_16: bytes) -> int:
    """``0x55 − soma`` dos 16 primeiros bytes do relatório (inclui o ID 0x08)."""
    if len(first_16) != 16:
        raise ValueError("o checksum cobre exatamente os 16 primeiros bytes")
    return (0x55 - sum(first_16)) & 0xFF


def build_command(cmd: int, args: bytes = b"") -> bytes:
    """Relatório de 17 bytes: ID, comando, até 14 bytes de argumentos, zeros e checksum no byte 16."""
    if not 0 <= cmd <= 0xFF or len(args) > 14:
        raise ValueError("comando inválido")
    body = bytes([OUT_REPORT_ID, cmd]) + bytes(args)
    body = body.ljust(16, b"\0")
    return body + bytes([checksum(body)])


def build_read(addr: int, length: int) -> bytes:
    """Leitura da memória do mouse: ``[08] 08 00 hi lo len …`` (``length`` até 10)."""
    if not 0 <= addr <= 0xFFFF or not 1 <= length <= READ_CHUNK:
        raise ValueError("endereço ou tamanho fora do que o software oficial usa")
    return build_command(CMD_READ, bytes([0, addr >> 8, addr & 0xFF, length]))


@dataclass
class Reply:
    cmd: int
    payload: bytes   # os 16 bytes depois do ID

    @property
    def is_event(self) -> bool:
        return self.cmd == EVENT

    @property
    def ok(self) -> bool:
        """Para escrita/leitura o byte 1 é o status e 0 significa sucesso (o software confere assim)."""
        return len(self.payload) > 1 and self.payload[1] == 0


def parse_reply(report: bytes) -> Reply | None:
    """Input Report de 17 bytes com ID 9; qualquer outra coisa (tamanho, ID) é ignorada."""
    if len(report) != REPORT_LEN or report[0] != IN_REPORT_ID:
        return None
    return Reply(report[1], bytes(report[1:]))


def parse_read_reply(reply: Reply, addr: int, length: int) -> bytes | None:
    """Dados de uma resposta de leitura: ``[08, status, hi, lo, len, dados…]``.

    Devolve ``None`` se não for a resposta desse pedido (comando, status ou endereço diferentes)."""
    p = reply.payload
    if reply.cmd != CMD_READ or not reply.ok or len(p) < 5 + length:
        return None
    if (p[2] << 8 | p[3]) != addr or p[4] != length:
        return None
    return bytes(p[5:5 + length])


def sensor_from_version(word: int) -> int | None:
    """O software escolhe o sensor pelo nibble alto da versão do firmware (0→3325, 1→3335, 2→3330)."""
    return SENSORS.get((word & 0xFFFF) >> 12)


def hexdump(base: int, data: bytes) -> str:
    return " ".join(f"{b:02x}" for b in data) if not base else f"{base:04x}: " + " ".join(f"{b:02x}" for b in data)
