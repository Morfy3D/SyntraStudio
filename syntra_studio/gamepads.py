"""Serviço dos controles: detecta, lê o estado ao vivo e aplica luz/gatilhos/LEDs/vibração.

- DualSense (PS5) e DualShock 4 pelo HID, USB e Bluetooth. No Bluetooth o DualSense só manda o relatório
  completo (e aceita luz/gatilhos) depois de ler o Feature Report 0x05 da calibração.
- Xbox e compatíveis (GameSir, 8BitDo... no modo Xbox) pelo XInput. O nome vem do VID/PID da coleção HID
  "&IG_" correspondente (o XInput não diz a marca).
- Outros controles (DirectInput/Switch) pelo descritor HID: botões numerados e eixos.

A detecção roda numa thread; cada controle HID tem a própria thread de leitura. A interface só lê
``pads()``/``version`` (sem sinais Qt aqui).
"""
from __future__ import annotations

import logging
import sys
import threading
import time
import zlib
from dataclasses import dataclass, field
from typing import Callable

from . import gamepad as gp

log = logging.getLogger(__name__)

SCAN_S = 2.0
XINPUT_HZ = 60


@dataclass
class Pad:
    id: str
    name: str
    family: str                # ps5 | ps4 | xbox | generic
    connection: str            # USB | Bluetooth | XInput
    state: gp.PadState = field(default_factory=gp.PadState)
    updated: float = 0.0
    vid: int = 0
    pid: int = 0
    edge: bool = False
    hide: list[str] = field(default_factory=list)  # instance paths que o HidHide esconde (controle virtual)

    @property
    def has_light(self) -> bool:
        return self.family == "ps5"

    @property
    def has_triggers(self) -> bool:
        return self.family == "ps5"

    @property
    def has_rumble(self) -> bool:
        return self.family in ("ps5", "xbox")


def _short(path: str) -> str:
    return f"{zlib.crc32(path.lower().encode()):08x}"


class _HidReader:
    """Uma thread por controle HID: lê, interpreta e (no DualSense) manda os comandos."""

    def __init__(self, service: "GamepadService", info, pad: Pad) -> None:
        self.service = service
        self.info = info
        self.pad = pad
        self.handle = None
        self.alive = True
        self.lock = threading.Lock()
        self.seq = 0
        self.released = False
        self.last_out: bytes | None = None
        self.thread = threading.Thread(target=self._run, name=f"pad-{pad.id}", daemon=True)

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.alive = False

    def _run(self) -> None:
        from .gamepad_win import HidHandle

        try:
            self.handle = HidHandle(self.info)
        except OSError as exc:
            log.info("controle %s: %s", self.pad.name, exc)
            self.service._lost(self.pad.id)
            return
        try:
            if self.pad.family == "ps5":
                if self.info.bluetooth:
                    self.handle.get_feature(0x05)  # liga o relatório completo no Bluetooth
                self.send(force=True)
            errors = 0
            while self.alive:
                try:
                    data = self.handle.read(100)
                except OSError as exc:
                    errors += 1
                    if errors > 3:
                        log.info("controle %s desconectado: %s", self.pad.name, exc)
                        break
                    continue
                errors = 0
                if not data:
                    continue
                st = self._parse(data)
                if st is not None:
                    self.pad.state = st
                    self.pad.updated = time.monotonic()
                    self.service._feed_virtual(self.pad)
                    if (self.pad.family == "ps5" and self.info.bluetooth and data[0] == 0x01
                            and time.monotonic() - getattr(self, "_kick", 0) > 1.0):
                        self._kick = time.monotonic()  # ainda no modo simples: pede o completo de novo
                        self.handle.get_feature(0x05)
                        self.send(force=True)
        finally:
            h, self.handle = self.handle, None
            with self.lock:
                if h is not None:
                    h.close()
            self.service._lost(self.pad.id)

    def _parse(self, data: bytes):
        fam = self.pad.family
        if fam == "ps5":
            return gp.parse_dualsense(data, self.pad.edge)
        if fam == "ps4":
            return gp.parse_ds4(data)
        pressed, axes = self.handle.generic_state(data)
        s = gp.PadState(raw_buttons=pressed, raw_axes=axes)
        s.lx, s.ly = axes.get("x", 0.0), axes.get("y", 0.0)
        s.rx, s.ry = axes.get("z", axes.get("rx", 0.0)), axes.get("rz", axes.get("ry", 0.0))
        hat = axes.get("hat", -1)
        if 0 <= hat <= 7:
            for part in gp.HAT[int(hat)].split():
                s.buttons.add(part)
        return s

    def send(self, out: gp.DualSenseOutput | None = None, force: bool = False) -> bool:
        if self.pad.family != "ps5":
            return False
        out = out or self.service.output_for(self.pad.id)
        if not self.released:
            out.release_lightbar = True
        with self.lock:
            if self.handle is None:
                return False
            self.seq = (self.seq + 1) & 0x0F
            report = gp.dualsense_report(out, self.info.bluetooth, self.seq)
            key = report[3:-4] if self.info.bluetooth else report
            if not force and key == self.last_out and out.rumble is None:
                return True
            ok = self.handle.write(report)
            if ok:
                self.last_out = key
                self.released = True
            else:
                log.info("controle %s: comando não aceito", self.pad.name)
            return ok


class GamepadService:
    def __init__(self, settings_for: Callable[[str], dict] | None = None) -> None:
        self.settings_for = settings_for or (lambda _id: {})
        self._pads: dict[str, Pad] = {}
        self._readers: dict[str, _HidReader] = {}
        self._xslots: dict[int, str] = {}
        self._sync: dict[str, tuple[int, int, int]] = {}
        self._lights: dict[str, object] = {}
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.version = 0
        self.xinput = None
        self._hid_pads = []
        self.vpads = None  # vpad.VirtualPads, criado na primeira correção de drift ligada

    # -- ciclo de vida -------------------------------------------------------------------
    def start(self) -> None:
        if self._thread is None:
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, name="gamepads", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        for r in list(self._readers.values()):
            r.stop()
        if self._thread is not None:
            self._thread.join(timeout=1.5)
            self._thread = None
        if self.vpads is not None:
            try:
                self.vpads.close()
            except Exception:  # noqa: BLE001
                log.exception("fechando controles virtuais")

    # -- correção de drift: controle virtual ---------------------------------------------------
    def drift_cfg(self, pad_id: str) -> dict:
        return (self.settings_for(pad_id) or {}).get("drift") or {}

    def virtual_status(self, pad_id: str) -> str:
        """Texto para a página: o que está acontecendo com o controle virtual deste controle."""
        pad = self._pads.get(pad_id)
        if pad is None or not self.drift_cfg(pad_id).get("on"):
            return "Desligado: os jogos leem o controle real."
        if pad.family == "generic":
            return "Este controle não está no modo Xbox: o controle virtual só funciona com PlayStation e Xbox."
        if self.vpads is not None and self.vpads.active(pad_id):
            from . import drivers

            hidden = drivers.hidhide_installed()
            return ("Controle virtual ativo: os jogos recebem o controle corrigido"
                    + (" e o real fica escondido pelo HidHide." if hidden else
                       ". Sem o HidHide, o jogo também vê o controle real (instale em Ajustes)."))
        err = self.vpads.error if self.vpads is not None else ""
        return f"Controle virtual indisponível: {err}" if err else "Ligando o controle virtual…"

    def _feed_virtual(self, pad: Pad) -> None:
        cfg = self.drift_cfg(pad.id)
        on = bool(cfg.get("on")) and pad.family in ("ps5", "ps4", "xbox")
        if not on:
            if self.vpads is not None and self.vpads.active(pad.id):
                self.vpads.remove(pad.id)
            return
        if sys.platform != "win32":
            return
        if self.vpads is None:
            from .vpad import VirtualPads

            self.vpads = VirtualPads(self._game_rumble)
        try:
            self.vpads.update(pad.id, gp.apply_drift(pad.state, cfg), pad.hide)
        except Exception:  # noqa: BLE001
            log.exception("controle virtual de %s", pad.id)

    def _game_rumble(self, pad_id: str, large: int, small: int) -> None:
        """Vibração que o jogo mandou para o controle virtual -> controle real."""
        pad = self._pads.get(pad_id)
        if pad is None:
            return
        if pad.family == "xbox" and self.xinput is not None:
            self.xinput.vibrate(int(pad_id.split(":")[1]), large / 255, small / 255)
        elif pad.family == "ps5":
            r = self._readers.get(pad_id)
            if r is not None:
                out = self.output_for(pad_id)
                out.rumble = (large, small)
                r.send(out, force=True)

    def pads(self) -> list[Pad]:
        with self._lock:
            return sorted(self._pads.values(), key=lambda p: (p.family != "ps5", p.family, p.name, p.id))

    def pad(self, pad_id: str) -> Pad | None:
        return self._pads.get(pad_id)

    # -- detecção ------------------------------------------------------------------------
    def _loop(self) -> None:
        from .gamepad_win import XInput

        if sys.platform == "win32":
            try:
                from .vpad import restore_hidden

                restore_hidden()  # o app pode ter caído com um controle escondido
            except Exception:  # noqa: BLE001
                log.exception("HidHide")

        try:
            self.xinput = XInput()
        except OSError as exc:
            log.info("XInput indisponível: %s", exc)
        next_scan = 0.0
        while not self._stop.is_set():
            now = time.monotonic()
            if now >= next_scan:
                next_scan = now + SCAN_S
                try:
                    self._scan_hid()
                    self._scan_xinput(full=True)
                except Exception:
                    log.exception("falha ao procurar controles")
            elif self._xslots:
                self._scan_xinput(full=False)
            self._stop.wait(1 / XINPUT_HZ if self._xslots else 0.25)

    def _scan_hid(self) -> None:
        from .gamepad_win import list_pads

        infos = list_pads()
        self._hid_pads = infos
        seen = set()
        for info in infos:
            if info.xinput:
                continue  # lido pelo XInput (só serve para dar nome)
            if info.vid == gp.SONY and info.pid in gp.DUALSENSE_PIDS:
                fam = "ps5"
            elif info.vid == gp.SONY and info.pid in gp.DS4_PIDS:
                fam = "ps4"
            else:
                fam = "generic"
            ident = (info.serial or "").replace(":", "").lower() or _short(info.path)
            pid = f"{fam}:{ident}"
            seen.add(pid)
            if pid in self._readers:
                continue
            pad = Pad(pid, gp.brand_name(info.vid, info.pid, info.product), fam,
                      "Bluetooth" if info.bluetooth else "USB", vid=info.vid, pid=info.pid,
                      edge=info.pid == 0x0DF2, hide=[gp.instance_id(info.path)])
            reader = _HidReader(self, info, pad)
            with self._lock:
                self._pads[pid] = pad
                self._readers[pid] = reader
                self.version += 1
            log.info("controle conectado: %s (%s, %04X:%04X)", pad.name, pad.connection, info.vid, info.pid)
            reader.start()

    def _xinput_names(self) -> list[tuple[str, int, int, str]]:
        named = [(gp.brand_name(i.vid, i.pid, i.product), i.vid, i.pid, i.path)
                 for i in sorted(self._hid_pads, key=lambda i: i.path) if i.xinput]
        virtual = self.vpads.count() if self.vpads is not None else 0
        if virtual:  # os Xbox 360 virtuais (045E:028E) não são controles reais
            keep, skip = [], virtual
            for n in reversed(named):
                if skip and n[1] == 0x045E and n[2] == 0x028E:
                    skip -= 1
                    continue
                keep.append(n)
            named = list(reversed(keep))
        return named

    def _scan_xinput(self, full: bool) -> None:
        x = self.xinput
        if x is None or not x.available:
            return
        slots = range(4) if full else list(self._xslots)
        names = self._xinput_names() if full else []
        virtual = self.vpads.slots() if self.vpads is not None else set()
        for slot in slots:
            if slot in virtual:
                if f"xbox:{slot}" in self._pads:
                    self._lost(f"xbox:{slot}")
                continue
            st = x.state(slot)
            pad_id = f"xbox:{slot}"
            if st is None:
                if slot in self._xslots:
                    self._lost(pad_id)
                continue
            s = gp.parse_xinput(st.wButtons, st.bLeftTrigger, st.bRightTrigger, st.sThumbLX, st.sThumbLY,
                                st.sThumbRX, st.sThumbRY)
            pad = self._pads.get(pad_id)
            if pad is None:
                pad = Pad(pad_id, "Controle Xbox", "xbox", "XInput")
                with self._lock:
                    self._pads[pad_id] = pad
                    self._xslots[slot] = pad_id
                    self.version += 1
                log.info("controle XInput no slot %d", slot)
            if full:
                connected = sorted(self._xslots)
                if names and len(names) >= len(connected):
                    name, vid, pid, path = names[connected.index(slot)] if slot in connected else names[0]
                    pad.hide = [gp.instance_id(path)]
                    if name != pad.name:
                        pad.name, pad.vid, pad.pid = name, vid, pid
                        self.version += 1
                bat = x.battery(slot)
                if bat is not None:
                    btype, level = bat
                    pad.connection = "USB" if btype == 1 else "Sem fio"
                    s.battery = None if btype == 1 else gp.XINPUT_BATTERY.get(level)
                    s.charging = btype == 1
            else:
                s.battery, s.charging = pad.state.battery, pad.state.charging
            pad.state = s
            pad.updated = time.monotonic()
            self._feed_virtual(pad)

    def _lost(self, pad_id: str) -> None:
        with self._lock:
            pad = self._pads.pop(pad_id, None)
            r = self._readers.pop(pad_id, None)
            for slot, pid in list(self._xslots.items()):
                if pid == pad_id:
                    del self._xslots[slot]
            if pad is not None:
                self.version += 1
                log.info("controle desconectado: %s", pad.name)
        if r is not None:
            r.stop()
        if self.vpads is not None and self.vpads.active(pad_id):
            self.vpads.remove(pad_id)

    # -- comandos --------------------------------------------------------------------------
    def output_for(self, pad_id: str) -> gp.DualSenseOutput:
        cfg = self.settings_for(pad_id) or {}
        out = gp.DualSenseOutput()
        light = cfg.get("light", "sync")
        if light == "color":
            out.lightbar = _rgb(cfg.get("color", "#5FE1FF"))
        elif light == "off":
            out.lightbar = (0, 0, 0)
        elif pad_id in self._sync:
            out.lightbar = self._sync[pad_id]
        if cfg.get("players") is not None:
            out.player_leds = int(cfg["players"])
        if cfg.get("mute") is not None:
            out.mute_led = int(cfg["mute"])
        for side in ("l", "r"):
            t = cfg.get(f"t{side}") or {}
            eff = gp.trigger_effect(t.get("preset", "game"), t.get("strength", 5), t.get("start", 3),
                                    t.get("freq", 30))
            if eff is not None:
                setattr(out, "left_trigger" if side == "l" else "right_trigger", eff)
        return out

    def apply(self, pad_id: str) -> bool:
        """Manda de novo as configurações (depois de mudar algo na página do controle)."""
        r = self._readers.get(pad_id)
        return bool(r and r.send(force=True))

    def set_sync_color(self, pad_id: str, rgb: tuple[int, int, int]) -> None:
        """Cor vinda dos efeitos do Syntra (motor de efeitos). Só vale com a luz em "seguir efeitos"."""
        rgb = tuple(int(v) for v in rgb)
        if self._sync.get(pad_id) == rgb:
            return
        self._sync[pad_id] = rgb
        if (self.settings_for(pad_id) or {}).get("light", "sync") == "sync":
            r = self._readers.get(pad_id)
            if r is not None:
                r.send()

    def rumble(self, pad_id: str, left: float = 0.8, right: float = 0.8, seconds: float = 0.6) -> bool:
        pad = self._pads.get(pad_id)
        if pad is None:
            return False
        if pad.family == "xbox":
            slot = int(pad_id.split(":")[1])
            self.xinput.vibrate(slot, left, right)
            threading.Timer(seconds, lambda: self.xinput.vibrate(slot, 0, 0)).start()
            return True
        r = self._readers.get(pad_id)
        if r is None or pad.family != "ps5":
            return False
        out = self.output_for(pad_id)
        out.rumble = (int(left * 255), int(right * 255))
        ok = r.send(out, force=True)

        def stop():
            o = self.output_for(pad_id)
            o.rumble = (0, 0)
            r.send(o, force=True)

        threading.Timer(seconds, stop).start()
        return ok

    # -- barra de luz como dispositivo do Syntra -----------------------------------------------
    def light_devices(self) -> list:
        """Um ``Device`` por DualSense conectado (a barra de luz entra em "Todos os dispositivos")."""
        from .devices.dualsense import DualSenseLight

        out = []
        for pad in self.pads():
            if pad.has_light:
                dev = self._lights.get(pad.id)
                if dev is None:
                    dev = self._lights[pad.id] = DualSenseLight(self, pad.id, pad.name)
                out.append(dev)
        return out

    def light_ids(self) -> frozenset[str]:
        return frozenset(p.id for p in self.pads() if p.has_light)


def _rgb(value: str) -> tuple[int, int, int]:
    v = str(value or "").lstrip("#")
    try:
        return int(v[0:2], 16), int(v[2:4], 16), int(v[4:6], 16)
    except (ValueError, IndexError):
        return 95, 225, 255
