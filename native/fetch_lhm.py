"""Baixa a LibreHardwareMonitorLib (leitura de RPM/temperaturas e controle de fans).

Versão travada e conferida por SHA-256. Resultado: native/third_party/lhm/*.dll
(MPL-2.0; vai junto no .exe, em _internal/lhm).

Uso: python native/fetch_lhm.py
"""

from __future__ import annotations

import hashlib
import io
import sys
import urllib.request
import zipfile
from pathlib import Path

VERSION = "v0.9.6"
URL = f"https://github.com/LibreHardwareMonitor/LibreHardwareMonitor/releases/download/{VERSION}/LibreHardwareMonitor.zip"
SHA256 = "086d9f1b5a99e643edc2cfaaac16051685b551e4c5ac0b32a57c58c0e529c001"
DEST = Path(__file__).resolve().parent / "third_party" / "lhm"
STAMP = DEST / ".version"
# só o necessário para a biblioteca (o resto do pacote é o app gráfico deles)
SKIP = ("Aga.Controls", "OxyPlot", "Microsoft.Win32.TaskScheduler", "LibreHardwareMonitor.exe")


def main() -> int:
    if STAMP.exists() and STAMP.read_text().strip() == SHA256:
        print(f"LibreHardwareMonitorLib {VERSION} já está em {DEST}")
        return 0
    print(f"Baixando LibreHardwareMonitorLib {VERSION}…")
    req = urllib.request.Request(URL, headers={"User-Agent": "syntra-studio-build"})
    data = urllib.request.urlopen(req, timeout=300).read()
    digest = hashlib.sha256(data).hexdigest()
    if digest != SHA256:
        print(f"SHA-256 inesperado: {digest}", file=sys.stderr)
        return 1
    DEST.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for name in z.namelist():
            base = Path(name).name
            if (base.endswith(".dll") or base == "LICENSE") and not base.startswith(SKIP):
                (DEST / base).write_bytes(z.read(name))
    STAMP.write_text(SHA256)
    print(f"OK: {DEST}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
