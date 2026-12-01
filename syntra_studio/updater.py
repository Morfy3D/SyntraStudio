"""Atualização automática via GitHub Releases.

Fluxo: consulta a última release publicada, compara com a versão instalada,
baixa o instalador (SyntraStudio-Setup-x.y.z.exe) e o executa em modo silencioso.
O instalador fecha o app, substitui os arquivos e o abre de novo.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import __version__

REPO = "Morfy3D/syntra-studio"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{REPO}/releases/latest"
ASSET_PATTERN = re.compile(r"^SyntraStudio-Setup-.*\.exe$", re.IGNORECASE)
USER_AGENT = "syntra-studio-updater"


@dataclass(frozen=True)
class Release:
    version: str
    notes: str
    page_url: str
    asset_name: str | None
    asset_url: str | None
    asset_size: int = 0


def parse_version(value: str) -> tuple[int, ...]:
    """'v1.2.3' -> (1, 2, 3). Partes não numéricas (ex.: '-dev') são ignoradas."""
    m = re.match(r"^\s*v?(\d+(?:\.\d+)*)", value)
    if not m:
        return (0,)
    parts = tuple(int(x) for x in m.group(1).split("."))
    while len(parts) > 1 and parts[-1] == 0:
        parts = parts[:-1]
    return parts


def is_newer(remote: str, local: str = __version__) -> bool:
    return parse_version(remote) > parse_version(local)


def parse_release(data: dict) -> Release:
    asset = next((a for a in data.get("assets", []) if ASSET_PATTERN.match(a.get("name", ""))), None)
    return Release(
        version=str(data.get("tag_name", "")).lstrip("vV"),
        notes=data.get("body") or "",
        page_url=data.get("html_url") or RELEASES_PAGE,
        asset_name=asset["name"] if asset else None,
        asset_url=asset["browser_download_url"] if asset else None,
        asset_size=int(asset.get("size", 0)) if asset else 0,
    )


def fetch_latest(timeout: float = 10.0) -> Release | None:
    """Retorna a última release, ou None se não houver nenhuma publicada."""
    req = urllib.request.Request(API_LATEST, headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.load(resp)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise
    return parse_release(data)


def check_for_update(timeout: float = 10.0) -> Release | None:
    """Retorna a release se for mais nova que a versão instalada."""
    rel = fetch_latest(timeout)
    if rel and is_newer(rel.version):
        return rel
    return None


def download(release: Release, progress: Callable[[int, int], None] | None = None) -> Path:
    if not release.asset_url or not release.asset_name:
        raise RuntimeError("a release não tem instalador para Windows")
    dest = Path(tempfile.gettempdir()) / "syntra-studio-update" / release.asset_name
    dest.parent.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(release.asset_url, headers={"User-Agent": USER_AGENT})
    tmp = dest.with_suffix(".part")
    with urllib.request.urlopen(req, timeout=60) as resp, open(tmp, "wb") as fh:
        total = int(resp.headers.get("Content-Length") or release.asset_size or 0)
        done = 0
        while chunk := resp.read(256 * 1024):
            fh.write(chunk)
            done += len(chunk)
            if progress:
                progress(done, total)
    if release.asset_size and tmp.stat().st_size != release.asset_size:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("download incompleto, tente de novo")
    os.replace(tmp, dest)
    return dest


def can_self_update() -> bool:
    """Só a versão instalada pelo instalador (exe congelado no Windows) se atualiza sozinha."""
    return sys.platform == "win32" and bool(getattr(sys, "frozen", False))


def launch_installer(installer: Path) -> None:
    """Inicia o instalador em modo silencioso; quem chama deve encerrar o app logo depois."""
    flags = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(
        [str(installer), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"],
        creationflags=flags if sys.platform == "win32" else 0,
        close_fds=True,
    )
