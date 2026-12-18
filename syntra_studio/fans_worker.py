"""Processo à parte que fala com a LibreHardwareMonitorLib (sensores e controle das fans).

A leitura da CPU/placa-mãe pelo driver pode levar de 6 a 30 s neste tipo de PC. Dentro do processo do Syntra isso
congelava a interface (o .NET dividia o processo com o Python). Aqui o .NET vive sozinho: se travar, só este
processo espera, e o Syntra continua liso.

Protocolo: uma linha JSON por mensagem. O Syntra manda ``{"op": "read", "slow_gpu": false}``, ``{"op": "set",
"id": ..., "value": ...}``, ``{"op": "default", "id": ...}`` ou ``{"op": "close"}``; o processo responde uma linha
para cada. Ao ver a entrada fechada (o Syntra caiu ou saiu), devolve toda fan alterada para o automático.
"""
from __future__ import annotations

import dataclasses
import json
import os
import sys


def _encode(fans, temps, backend) -> dict:
    asdict = dataclasses.asdict
    return {
        "fans": [asdict(x) for x in fans],
        "temps": [asdict(x) for x in temps],
        "rpm": [asdict(x) for x in getattr(backend, "rpm_sensors", ()) or ()],
        "metrics": [asdict(x) for x in getattr(backend, "metrics", ()) or ()],
    }


def serve(backend, stdin, out) -> None:
    """Atende os comandos até a entrada fechar. ``backend`` tem a interface de ``fans.LhmBackend``."""
    touched: set[str] = set()

    def send(obj: dict) -> None:
        out.write(json.dumps(obj, separators=(",", ":")) + "\n")
        out.flush()

    try:
        for line in stdin:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
                op = msg.get("op")
                if op == "read":
                    backend.slow_gpu = bool(msg.get("slow_gpu"))
                    backend.gpu_every = int(msg.get("gpu_every", 1))
                    backend.other_every = int(msg.get("other_every", 1))
                    fans, temps = backend.read()
                    send(_encode(fans, temps, backend))
                elif op == "set":
                    backend.set_percent(msg["id"], float(msg["value"]))
                    touched.add(msg["id"])
                    send({"ok": True})
                elif op == "default":
                    backend.set_default(msg["id"])
                    touched.discard(msg["id"])
                    send({"ok": True})
                elif op == "close":
                    break
                else:
                    send({"error": f"comando desconhecido: {op}"})
            except Exception as exc:  # um erro de leitura não derruba o processo: o Syntra decide
                send({"error": f"{type(exc).__name__}: {exc}"})
    finally:
        for cid in list(touched):  # o Syntra saiu ou caiu: nunca deixa uma fan presa num valor
            try:
                backend.set_default(cid)
            except Exception:
                pass
        try:
            backend.close()
        except Exception:
            pass


def _std_streams():
    """Entrada e saída do protocolo. Pelos handles do Windows: no executável sem console o ``sys.stdin/stdout``
    pode ser ``None`` mesmo com os canos herdados do Syntra."""
    if sys.platform == "win32":
        try:
            import ctypes
            import msvcrt

            kernel = ctypes.windll.kernel32
            kernel.GetStdHandle.restype = ctypes.c_void_p
            fd_in = msvcrt.open_osfhandle(kernel.GetStdHandle(-10), os.O_RDONLY)
            fd_out = msvcrt.open_osfhandle(kernel.GetStdHandle(-11), 0)
            return (open(fd_in, "r", encoding="utf-8"), open(fd_out, "w", encoding="utf-8", newline=chr(10)))
        except (OSError, ValueError):
            pass
    return (open(sys.stdin.fileno(), "r", encoding="utf-8", closefd=False),
            os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8", newline=chr(10)))


def main() -> int:
    stdin, out = _std_streams()
    sys.stdout = sys.stderr = open(os.devnull, "w", encoding="utf-8")  # o que as bibliotecas imprimirem some
    from .fans import LhmBackend, find_library

    try:
        lib = find_library()
        if lib is None:
            raise RuntimeError("biblioteca de sensores não encontrada")
        backend = LhmBackend(lib)
    except Exception as exc:
        out.write(json.dumps({"error": str(exc)}) + "\n")
        out.flush()
        return 1
    out.write(json.dumps({"ready": True}) + "\n")
    out.flush()
    serve(backend, stdin, out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
