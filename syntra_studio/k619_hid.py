"""HID do Redragon Horus K619 RGB (``258A:0049``): leitura dos blocos de configuração e **gravação só da luz** (C6, C8, CC e D0).

Tudo aqui vem do disassembly estático do ``KeyboardDrv.exe``/``Lowerdev.dll`` do software oficial (nada foi executado), ver
``docs/hardware/redragon-k619.md``. O software abre três coleções HID da página ``0xFF00``, uso 1, e as distingue pelo tamanho do
Feature Report: **6 bytes** (comandos, relatório de ID 5), **0x408 = 1032 bytes** (dados, relatório de ID 6) e 0x17E (música, não usada
aqui). Para ler um bloco o software envia ``05 <op> <bloco> 00 00 00 00`` pela coleção de comandos, espera 20 ms e lê o relatório 6 na
coleção de dados; a primeira informação da resposta repete o ``op``. Os dois blocos lidos aqui são os que o próprio software lê
antes de editar: ``0xC6`` (op ``0x83``, 136 bytes úteis) e ``0xD8`` (op ``0x84``, 1024 bytes).

Antes dos blocos o software faz a pergunta de "senha" (``GetPassword``): ``05`` + ``05 81`` e seis zeros, com resposta no relatório 5
(primeiro byte ``01`` = ok). É a primeira coisa que ele faz ao conectar; aqui ela vem primeiro, e o resultado vai para o arquivo, mas
a leitura dos blocos segue mesmo que ela falhe.

**Gravação (11/12/2026):** depois de uma leitura real do teclado do usuário, o bloco ``C6`` (perfil de luz) e a paleta ``C8`` foram
decifrados (``k619_proto.py``). ``write_light`` lê o ``C6``, confere o formato, guarda um backup, troca só os bytes de modo/cor/brilho/
velocidade, grava e **relê para conferir**. ``write_custom`` grava a imagem do modo Personalizado (cor por tecla): as páginas ``CC`` e
``D0`` (cores, sem leitura no software) e depois o C6 com o modo 21, igual ao software oficial. Só esses blocos podem ser gravados
(``WRITE_ALLOWED``): o ``D8`` (teclas) e as macros nunca são enviados, porque um byte errado deixaria o teclado sem teclas. A lógica
fica separada do transporte (``Transport``) para ser testada com um falso.
"""
from __future__ import annotations

import logging
import re
import sys
import time
from dataclasses import dataclass, field
from typing import Callable, Protocol

from . import k619_proto

log = logging.getLogger(__name__)

VID, PID = 0x258A, 0x0049
USAGE_PAGE, USAGE = 0xFF00, 1
CMD_FEATURE_LEN, DATA_FEATURE_LEN = 6, 0x408
REPORT_CMD, REPORT_DATA = 5, 6
SEND_TRIES, SEND_PAUSE_S, READ_WAIT_S = 3, 0.1, 0.02
# (nome, op de leitura, id do bloco): os mesmos pedidos que o software oficial faz antes de editar
BLOCKS = (("C6", 0x83, 0xC6), ("D8", 0x84, 0xD8))
# (op, bloco) que este módulo aceita enviar: perfil de luz (C6), paleta (C8) e as duas páginas de cor por tecla (CC, D0).
# Tudo o mais (teclas D8, macros) fica proibido.
WRITE_ALLOWED = {(0x03, 0xC6), (0x08, 0xC8), (0x09, 0xCC), (0x09, 0xD0)}
WRITE_PAUSE_S, VERIFY_WAIT_S, VERIFY_TRIES = 0.05, 0.1, 3
_ID = re.compile(r"vid_([0-9a-f]{4})&pid_([0-9a-f]{4})", re.I)


@dataclass
class Collection:
    path: str
    usage_page: int
    usage: int
    in_len: int
    out_len: int
    feature_len: int

    def line(self) -> str:
        return (f"página 0x{self.usage_page:04X} uso 0x{self.usage:02X}  entrada {self.in_len} / saída {self.out_len} / "
                f"feature {self.feature_len} bytes")


def list_collections() -> list[Collection]:
    """Interfaces HID do teclado (só abre para ler as capacidades; não envia nada)."""
    if sys.platform != "win32":
        return []
    from .devices import hidwin
    out = []
    for path in hidwin._paths():
        m = _ID.search(path)
        if not m or (int(m.group(1), 16), int(m.group(2), 16)) != (VID, PID):
            continue
        h = hidwin.open_path(path)
        if h is None:
            out.append(Collection(path, 0, 0, 0, 0, 0))
            continue
        try:
            c = hidwin.caps(h)
        finally:
            hidwin.close(h)
        if c is not None:
            out.append(Collection(path, c.UsagePage, c.Usage, c.InputReportByteLength, c.OutputReportByteLength,
                                  c.FeatureReportByteLength))
    return out


def pick(cols: list[Collection]) -> tuple[Collection | None, Collection | None]:
    """(comandos, dados): página 0xFF00 uso 1 com Feature de 6 e de 0x408 bytes. Sem o par exato, não se envia nada."""
    def one(n: int) -> Collection | None:
        return next((c for c in cols if c.usage_page == USAGE_PAGE and c.usage == USAGE and c.feature_len == n), None)

    cmd, data = one(CMD_FEATURE_LEN), one(DATA_FEATURE_LEN)
    return (cmd, data) if cmd and data else (None, None)


class Transport(Protocol):
    def send_command(self, report: bytes) -> bool: ...
    def read_command(self) -> bytes | None: ...
    def read_data(self) -> bytes | None: ...
    def send_data(self, report: bytes) -> bool: ...
    def close(self) -> None: ...


def password_request() -> bytes:
    """Pergunta de abertura do software oficial (``GetPassword``): ID 5 + ``05 81`` + 6 zeros (9 bytes)."""
    return bytes([REPORT_CMD, 0x05, 0x81, 0, 0, 0, 0, 0, 0])


def handshake(t: Transport, sleep: Callable[[float], None] = time.sleep) -> str:
    """Faz a pergunta de abertura e devolve uma linha para o arquivo. Nunca levanta e nunca impede a leitura dos blocos."""
    req = password_request()
    if not t.send_command(req):
        return f"pedido {req.hex(' ')}: o teclado não aceitou{_why(t)}"
    sleep(READ_WAIT_S)
    got = t.read_command()
    if not got:
        return f"pedido {req.hex(' ')}: sem resposta{_why(t)}"
    ok = len(got) > 1 and got[1] == 1
    return f"pedido {req.hex(' ')}: resposta {got.hex(' ')} ({'ok' if ok else 'primeiro byte diferente de 01'})"


def _why(t) -> str:
    err = getattr(t, "last_error", lambda: 0)()
    return f" (erro do Windows {err})" if err else ""


def request(op: int, block: int) -> bytes:
    """Relatório de comando que pede um bloco: ID 5, op de leitura, id do bloco e 4 zeros (7 bytes, como no software)."""
    if not 0x80 <= op <= 0xFF:
        raise ValueError("só ops de leitura (bit 0x80) são enviados por este módulo")
    return bytes([REPORT_CMD, op, block, 0, 0, 0, 0])


@dataclass
class BlockRead:
    name: str
    request: bytes
    data: bytes | None = None
    error: str = ""

    @property
    def ok(self) -> bool:
        return self.data is not None and not self.error


@dataclass
class Dump:
    collections: list[str] = field(default_factory=list)
    blocks: list[BlockRead] = field(default_factory=list)
    note: str = ""
    handshake: str = ""

    def text(self) -> str:
        lines = ["Redragon Horus K619 RGB (258A:0049): leitura somente leitura", ""]
        lines += ["Interfaces HID encontradas:"] + [f"  {c}" for c in self.collections] + [""]
        if self.note:
            lines += [self.note, ""]
        if self.handshake:
            lines += [f"Pergunta de abertura: {self.handshake}", ""]
        for b in self.blocks:
            lines.append(f"Bloco {b.name}: pedido {b.request.hex(' ')}")
            if b.error:
                lines.append(f"  erro: {b.error}")
            if b.data is not None:
                lines.append(f"  {len(b.data)} bytes:")
                for i in range(0, len(b.data), 16):
                    lines.append(f"  {i:04X}: {b.data[i:i + 16].hex(' ')}")
            lines.append("")
        return "\n".join(lines)


def read_blocks(t: Transport, sleep: Callable[[float], None] = time.sleep) -> list[BlockRead]:
    """Pede os blocos de ``BLOCKS`` um a um. Confere que a resposta começa pelo mesmo ``op`` do pedido."""
    out = []
    for name, op, block in BLOCKS:
        r = BlockRead(name, request(op, block))
        out.append(r)
        sent = False
        for _ in range(SEND_TRIES):
            if t.send_command(r.request):
                sent = True
                break
            sleep(SEND_PAUSE_S)
        if not sent:
            r.error = "o teclado não aceitou o pedido" + _why(t)
            continue
        sleep(READ_WAIT_S)
        got = None
        for _ in range(SEND_TRIES):
            got = t.read_data()
            if got:
                break
            sleep(SEND_PAUSE_S)
        if not got:
            r.error = "sem resposta do teclado" + _why(t)
        elif len(got) < 2 or got[0] != REPORT_DATA or got[1] != op:
            r.data, r.error = got, f"resposta inesperada (começa por {got[:3].hex(' ')}; esperado 06 {op:02x})"
        else:
            r.data = got
    return out


class WinTransport:
    """Abre as duas coleções (comandos e dados) e fala pelos Feature Reports, como o software oficial."""

    def __init__(self, cmd: Collection, data: Collection) -> None:
        from .devices import hidwin
        self._hid = hidwin
        self._cmd = hidwin.open_path(cmd.path)
        self._data = hidwin.open_path(data.path)
        if self._cmd is None or self._data is None:
            self.close()
            raise OSError("não foi possível abrir o teclado (outro programa pode estar usando)")

    def send_command(self, report: bytes) -> bool:
        return self._hid.set_feature(self._cmd, report)

    def read_command(self) -> bytes | None:
        # o software lê 8 bytes (ID + 7) no relatório 5, como na pergunta de abertura
        return self._hid.get_feature(self._cmd, REPORT_CMD, 8)

    def read_data(self) -> bytes | None:
        return self._hid.get_feature(self._data, REPORT_DATA, DATA_FEATURE_LEN)

    def send_data(self, report: bytes) -> bool:
        return self._hid.set_feature(self._data, report)

    def last_error(self) -> int:
        return self._hid.last_error()

    def close(self) -> None:
        for h in (getattr(self, "_cmd", None), getattr(self, "_data", None)):
            if h:
                self._hid.close(h)
        self._cmd = self._data = None


def read_keyboard(open_transport: Callable[[Collection, Collection], Transport] = WinTransport,
                  collections: Callable[[], list[Collection]] = list_collections,
                  sleep: Callable[[float], None] = time.sleep) -> Dump:
    """Leitura completa: lista as interfaces, escolhe o par exato e lê os blocos. Nunca grava."""
    cols = collections()
    d = Dump(collections=[c.line() for c in cols])
    if not cols:
        d.note = "Nenhuma interface HID do teclado (258A:0049) foi encontrada. Ele está conectado por cabo ou receptor?"
        return d
    cmd, data = pick(cols)
    if not (cmd and data):
        d.note = ("Não achei o par de interfaces que o software oficial usa (página 0xFF00, Feature de 6 e de 1032 bytes). "
                  "Nada foi enviado. Mande este texto para eu ajustar.")
        return d
    t = open_transport(cmd, data)
    try:
        d.handshake = handshake(t, sleep)
        d.blocks = read_blocks(t, sleep)
    finally:
        t.close()
    return d


# --------------------------------------------------------------------------- gravação da luz
@dataclass
class WriteResult:
    ok: bool
    message: str
    before: bytes = b""     # os 136 bytes do C6 antes de gravar (para desfazer)
    after: bytes = b""      # os 136 bytes do C6 relidos depois de gravar
    verified: bool = False
    palette_sent: bool = False
    pages_sent: bool = False      # páginas CC/D0 (cores por tecla): o software oficial não as lê, então não há como conferir


def read_c6(t: Transport, sleep: Callable[[float], None] = time.sleep) -> bytes:
    """Lê o C6 e devolve os 136 bytes úteis. Levanta ``OSError``/``ProtocolError`` se o teclado não responder como esperado."""
    name, op, block = BLOCKS[0]
    req = request(op, block)
    for _ in range(SEND_TRIES):
        if t.send_command(req):
            break
        sleep(SEND_PAUSE_S)
    else:
        raise OSError("o teclado não aceitou o pedido de leitura" + _why(t))
    sleep(READ_WAIT_S)
    got = None
    for _ in range(SEND_TRIES):
        got = t.read_data()
        if got:
            break
        sleep(SEND_PAUSE_S)
    if not got:
        raise OSError("o teclado não respondeu à leitura" + _why(t))
    return k619_proto.data_of(got)


def _send_data(t: Transport, report: bytes, sleep: Callable[[float], None]) -> bool:
    """Envia um relatório de dados; só aceita os dois blocos de luz e o tamanho exato do software oficial."""
    if len(report) != DATA_FEATURE_LEN or report[0] != REPORT_DATA or (report[1], report[2]) not in WRITE_ALLOWED:
        raise ValueError("este módulo só grava os blocos de luz (C6, C8, CC e D0)")
    for _ in range(SEND_TRIES):
        if t.send_data(report):
            return True
        sleep(SEND_PAUSE_S)
    return False


def write_light(t: Transport, mode: int, look: "k619_proto.Look | None", custom: dict[int, tuple[int, int, int]] | None = None,
                backup: Callable[[bytes], object] | None = None,
                sleep: Callable[[float], None] = time.sleep) -> WriteResult:
    """Lê, confere, guarda backup, grava a paleta (se há cores escolhidas) e o C6, e relê o C6 para comparar."""
    handshake(t, sleep)
    try:
        before = read_c6(t, sleep)
        k619_proto.validate(before)
        new = k619_proto.with_mode(before, mode, look)
        c6 = k619_proto.c6_report(new)
        c8 = k619_proto.c8_report(custom) if custom else b""
    except (OSError, k619_proto.ProtocolError) as e:
        return WriteResult(False, f"Nada foi gravado: {e}")
    if backup is not None:
        try:
            backup(before)
        except OSError as e:
            return WriteResult(False, f"Nada foi gravado: não consegui guardar o backup ({e})", before)
    sent_palette = False
    if c8:
        if not _send_data(t, c8, sleep):
            return WriteResult(False, "O teclado não aceitou a paleta de cores" + _why(t), before)
        sent_palette = True
        sleep(WRITE_PAUSE_S)
    if not _send_data(t, c6, sleep):
        return WriteResult(False, "O teclado não aceitou a gravação da luz" + _why(t), before, palette_sent=sent_palette)
    after, err = _reread(t, new, sleep)
    if after is None:
        return WriteResult(True, f"Enviado, mas não consegui reler para conferir ({err})", before, palette_sent=sent_palette)
    if after != new:
        diff = [i for i, (a, b) in enumerate(zip(new, after)) if a != b]
        return WriteResult(False, f"O teclado devolveu bytes diferentes dos enviados (posições {diff[:8]})", before, after,
                           palette_sent=sent_palette)
    return WriteResult(True, "Gravado e conferido na memória do teclado", before, after, True, sent_palette)


def write_custom(t: Transport, colors: dict[str, tuple[int, int, int]], backup: Callable[[bytes], object] | None = None,
                 sleep: Callable[[float], None] = time.sleep) -> WriteResult:
    """Grava a imagem por tecla (modo Personalizado): páginas CC e D0 e, por último, o C6 em modo 21 (a mesma ordem do software).

    O C6 é relido e comparado; as páginas de cor não têm leitura no software oficial, então a confirmação delas é visual."""
    handshake(t, sleep)
    try:
        before = read_c6(t, sleep)
        k619_proto.validate(before)
        new = k619_proto.with_custom(before)
        pages = k619_proto.page_reports(k619_proto.custom_table(colors))
        c6 = k619_proto.c6_report(new)
    except (OSError, k619_proto.ProtocolError) as e:
        return WriteResult(False, f"Nada foi gravado: {e}")
    if backup is not None:
        try:
            backup(before)
        except OSError as e:
            return WriteResult(False, f"Nada foi gravado: não consegui guardar o backup ({e})", before)
    for n, page in enumerate(pages):
        if not _send_data(t, page, sleep):
            return WriteResult(False, "O teclado não aceitou as cores das teclas" + _why(t), before, pages_sent=n > 0)
        sleep(WRITE_PAUSE_S)
    if not _send_data(t, c6, sleep):
        return WriteResult(False, "O teclado não aceitou a gravação da luz" + _why(t), before, pages_sent=True)
    after, err = _reread(t, new, sleep)
    if after is None:
        return WriteResult(True, f"Cores enviadas, mas não consegui reler o modo para conferir ({err})", before, pages_sent=True)
    if after != new:
        diff = [i for i, (a, b) in enumerate(zip(new, after)) if a != b]
        return WriteResult(False, f"O teclado devolveu bytes diferentes dos enviados (posições {diff[:8]})", before, after,
                           pages_sent=True)
    return WriteResult(True, "Cores enviadas e modo Personalizado conferido (as cores em si não podem ser relidas)",
                       before, after, True, pages_sent=True)


def _reread(t: Transport, expected: bytes, sleep: Callable[[float], None]) -> tuple[bytes | None, str]:
    """Relê o C6 até 3 vezes (a gravação pode levar um instante para aparecer) e devolve o último que leu."""
    last, err = None, ""
    for _ in range(VERIFY_TRIES):
        sleep(VERIFY_WAIT_S)
        try:
            last = read_c6(t, sleep)
        except (OSError, k619_proto.ProtocolError) as e:
            err = str(e)
            continue
        if last == expected:
            break
    return last, err


def restore_light(t: Transport, data: bytes, sleep: Callable[[float], None] = time.sleep) -> WriteResult:
    """Devolve ao teclado o C6 guardado antes (só o perfil de luz; a paleta C8 não tem como ser lida de volta)."""
    handshake(t, sleep)
    try:
        k619_proto.validate(data)
        current = read_c6(t, sleep)
        k619_proto.validate(current)
        report = k619_proto.c6_report(data)
    except (OSError, k619_proto.ProtocolError) as e:
        return WriteResult(False, f"Nada foi gravado: {e}")
    if not _send_data(t, report, sleep):
        return WriteResult(False, "O teclado não aceitou a gravação" + _why(t), current)
    after, err = _reread(t, data, sleep)
    if after is None:
        return WriteResult(True, f"Enviado, mas não consegui reler para conferir ({err})", current)
    ok = after == data
    return WriteResult(ok, "Luz restaurada e conferida" if ok else "O teclado devolveu bytes diferentes dos enviados", current, after, ok)


def _open() -> tuple[Transport | None, str]:
    cmd, data = pick(list_collections())
    if not (cmd and data):
        return None, "Não achei o par de interfaces do K619 (conexão por cabo? software do fabricante aberto?)"
    try:
        return WinTransport(cmd, data), ""
    except OSError as e:
        return None, str(e)


def write_keyboard_light(mode: int, look, custom=None, backup=None,
                         open_transport: Callable[[], tuple[Transport | None, str]] = _open,
                         sleep: Callable[[float], None] = time.sleep) -> WriteResult:
    """Abre o teclado, grava a luz e fecha. Nunca levanta."""
    t, why = open_transport()
    if t is None:
        return WriteResult(False, why)
    try:
        return write_light(t, mode, look, custom, backup, sleep)
    except Exception as e:  # noqa: BLE001 - qualquer falha vira texto na tela
        log.exception("gravação da luz do K619")
        return WriteResult(False, f"Falhou: {e}")
    finally:
        t.close()


def write_keyboard_custom(colors, backup=None, open_transport: Callable[[], tuple[Transport | None, str]] = _open,
                          sleep: Callable[[float], None] = time.sleep) -> WriteResult:
    """Abre o teclado, grava a imagem por tecla e fecha. Nunca levanta."""
    t, why = open_transport()
    if t is None:
        return WriteResult(False, why)
    try:
        return write_custom(t, colors, backup, sleep)
    except Exception as e:  # noqa: BLE001 - qualquer falha vira texto na tela
        log.exception("gravação das cores por tecla do K619")
        return WriteResult(False, f"Falhou: {e}")
    finally:
        t.close()


def read_keyboard_light(open_transport: Callable[[], tuple[Transport | None, str]] = _open,
                        sleep: Callable[[float], None] = time.sleep) -> tuple[bytes | None, str]:
    """Lê só o C6 (para mostrar o que o teclado guarda). Devolve (dados, mensagem)."""
    t, why = open_transport()
    if t is None:
        return None, why
    try:
        handshake(t, sleep)
        data = read_c6(t, sleep)
        k619_proto.validate(data)
        return data, ""
    except (OSError, k619_proto.ProtocolError) as e:
        return None, str(e)
    except Exception as e:  # noqa: BLE001
        log.exception("leitura da luz do K619")
        return None, f"Falhou: {e}"
    finally:
        t.close()


def restore_keyboard_light(data: bytes, open_transport: Callable[[], tuple[Transport | None, str]] = _open,
                           sleep: Callable[[float], None] = time.sleep) -> WriteResult:
    t, why = open_transport()
    if t is None:
        return WriteResult(False, why)
    try:
        return restore_light(t, data, sleep)
    except Exception as e:  # noqa: BLE001
        log.exception("restauração da luz do K619")
        return WriteResult(False, f"Falhou: {e}")
    finally:
        t.close()
