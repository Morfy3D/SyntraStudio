"""Detecção e mapeamento de sensores para o display SuperFrame Isengard.

O display é tratado como um periférico de telemetria independente, não como
um dispositivo RGB do OpenRGB. A identificação USB usa o CH340 observado no
computador do usuário (QinHeng VID:PID 1A86:7523).

IMPORTANTE: o protocolo de escrita ainda não foi confirmado. Esta versão
detecta o adaptador e prepara as fontes de dados, mas nunca abre a COM nem
envia bytes ao equipamento.
"""
from __future__ import annotations

import logging
import math
import sys
import threading
import time
from dataclasses import dataclass

from .fans import (FanService, RpmSensor, Snapshot, component_display_name,
                   rpm_sensor_name)

log = logging.getLogger(__name__)

USB_VID = 0x1A86
USB_PID = 0x7523
DISPLAY_NAME = "SuperFrame Isengard"
PROTOCOL_VERIFIED = False
DEFAULT_DISPLAY_REFRESH_INTERVAL = 1.0
MIN_DISPLAY_REFRESH_INTERVAL = 0.5
MAX_DISPLAY_REFRESH_INTERVAL = 10.0


def normalize_display_refresh_interval(value) -> float:
    """Limita o intervalo configurável para evitar atualização excessiva ou lenta."""
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        seconds = DEFAULT_DISPLAY_REFRESH_INTERVAL
    if not math.isfinite(seconds):
        seconds = DEFAULT_DISPLAY_REFRESH_INTERVAL
    return round(min(MAX_DISPLAY_REFRESH_INTERVAL, max(MIN_DISPLAY_REFRESH_INTERVAL, seconds)), 1)


class ProtocolNotVerifiedError(RuntimeError):
    """A escrita no display está bloqueada enquanto o protocolo não for validado."""


@dataclass(frozen=True)
class PortCandidate:
    device: str
    name: str
    vid: int | None
    pid: int | None
    hwid: str = ""


@dataclass(frozen=True)
class IsengardStatus:
    detected: bool = False
    port: str = ""
    port_name: str = ""
    candidates: tuple[PortCandidate, ...] = ()
    error: str = ""
    protocol_ready: bool = PROTOCOL_VERIFIED


def enumerate_serial_ports() -> list[PortCandidate]:
    """Lista portas seriais USB no Windows sem abrir nenhuma delas."""
    if sys.platform != "win32":
        return []
    from serial.tools import list_ports

    return [
        PortCandidate(
            device=str(port.device),
            name=str(port.description or port.device),
            vid=port.vid,
            pid=port.pid,
            hwid=str(port.hwid or ""),
        )
        for port in list_ports.comports()
    ]


def temperature_options(snapshot: Snapshot, fan_config: dict | None = None) -> list[tuple[str, str]]:
    """Retorna exclusivamente temperaturas, aplicando apelidos globais de componentes."""
    cfg = fan_config or {}
    return [
        (sensor.id, f"{sensor.name} · {component_display_name(cfg, sensor.hardware)}")
        for sensor in snapshot.temps
    ]


def _all_rpm_options(snapshot: Snapshot, fan_config: dict | None = None) -> list[tuple[str, str]]:
    """Inventário completo de RPM. O usuário decide qual leitura é bomba ou fan."""
    cfg = fan_config or {}
    options = [
        (
            sensor.id,
            f"{rpm_sensor_name(cfg, sensor.id, sensor.name)} · "
            f"{component_display_name(cfg, sensor.hardware)}",
        )
        for sensor in snapshot.rpm_sensors
    ]
    return sorted(options, key=lambda item: item[1].casefold())


def pump_rpm_options(snapshot: Snapshot, fan_config: dict | None = None) -> list[tuple[str, str]]:
    """Todas as leituras RPM: algumas bombas são reportadas pelo LHM como SensorType.Fan."""
    return _all_rpm_options(snapshot, fan_config)


def fan_rpm_options(snapshot: Snapshot, fan_config: dict | None = None) -> list[tuple[str, str]]:
    """Todas as leituras RPM; a atribuição a fan é feita pelo usuário, não pelo nome do LHM."""
    return _all_rpm_options(snapshot, fan_config)


def selected_values(snapshot: Snapshot, settings: dict) -> dict[str, float | None]:
    """Resolve as três fontes salvas sem misturar unidades ou categorias."""
    temp_id = str(settings.get("temperature_sensor") or "")
    pump_id = str(settings.get("pump_rpm_sensor") or "")
    fan_id = str(settings.get("fan_rpm_sensor") or "")

    temps = {sensor.id: sensor.value for sensor in snapshot.temps}
    rpms = {sensor.id: sensor.rpm for sensor in snapshot.rpm_sensors}
    valid_rpm_ids = set(rpms)
    return {
        "temperature": temps.get(temp_id),
        "pump_rpm": rpms.get(pump_id) if pump_id in valid_rpm_ids else None,
        "fan_rpm": rpms.get(fan_id) if fan_id in valid_rpm_ids else None,
    }


class IsengardService:
    """Detecta o adaptador CH340 e fornece estado para a página individual.

    O serviço não toma posse da COM. Isso evita disputar a porta com o programa
    original e impede que um protocolo ainda não confirmado envie comandos.
    """

    def __init__(self, fan_service: FanService, config, port_provider=None, interval: float = 2.0) -> None:
        self.fan_service = fan_service
        self.config = config
        self._port_provider = port_provider or enumerate_serial_ports
        self.interval = max(0.5, float(interval))
        self._lock = threading.Lock()
        self._status = IsengardStatus()
        self._display_schedule_lock = threading.Lock()
        self._last_display_update: float | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @staticmethod
    def _normalize_port(port) -> PortCandidate:
        if isinstance(port, PortCandidate):
            return port
        return PortCandidate(
            device=str(getattr(port, "device", "")),
            name=str(getattr(port, "name", None) or getattr(port, "description", None) or
                     getattr(port, "device", "Porta serial")),
            vid=getattr(port, "vid", None),
            pid=getattr(port, "pid", None),
            hwid=str(getattr(port, "hwid", "") or ""),
        )

    def status(self) -> IsengardStatus:
        with self._lock:
            return self._status

    def display_refresh_interval(self) -> float:
        """Intervalo configurado entre atualizações do display, em segundos."""
        settings = getattr(self.config, "isengard", {}) or {}
        return normalize_display_refresh_interval(settings.get(
            "display_refresh_interval", DEFAULT_DISPLAY_REFRESH_INTERVAL
        ))

    def set_display_refresh_interval(self, seconds: float) -> float:
        """Persiste o intervalo e libera a próxima atualização para ocorrer imediatamente."""
        value = normalize_display_refresh_interval(seconds)
        settings = getattr(self.config, "isengard", None)
        if not isinstance(settings, dict):
            settings = {}
            setattr(self.config, "isengard", settings)
        settings["display_refresh_interval"] = value
        with self._display_schedule_lock:
            self._last_display_update = None
        return value

    def display_update_due(self, now: float | None = None) -> bool:
        """Rate-limit central para o loop de transmissão, sem depender do timer da interface."""
        current = time.monotonic() if now is None else float(now)
        if not math.isfinite(current):
            raise ValueError("o relógio da atualização precisa ser um número finito")
        interval = self.display_refresh_interval()
        with self._display_schedule_lock:
            if (self._last_display_update is None or current < self._last_display_update or
                    current - self._last_display_update >= interval):
                self._last_display_update = current
                return True
            return False

    def update_display_if_due(self, values: dict, now: float | None = None) -> bool:
        """Envia no máximo uma atualização por intervalo; o driver continua validando o protocolo."""
        if not self.display_update_due(now):
            return False
        self.write_display_update(values)
        return True

    def scan(self) -> IsengardStatus:
        """Atualiza a identificação por VID/PID; não abre a porta serial."""
        try:
            ports = [self._normalize_port(p) for p in self._port_provider()]
            candidates = tuple(sorted(
                (p for p in ports if p.vid == USB_VID and p.pid == USB_PID),
                key=lambda p: p.device.casefold(),
            ))
            saved_port = str((getattr(self.config, "isengard", {}) or {}).get("port") or "")
            chosen = next((p for p in candidates if p.device == saved_port), None)
            if chosen is None and candidates:
                chosen = candidates[0]
            status = IsengardStatus(
                detected=chosen is not None,
                port=chosen.device if chosen else "",
                port_name=chosen.name if chosen else "",
                candidates=candidates,
            )
        except Exception as exc:
            log.warning("Isengard: falha ao procurar CH340: %s", exc)
            status = IsengardStatus(error=str(exc))
        with self._lock:
            previous = self._status
            self._status = status
        if (previous.detected, previous.port) != (status.detected, status.port):
            if status.detected:
                log.info("Isengard: adaptador USB-serial compatível detectado em %s (%s)",
                         status.port, status.port_name)
            else:
                log.info("Isengard: adaptador USB-serial não encontrado")
        return status

    def select_port(self, device: str) -> None:
        """Persiste a porta escolhida quando houver mais de um CH340 conectado."""
        status = self.status()
        if device and device not in {p.device for p in status.candidates}:
            raise ValueError("a porta selecionada não corresponde a um CH340 detectado")
        self.config.isengard["port"] = device
        self.scan()

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self.scan()
        self._thread = threading.Thread(target=self._run, name="syntra-isengard-detect", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            self.scan()

    def snapshot(self) -> Snapshot:
        return self.fan_service.snapshot()

    def write_display_update(self, _values: dict) -> None:
        """Bloqueio explícito até a captura confirmar enquadramento, escala e checksum."""
        raise ProtocolNotVerifiedError(
            "A escrita no Isengard está bloqueada: o protocolo serial ainda não foi validado."
        )
