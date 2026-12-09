"""Desligar um controle Bluetooth LE (Xbox One/Series pelo Bluetooth do PC).

O Windows não tem chamada para cortar a conexão de um aparelho LE (``BluetoothFindFirstDevice`` só lista os
clássicos). O jeito é desativar o aparelho ``BTHLE DEV_…`` do controle por alguns segundos: a conexão cai, o
controle fica sem o PC e dorme; depois o aparelho é reativado e o controle volta com o botão Xbox. Precisa de
administrador (o Syntra sempre roda assim).

Um arquivo em ``ble-disabled.json`` guarda o que está desativado: se o PC desligar ou o Syntra fechar no meio, a
abertura seguinte reativa tudo (``restore``).
"""
from __future__ import annotations

import json
import logging
import re
import subprocess
import sys

log = logging.getLogger(__name__)

HOLD_SECONDS = 25
_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_DETACHED = _FLAGS | getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)


def _quote(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def name_regex(patterns: list[str]) -> str:
    """Expressão (.NET) que casa qualquer um dos nomes, sem diferenciar maiúsculas."""
    return "(?i)(" + "|".join(re.escape(p) for p in patterns if p.strip()) + ")"


def find_script(regex: str) -> str:
    return ("$ErrorActionPreference='Stop'; "
            "Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -like 'BTHLE\\DEV_*' -and "
            f"$_.FriendlyName -match {_quote(regex)} }} | ForEach-Object {{ $_.InstanceId }}")


def disable_script(ids: list[str]) -> str:
    return "$ErrorActionPreference='Stop'; " + "; ".join(
        f"Disable-PnpDevice -InstanceId {_quote(i)} -Confirm:$false" for i in ids)


def enable_script(ids: list[str], wait: float = 0, marker: str = "") -> str:
    parts = [f"Start-Sleep -Seconds {int(wait)}"] if wait else []
    parts += [f"Enable-PnpDevice -InstanceId {_quote(i)} -Confirm:$false -ErrorAction SilentlyContinue" for i in ids]
    if marker:
        parts.append(f"Remove-Item -LiteralPath {_quote(marker)} -ErrorAction SilentlyContinue")
    return "; ".join(parts)


def _run(script: str, timeout: float = 40) -> tuple[int, str]:
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True,
                       text=True, encoding="utf-8", errors="replace", timeout=timeout, creationflags=_FLAGS)
    return r.returncode, (r.stdout or r.stderr or "").strip()


def _marker():
    from .config import config_dir

    return config_dir() / "ble-disabled.json"


def power_cycle(patterns: list[str], hold: int = HOLD_SECONDS) -> tuple[bool, str]:
    """Desativa o(s) controle(s) LE que casam com ``patterns`` e os reativa depois de ``hold`` s."""
    if sys.platform != "win32":
        return False, "Só no Windows."
    try:
        rc, out = _run(find_script(name_regex(patterns)))
        ids = [x.strip() for x in out.splitlines() if x.strip().upper().startswith("BTHLE\\")] if rc == 0 else []
        if not ids:
            return False, ""
        marker = _marker()
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(json.dumps({"ids": ids}), encoding="utf-8")
        rc, out = _run(disable_script(ids))
        if rc != 0:
            _run(enable_script(ids, marker=str(marker)))
            log.warning("não foi possível desativar o controle LE: %s", out[:200])
            return False, "O Windows recusou desativar o controle (o Syntra precisa estar como administrador)."
        subprocess.Popen(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
                          enable_script(ids, hold, str(marker))], creationflags=_DETACHED,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log.info("controle LE desativado por %d s: %s", hold, ids)
        return True, ""
    except (OSError, subprocess.SubprocessError) as exc:
        log.warning("desligar controle LE falhou: %s", exc)
        return False, ""


def restore() -> None:
    """Na abertura: reativa o que ficou desativado se o Syntra ou o PC caíram no meio."""
    try:
        marker = _marker()
        ids = json.loads(marker.read_text(encoding="utf-8")).get("ids", [])
    except (OSError, ValueError):
        return
    if ids:
        _run(enable_script([str(i) for i in ids], marker=str(marker)))
        log.info("controle LE reativado depois de uma queda (%d)", len(ids))
