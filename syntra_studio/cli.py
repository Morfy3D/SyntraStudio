"""Interface de linha de comando.

Exemplos:
    syntra-studio-cli list
    syntra-studio-cli set --mode sw:static --color "#ff0000"
    syntra-studio-cli set --device razer --mode sw:rainbow
    syntra-studio-cli zones --device nollie --leds 30,30,0,0,0,0,0,0
    syntra-studio-cli run            # mantém efeitos animados rodando
"""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import threading

from .manager import Manager, mode_options


def _select(manager: Manager, query: str | None):
    if not query:
        return manager.devices
    q = query.lower()
    return [d for d in manager.devices if q in d.id.lower() or q in d.name.lower()]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="syntra-studio-cli", description="Controle de RGB pelo núcleo do OpenRGB embutido")
    p.add_argument("-v", "--verbose", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="lista dispositivos detectados e modos")

    ps = sub.add_parser("set", help="altera o modo e salva na configuração")
    ps.add_argument("--device", help="filtro por nome/id (padrão: todos)")
    ps.add_argument("--mode", help="ex.: sw:static, sw:rainbow, hw:wave")
    ps.add_argument("--color", action="append", help="cor hex; repita para 2 cores")
    ps.add_argument("--speed", type=float)
    ps.add_argument("--brightness", type=float, help="0.0 a 1.0")
    ps.add_argument("--no-run", action="store_true", help="não fica rodando após aplicar")

    pn = sub.add_parser("zones", aliases=["nollie"], help="define LEDs por zona configurável (portas da Nollie, headers ARGB)")
    pn.add_argument("--device", help="filtro por nome/id")
    pn.add_argument("--leds", required=True, help="lista separada por vírgula, na ordem das zonas configuráveis")

    sub.add_parser("run", help="aplica a configuração salva e mantém os efeitos rodando")

    args = p.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.WARNING, format="%(levelname)s %(message)s")

    m = Manager()
    try:
        return _run(args, m)
    finally:
        m.shutdown()


def _run(args, m: Manager) -> int:
    m.scan()
    if m.openrgb is not None and m.openrgb.connected and m.openrgb.is_detecting():
        print("OpenRGB procurando dispositivos…", file=sys.stderr)
        m.openrgb.wait_detection()
        m.scan()

    if args.cmd == "list":
        print(f"OpenRGB: {m.openrgb_status}")
        if not m.devices:
            print("Nenhum dispositivo suportado encontrado.")
            return 1
        for d in m.devices:
            print(f"{d.id}  —  {d.name} [{d.type_name}]")
            for zi, z in enumerate(d.zones):
                if z.led_count:
                    print(f"    zona {zi}: {z.name} ({z.led_count} LEDs)")
            print("    modos: " + ", ".join(mid for mid, _ in mode_options(d)))
        return 0

    if args.cmd in ("zones", "nollie"):
        targets = [d for d in _select(m, args.device) if d.resizable_zones()]
        if not targets:
            print("Nenhum dispositivo com zonas configuráveis encontrado.", file=sys.stderr)
            return 1
        counts = [int(x) for x in args.leds.split(",") if x.strip()]
        for d in targets:
            zones = d.resizable_zones()
            m.resize_zones(d, {zi: n for (zi, _lo, _hi), n in zip(zones, counts)})
            print(f"{d.name}: " + ", ".join(f"{d.zones[zi].name}={d.zones[zi].led_count}" for zi, *_ in zones))
        m.save()
        m.engine.tick()
        return 0

    if args.cmd == "set":
        targets = _select(m, args.device)
        if not targets:
            print("Nenhum dispositivo corresponde ao filtro.", file=sys.stderr)
            return 1
        for d in targets:
            s = m.settings(d)
            if args.mode:
                s.mode = args.mode
            if args.color:
                s.colors = args.color
            if args.speed is not None:
                s.speed = args.speed
            if args.brightness is not None:
                s.brightness = args.brightness
            m.apply(d)
        m.save()
        m.engine.tick()
        from .effects import EFFECTS_BY_ID

        def animated(d) -> bool:
            kind, _, eff = m.settings(d).mode.partition(":")
            return kind == "sw" and EFFECTS_BY_ID.get(eff) is not None and EFFECTS_BY_ID[eff].animated

        if args.no_run or not any(animated(d) for d in targets):
            return 0

    if args.cmd == "run":
        m.apply_all()

    # mantém o loop de efeitos vivo até Ctrl+C
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    m.start()
    print("Rodando efeitos… Ctrl+C para sair.")
    stop.wait()
    return 0


if __name__ == "__main__":
    sys.exit(main())
