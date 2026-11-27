"""Baixa o código do OpenRGB numa versão travada (verificada por SHA-256).

Uso: python native/fetch_openrgb.py
Resultado: native/third_party/OpenRGB/
"""

from __future__ import annotations

import hashlib
import io
import shutil
import sys
import tarfile
import urllib.request
from pathlib import Path

VERSION = "release_1.1"
URL = f"https://gitlab.com/CalcProgrammer1/OpenRGB/-/archive/{VERSION}/OpenRGB-{VERSION}.tar.gz"
SHA256 = "5983cd8daf5fd0d56c83e3d0699bdb7429a69702d7147f8883a27c252dcc367d"

DEST = Path(__file__).resolve().parent / "third_party" / "OpenRGB"
STAMP = DEST / ".prisma-version"


def main() -> int:
    if STAMP.exists() and STAMP.read_text().strip() == SHA256:
        print(f"OpenRGB {VERSION} já está em {DEST}")
        return 0
    print(f"Baixando OpenRGB {VERSION}…")
    req = urllib.request.Request(URL, headers={"User-Agent": "prisma-rgb-build"})
    data = urllib.request.urlopen(req, timeout=300).read()
    digest = hashlib.sha256(data).hexdigest()
    if digest != SHA256:
        print(f"SHA-256 inesperado: {digest}", file=sys.stderr)
        return 1
    if DEST.exists():
        shutil.rmtree(DEST)
    DEST.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        root = tar.getmembers()[0].name.split("/")[0]
        tmp = DEST.parent / root
        if hasattr(tarfile, "data_filter"):
            tar.extractall(DEST.parent, filter="data")
        else:  # Python < 3.12
            tar.extractall(DEST.parent)
    tmp.rename(DEST)
    STAMP.write_text(SHA256)
    print(f"OK: {DEST}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
