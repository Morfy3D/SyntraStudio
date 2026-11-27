"""Permissão de administrador no Windows (necessária para RAM/placa-mãe via PawnIO)."""

from __future__ import annotations

import subprocess
import sys


def supported() -> bool:
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def is_admin() -> bool:
    if sys.platform != "win32":
        return False
    import ctypes

    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except OSError:
        return False


def relaunch_as_admin(extra_args: list[str] | None = None) -> bool:
    """Abre o app de novo como administrador (o Windows pergunta). True se o pedido foi aceito."""
    import ctypes

    params = subprocess.list2cmdline(["--after-restart", *(extra_args or [])])
    rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1)
    return rc > 32
