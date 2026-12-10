"""HID do Redragon Vampire Elite M686 no Windows: listar as interfaces e **ler** a memória do mouse.

Somente leitura: o único comando enviado é o de leitura (``mouse_proto.build_read``). Nada aqui grava no mouse nem é
chamado sozinho; a tela de diagnóstico só chama quando a pessoa aperta o botão e confirma. A lógica da leitura fica separada
do transporte (``Transport``) para ser testada com um mouse falso.
"""
from __future__ import annotations

import logging
import re
import sys
import time
from dataclasses import dataclass, field
from typing import Callable, Protocol

from . import mouse_proto as mp

log = logging.getLogger(__name__)

# VID:PID do mouse (Cfg.ini do software oficial + o 3554:FA09 que o usuário confirmou ser o mesmo mouse)
MOUSE_VIDS = (0x25A7, 0x3554)
_ID = re.compile(r"vid_([0-9a-f]{4})&pid_([0-9a-f]{4})", re.I)
# endereços que o software oficial lê ou grava (ver docs); a leitura varre de 0x00 a 0xAF em blocos de 10 bytes
DEFAULT_RANGES = tuple((a, min(mp.READ_CHUNK, 0xB0 - a)) for a in range(0x00, 0xB0, mp.READ_CHUNK))


@dataclass
class Collection:
    path: str
    vid: int
    pid: int
    usage_page: int
    usage: int
    in_len: int
    out_len: int
    feature_len: int

    def line(self) -> str:
        return (f"{self.vid:04X}:{self.pid:04X}  página 0x{self.usage_page:04X} uso 0x{self.usage:02X}  "
                f"entrada {self.in_len} / saída {self.out_len} / feature {self.feature_len} bytes")


def list_collections(vids: tuple[int, ...] = MOUSE_VIDS) -> list[Collection]:
    """Interfaces HID do mouse (só abre para ler as capacidades; não envia nada)."""
    if sys.platform != "win32":
        return []
    from .devices import hidwin
    out = []
    for path in hidwin._paths():
        m = _ID.search(path)
        if not m or int(m.group(1), 16) not in vids:
            continue
        h = hidwin.open_path(path)
        if h is None:
            out.append(Collection(path, int(m.group(1), 16), int(m.group(2), 16), 0, 0, 0, 0, 0))
            continue
        try:
            c = hidwin.caps(h)
        finally:
            hidwin.close(h)
        if c is not None:
            out.append(Collection(path, int(m.group(1), 16), int(m.group(2), 16), c.UsagePage, c.Usage,
                                  c.InputReportByteLength, c.OutputReportByteLength, c.FeatureReportByteLength))
    return out


def pick(cols: list[Collection]) -> tuple[Collection | None, Collection | None]:
    """(coleção de envio, coleção de resposta) pelo que o software oficial abre: páginas 0xFF02 e 0xFF01."""
    send = next((c for c in cols if c.usage_page == mp.USAGE_PAGE_FEATURE and c.usage == mp.USAGE_FEATURE
                 and c.feature_len >= mp.REPORT_LEN), None)
    if send is None:   # mesmo vid/pid da coleção de envio, com o Feature Report do tamanho certo
        send = next((c for c in cols if c.feature_len == mp.REPORT_LEN), None)
    recv = next((c for c in cols if c.usage_page == mp.USAGE_PAGE_INPUT and c.in_len >= mp.REPORT_LEN), None)
    return send, recv


class Transport(Protocol):
    def send(self, report: bytes) -> bool: ...
    def recv(self, timeout_ms: int) -> bytes | None: ...
    def close(self) -> None: ...


@dataclass
class Dump:
    blocks: dict[int, bytes | None] = field(default_factory=dict)   # endereço -> dados (None = sem resposta)
    events: list[bytes] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def text(self) -> str:
        rows = [f"{a:04x}: " + (" ".join(f"{b:02x}" for b in d) if d is not None else "sem resposta")
                for a, d in sorted(self.blocks.items())]
        if self.events:
            rows.append(f"{len(self.events)} evento(s) do mouse durante a leitura")
        return "\n".join(rows + self.errors)


def dump(t: Transport, ranges=DEFAULT_RANGES, timeout_ms: int = 300, progress: Callable[[str], None] | None = None) -> Dump:
    """Lê os blocos pedidos. Para na primeira falha de envio e depois de 3 blocos seguidos sem resposta."""
    out, silent = Dump(), 0
    for addr, length in ranges:
        while t.recv(1) is not None:   # esvazia respostas antigas
            pass
        if not t.send(mp.build_read(addr, length)):
            out.errors.append(f"o Windows recusou o envio em {addr:04x}; leitura interrompida")
            break
        data = None
        deadline = time.monotonic() + timeout_ms / 1000
        while data is None and time.monotonic() < deadline:
            raw = t.recv(max(1, int((deadline - time.monotonic()) * 1000)))
            if raw is None:
                continue
            rep = mp.parse_reply(raw)
            if rep is None:
                continue
            if rep.is_event:
                out.events.append(raw)
                continue
            data = mp.parse_read_reply(rep, addr, length)
        out.blocks[addr] = data
        silent = 0 if data is not None else silent + 1
        if progress:
            progress(f"{addr:04x}")
        if silent >= 3:
            out.errors.append("sem resposta em 3 blocos seguidos; leitura interrompida")
            break
    return out


class WinTransport:
    """Envia por Feature Report na coleção de envio e lê o Input Report na coleção de resposta (Windows)."""

    def __init__(self, send: Collection, recv: Collection) -> None:
        from .devices import hidwin
        from .gamepad_win import HidHandle, HidPad
        self._hidwin = hidwin
        self._fh = hidwin.open_path(send.path)
        if self._fh is None:
            raise OSError("não abriu a interface de envio do mouse (outro programa pode estar usando)")
        try:
            self._ih = HidHandle(HidPad(recv.path, recv.vid, recv.pid, "", "", recv.usage, recv.in_len, recv.out_len,
                                        recv.feature_len))
        except OSError:
            hidwin.close(self._fh)
            raise

    def send(self, report: bytes) -> bool:
        return self._hidwin.set_feature(self._fh, report)

    def recv(self, timeout_ms: int) -> bytes | None:
        try:
            return self._ih.read(timeout_ms)
        except OSError as e:
            log.info("leitura do mouse: %s", e)
            return None

    def close(self) -> None:
        self._ih.close()
        self._hidwin.close(self._fh)


def read_memory(open_transport: Callable[[Collection, Collection], Transport] = WinTransport,
                collections: Callable[[], list[Collection]] = list_collections, progress=None) -> tuple[Dump | None, str]:
    """Achou as interfaces, abriu, leu. Devolve (dump, mensagem); ``dump`` é ``None`` se nem abriu."""
    cols = collections()
    send, recv = pick(cols)
    if send is None or recv is None:
        faltam = []
        if send is None:
            faltam.append(f"envio (página 0x{mp.USAGE_PAGE_FEATURE:04X}, Feature de {mp.REPORT_LEN} bytes)")
        if recv is None:
            faltam.append(f"resposta (página 0x{mp.USAGE_PAGE_INPUT:04X}, Input de {mp.REPORT_LEN} bytes)")
        return None, "Não achei a interface de " + " e de ".join(faltam) + ". Confira a lista de interfaces."
    try:
        t = open_transport(send, recv)
    except OSError as e:
        return None, str(e)
    try:
        return dump(t, progress=progress), "ok"
    finally:
        t.close()
