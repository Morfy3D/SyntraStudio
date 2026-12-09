"""Iniciar com o Windows.

Dois jeitos:
  * normal: chave Run do registro do usuário (sem administrador);
  * administrador: tarefa agendada "ao entrar no Windows" com privilégio
    elevado (necessário para as fans da placa-mãe). Criar ou remover a tarefa
    pede confirmação do Windows uma vez; depois ela abre sem perguntar.
"""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from xml.sax.saxutils import escape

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


def task_xml() -> str:
    """Definição da tarefa: abre sozinha ao entrar no Windows, como administrador, sem limite de tempo.

    O comando simples do schtasks deixava a tarefa com o padrão do Windows: parava o app depois de 72 h
    ligado e não abria com o notebook na bateria. Aqui entra com 10 s de espera, para o Windows terminar
    de carregar a bandeja e os drivers antes do app começar.
    """
    domain, name = os.environ.get("USERDOMAIN", ""), os.environ.get("USERNAME", "")
    user = escape(f"{domain}" + chr(92) + f"{name}" if domain else name)
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo><Description>Abre o Syntra Studio ao entrar no Windows (como administrador).</Description></RegistrationInfo>
  <Triggers>
    <LogonTrigger><Enabled>true</Enabled><UserId>{user}</UserId><Delay>PT10S</Delay></LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author"><UserId>{user}</UserId><LogonType>InteractiveToken</LogonType><RunLevel>HighestAvailable</RunLevel></Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <AllowHardTerminate>true</AllowHardTerminate>
    <StartWhenAvailable>true</StartWhenAvailable>
    <ExecutionTimeLimit>PT0S</ExecutionTimeLimit>
    <Enabled>true</Enabled>
  </Settings>
  <Actions Context="Author">
    <Exec><Command>{escape(sys.executable)}</Command><Arguments>--minimized</Arguments></Exec>
  </Actions>
</Task>
"""


def task_is_current() -> bool:
    """A tarefa existente já tem as configurações acima (sem limite de 72 h, com espera no logon)?"""
    r = subprocess.run(["schtasks.exe", "/Query", "/TN", TASK_NAME, "/XML"], capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode != 0:
        return False
    utf16 = r.stdout[:2] in (bytes([0xFF, 0xFE]), bytes([0xFE, 0xFF]))
    text = r.stdout.decode("utf-16" if utf16 else "utf-8", "ignore")
    return "PT0S" in text and "PT10S" in text and "HighestAvailable" in text


def set_admin_task(enabled: bool) -> None:
    from .elevation import is_admin

    elevated = not is_admin()
    if enabled:
        xml = Path(tempfile.gettempdir()) / "syntra-studio-task.xml"
        xml.write_text(task_xml(), encoding="utf-16")
        try:
            _schtasks(["/Create", "/F", "/TN", TASK_NAME, "/XML", str(xml)], elevated)
            if not _wait_task(True):
                raise OSError("o Windows não confirmou a tarefa de inicialização")
        finally:
            xml.unlink(missing_ok=True)
        return
    _schtasks(["/Delete", "/F", "/TN", TASK_NAME], elevated)
    if not _wait_task(False):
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
    """Troca a chave Run (instalador ou versões antigas) pela tarefa elevada e atualiza tarefa antiga.

    Sem pergunta: o app já é administrador.
    """
    from .elevation import is_admin

    if not (always_admin() and is_admin()):
        return
    if is_enabled():
        set_admin_task(True)
        set_enabled(False)
    elif admin_task_exists() and not task_is_current():
        set_admin_task(True)  # tarefa criada por versão antiga: sem limite de 72 h e com espera no logon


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
