"""Lista os aparelhos USB do PC e marca quais o OpenRGB embutido reconheceu.

Serve para achar o que não está sendo controlado e mandar os IDs (VID:PID) para estudar o suporte.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys

PS = ("[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
      "Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -match 'VID_[0-9A-F]{4}&PID_[0-9A-F]{4}' } | "
      "Select-Object FriendlyName, InstanceId, Class | ConvertTo-Json -Compress")
GENERIC = ("usb input device", "hid-compliant", "dispositivo de entrada usb", "compatível com hid", "compativel com hid",
           "usb composite device", "dispositivo composto usb", "hid keyboard device", "hid-compliant mouse",
           "teclado hid", "mouse compatível", "dispositivo de controle do consumidor", "consumer control",
           "vendor-defined", "definido pelo fornecedor", "system controller", "controlador do sistema")
SKIP = ("root hub", "hub usb", "usb hub", "hub raiz", "host controller", "controlador de host")
ID_RE = re.compile(r"VID_([0-9A-F]{4})&PID_([0-9A-F]{4})", re.I)


def _query() -> list[dict]:
    if sys.platform != "win32":
        return []
    out = subprocess.run(["powershell", "-NoProfile", "-Command", PS], capture_output=True, text=True,
                         encoding="utf-8", errors="ignore", timeout=40, creationflags=0x08000000).stdout.strip()
    if not out:
        return []
    data = json.loads(out)
    return data if isinstance(data, list) else [data]


def group(entries: list[dict], locations: list[str]) -> list[dict]:
    """Junta as entradas por VID:PID, escolhe o melhor nome e marca se o OpenRGB reconheceu."""
    groups: dict[tuple[str, str], list[str]] = {}
    for e in entries:
        m = ID_RE.search(str(e.get("InstanceId") or ""))
        if not m:
            continue
        groups.setdefault((m.group(1).upper(), m.group(2).upper()), []).append(str(e.get("FriendlyName") or "").strip())
    locs = " ".join(locations).lower()
    out = []
    for (vid, pid), names in groups.items():
        names = [n for n in names if n]
        if names and all(any(s in n.lower() for s in SKIP) for n in names):
            continue
        good = [n for n in names if not any(g in n.lower() for g in GENERIC)]
        name = (good or names or ["Dispositivo USB"])[0]
        supported = f"vid_{vid.lower()}&pid_{pid.lower()}" in locs
        out.append({"vid": vid, "pid": pid, "name": name, "supported": supported})
    out.sort(key=lambda d: (d["supported"], d["name"].lower()))
    return out


def scan(locations: list[str]) -> list[dict]:
    return group(_query(), locations)


def as_text(items: list[dict]) -> str:
    return "\n".join(f"{'OK ' if d['supported'] else '-- '} {d['name']}  [{d['vid']}:{d['pid']}]" for d in items)
