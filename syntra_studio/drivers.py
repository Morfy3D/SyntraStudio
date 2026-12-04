"""Drivers que o Syntra usa por fora: detectar e instalar pelo pacote oficial do winget.

- PawnIO: RAM e partes da placa-mãe (OpenRGB) e sensores.
- ViGEmBus + HidHide: controle virtual da correção de drift (só existe com a correção ligada).
"""

from __future__ import annotations

import subprocess
import sys


def _service(name: str) -> bool:
    if sys.platform != "win32":
        return True
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, rf"SYSTEM\CurrentControlSet\Services\{name}"):
            return True
    except OSError:
        return False


def pawnio_installed() -> bool:
    return _service("PawnIO")


def vigembus_installed() -> bool:
    return _service("ViGEmBus")


def hidhide_installed() -> bool:
    return _service("HidHide")


def _winget(package: str) -> tuple[bool, str]:
    try:
        r = subprocess.run(["winget", "install", "-e", "--id", package, "--silent",
                            "--accept-package-agreements", "--accept-source-agreements"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           creationflags=0x08000000, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"não foi possível rodar o winget: {exc}"
    lines = (r.stdout or r.stderr or "o winget não instalou").strip().splitlines()
    return r.returncode == 0, (lines[-1] if lines else "o winget não instalou")[:200]


def install_pawnio() -> tuple[bool, str]:
    """Pacote oficial (namazso.PawnIO) pelo winget. Demora: rodar fora da thread da interface."""
    ok, msg = _winget("namazso.PawnIO")
    if pawnio_installed():
        return True, "PawnIO instalado. Reinicie o Syntra para a RAM e a placa-mãe aparecerem."
    return False, msg


def install_vigembus() -> tuple[bool, str]:
    ok, msg = _winget("ViGEm.ViGEmBus")
    if vigembus_installed():
        return True, "ViGEmBus instalado: o controle virtual da correção de drift já pode ser usado."
    return False, msg


def install_hidhide() -> tuple[bool, str]:
    ok, msg = _winget("Nefarius.HidHide")
    if hidhide_installed():
        return True, ("HidHide instalado. Reinicie o Windows para ele começar a esconder o controle real "
                      "dos jogos.")
    return False, msg
