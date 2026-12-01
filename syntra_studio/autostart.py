"""Iniciar com o Windows.

Dois jeitos:
  * normal: chave Run do registro do usuário (sem administrador);
  * administrador: tarefa agendada "ao entrar no Windows" com privilégio
    elevado (necessário para as fans da placa-mãe). Criar ou remover a tarefa
    pede confirmação do Windows uma vez; depois ela abre sem perguntar.
"""

from __future__ import annotations

import ctypes
import subprocess
import sys
import time

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
VALUE_NAME = "SyntraStudio"
OLD_VALUE_NAME = "PrismaRGB"
TASK_NAME = "Syntra Studio"
MODES = ("off", "normal", "admin")


def supported() -> bool:
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def _command() -> str:
    return f'"{sys.executable}" --minimized'


# ------------------------------------------------------------- chave Run
def is_enabled() -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    try:  # versões antigas registravam como "PrismaRGB": troca pelo nome novo, apontando para o .exe atual
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as key:
            winreg.QueryValueEx(key, OLD_VALUE_NAME)
            winreg.DeleteValue(key, OLD_VALUE_NAME)
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, _command())
    except OSError:
        pass
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            winreg.QueryValueEx(key, VALUE_NAME)
            return True
    except OSError:
        return False


def set_enabled(enabled: bool) -> None:
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as key:
        if enabled:
            winreg.SetValueEx(key, VALUE_NAME, 0, winreg.REG_SZ, _command())
        else:
            try:
                winreg.DeleteValue(key, VALUE_NAME)
            except FileNotFoundError:
                pass


# ------------------------------------------------------- tarefa agendada
def _schtasks(args: list[str], elevated: bool) -> None:
    if elevated:  # o Windows pede confirmação (UAC)
        params = subprocess.list2cmdline(args)
        rc = ctypes.windll.shell32.ShellExecuteW(None, "runas", "schtasks.exe", params, None, 0)
        if rc <= 32:
            raise OSError("a permissão de administrador não foi concedida")
    else:
        subprocess.run(["schtasks.exe", *args], check=True, capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def admin_task_exists() -> bool:
    if sys.platform != "win32":
        return False
    r = subprocess.run(["schtasks.exe", "/Query", "/TN", TASK_NAME], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return r.returncode == 0


def _wait_task(present: bool, timeout: float = 20.0) -> bool:
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        if admin_task_exists() == present:
            return True
        time.sleep(0.5)
    return False


def set_admin_task(enabled: bool) -> None:
    from .elevation import is_admin

    elevated = not is_admin()
    if enabled:
        _schtasks(["/Create", "/F", "/TN", TASK_NAME, "/TR", _command(), "/SC", "ONLOGON", "/RL", "HIGHEST"], elevated)
    else:
        _schtasks(["/Delete", "/F", "/TN", TASK_NAME], elevated)
    if not _wait_task(enabled):
        raise OSError("o Windows não confirmou a tarefa de inicialização")


# ------------------------------------------------------------------ modo
def mode() -> str:
    if admin_task_exists():
        return "admin"
    if always_admin():
        return "admin" if is_enabled() else "off"  # pedido do instalador ainda não convertido
    return "normal" if is_enabled() else "off"


def always_admin() -> bool:
    """O .exe instalado pede administrador sempre: a chave Run não abre um app assim (o Windows pula)."""
    return supported()


def migrate() -> None:
    """Troca a chave Run (instalador ou versões antigas) pela tarefa elevada. Sem pergunta: o app já é admin."""
    from .elevation import is_admin

    if always_admin() and is_admin() and is_enabled():
        set_admin_task(True)
        set_enabled(False)


def set_mode(new: str) -> None:
    """Liga um jeito e desliga o outro (nunca os dois ao mesmo tempo)."""
    if new not in MODES:
        raise ValueError(new)
    if new == "normal" and always_admin():
        new = "admin"
    current = mode()
    if new == current:
        return
    if new == "admin":
        set_admin_task(True)
        set_enabled(False)
    else:
        if current == "admin":
            set_admin_task(False)
        set_enabled(new == "normal")
