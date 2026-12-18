"""Programas de outros fabricantes que disputam o controle do RGB (iCUE, Synapse...) e como fechá-los."""

from __future__ import annotations

import subprocess
import sys
import time

APPS: list[tuple[str, tuple[str, ...]]] = [
    ("iCUE", ("icue.exe", "corsair.service.exe", "cuellaccessservice.exe", "corsair.service.cpuidremote64.exe")),
    ("Razer Synapse", ("razer synapse 3.exe", "razer synapse.exe", "razerappengine.exe", "razer central.exe")),
    ("Logitech G HUB", ("lghub.exe", "lghub_agent.exe", "lghub_system_tray.exe")),
    ("Armoury Crate", ("armourycrate.exe", "armourycrate.service.exe", "lightingservice.exe")),
    ("SignalRGB", ("signalrgb.exe",)),
    ("OpenRGB", ("openrgb.exe",)),
    ("NZXT CAM", ("nzxt cam.exe",)),
    ("MSI Center", ("msi.centralserver.exe", "mysticlight.exe")),
]


def running(procs: set[str]) -> list[tuple[str, list[str]]]:
    """(nome do programa, executáveis abertos) de cada programa em conflito que está rodando."""
    out = []
    for name, exes in APPS:
        found = [e for e in exes if e in procs]
        if found:
            out.append((name, found))
    return out


# Serviços que reabrem o programa quando só o processo é morto (o Windows os reinicia pela recuperação do
# serviço, e os apps têm vigias). Parar o serviço ANTES de matar o processo evita a reabertura.
SERVICES: dict[str, tuple[str, ...]] = {
    "iCUE": ("CorsairService", "Corsair LLAccess Service", "CorsairHID", "CorsairGamingAudioConfig"),
    "Razer Synapse": ("RzActionSvc", "Razer Synapse Service", "RazerCentralService", "Razer Chroma SDK Server",
                      "Razer Chroma SDK Service", "Razer Chroma Stream Server", "Razer Game Manager Service",
                      "RazerAppEngine"),
    "Logitech G HUB": ("LGHUBUpdaterService",),
    "Armoury Crate": ("ArmouryCrateService", "AsusAppService", "LightingService", "ArmouryCrate.Service"),
    "NZXT CAM": ("NZXT CAM Service",),
    "MSI Center": ("MSI_Central_Service", "MSI_Case_Service", "MSI_VoiceControl_Service"),
}


def _run(cmd: list[str], timeout: float = 20) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore",
                          creationflags=0x08000000, timeout=timeout)


def _alive(exes: list[str]) -> list[str]:
    try:
        out = _run(["tasklist", "/FO", "CSV", "/NH"]).stdout.lower()
    except Exception:  # noqa: BLE001
        return list(exes)
    return [e for e in exes if f'"{e}"' in out]


def stop_services(name: str) -> None:
    """Para os serviços do programa (sem erro se não existirem ou já estiverem parados)."""
    for svc in SERVICES.get(name, ()):
        try:
            _run(["sc", "stop", svc], 15)
        except Exception:  # noqa: BLE001
            pass


def close(exes: list[str], name: str = "") -> tuple[bool, str]:
    """Encerra o programa de vez: para os serviços, mata a árvore de processos e confere por alguns segundos
    se ele não voltou (repete até 5 vezes). Serviços do fabricante exigem o Syntra como administrador."""
    if sys.platform != "win32":
        return False, "só no Windows"
    if name:
        stop_services(name)
    left = list(exes)
    for attempt in range(5):
        for exe in left:
            try:
                _run(["taskkill", "/F", "/T", "/IM", exe], 15)
            except Exception:  # noqa: BLE001
                pass
        time.sleep(0.7)
        left = _alive(exes)
        if not left:
            # confere de novo: alguns apps reabrem 1-2 s depois (vigia ou tarefa agendada)
            time.sleep(1.5)
            left = _alive(exes)
            if not left:
                return True, "Fechado."
        if name and attempt == 1:
            stop_services(name)
    return False, ("Não foi possível manter " + ", ".join(left) + " fechado: ele volta a abrir sozinho ou precisa "
                   "de administrador. Abra o Syntra como administrador e tente de novo.")
