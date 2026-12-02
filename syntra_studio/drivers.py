"""Driver PawnIO (RAM e partes da placa-mãe pelo OpenRGB e sensores): detectar e instalar pelo winget."""

from __future__ import annotations

import subprocess
import sys


def pawnio_installed() -> bool:
    if sys.platform != "win32":
        return True
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Services\PawnIO"):
            return True
    except OSError:
        return False


def install_pawnio() -> tuple[bool, str]:
    """Pacote oficial (namazso.PawnIO) pelo winget. Demora: rodar fora da thread da interface."""
    try:
        r = subprocess.run(["winget", "install", "-e", "--id", "namazso.PawnIO", "--silent",
                            "--accept-package-agreements", "--accept-source-agreements"],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           creationflags=0x08000000, timeout=600)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return False, f"não foi possível rodar o winget: {exc}"
    if pawnio_installed():
        return True, "PawnIO instalado. Reinicie o Syntra para a RAM e a placa-mãe aparecerem."
    lines = (r.stdout or r.stderr or "o winget não instalou").strip().splitlines()
    return False, (lines[-1] if lines else "o winget não instalou")[:200]
