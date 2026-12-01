"""Programas de outros fabricantes que disputam o controle do RGB (iCUE, Synapse...) e como fechá-los."""

from __future__ import annotations

import subprocess
import sys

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


def close(exes: list[str]) -> tuple[bool, str]:
    """Encerra os processos. Serviços do fabricante podem exigir o Syntra aberto como administrador."""
    if sys.platform != "win32":
        return False, "só no Windows"
    failed = []
    for exe in exes:
        r = subprocess.run(["taskkill", "/F", "/IM", exe], capture_output=True, text=True, encoding="utf-8",
                           errors="ignore", creationflags=0x08000000)
        if r.returncode not in (0, 128):  # 128: já tinha fechado
            failed.append(exe)
    if failed:
        return False, ("Não foi possível fechar " + ", ".join(failed) +
                       ". Abra o Syntra como administrador e tente de novo.")
    return True, "Fechado."
