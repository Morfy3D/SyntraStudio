"""Diagnóstico guiado dos aparelhos Corsair pelo iCUE: acende de jeitos diferentes, pergunta à pessoa o que acendeu
e junta tudo (respostas, códigos do SDK, cores que o iCUE diz ter recebido, conflitos) num relatório para enviar."""

from __future__ import annotations

import ctypes
import json
import platform
import time
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__
from .color import RGB

RED, GREEN, BLUE, WHITE, OFF = RGB(255, 0, 0), RGB(0, 255, 0), RGB(0, 0, 255), RGB(255, 255, 255), RGB(0, 0, 0)
CONFLICTS = ("signalrgb.exe", "openrgb.exe", "lightingservice.exe", "armourycrate.service.exe",
             "msi center.exe", "rgbfusion.exe", "nzxt cam.exe", "synapse3.exe", "syntrastudio.exe")


@dataclass
class Step:
    title: str
    question: str
    colors: dict[int, RGB]          # LED -> cor (os outros LEDs do aparelho ficam apagados)
    exclusive: bool = False
    result: dict = field(default_factory=dict)
    answer: str = ""                # "sim" | "não" | "pulou"


def plan(device) -> list[Step]:
    """Passos do teste para um aparelho do iCUE."""
    all_ids = sorted({i for ids in device._base for i in ids} | {s[0] for s in device._spill})
    groups: dict[int, list[int]] = {}
    for i in all_ids:
        groups.setdefault(i >> 16, []).append(i)
    off = {i: OFF for i in all_ids}
    steps = [Step("Tudo em vermelho", "Todas as fans (e fitas) ficaram VERMELHAS?", {i: RED for i in all_ids})]
    for g, ids in sorted(groups.items()):
        steps.append(Step(f"Só o grupo {g} ({len(ids)} LEDs) em verde",
                          f"Quais acenderam em VERDE? (grupo {g}, {len(ids)} LEDs)",
                          {**off, **{i: GREEN for i in ids}}))
    if device._base and device._base[0]:
        first = device._base[0]
        steps.append(Step(f"Só a 1ª saída ({device._names[0]}, {len(first)} LEDs) em branco",
                          "Só UMA fan ficou BRANCA? Qual delas?", {**off, **{i: WHITE for i in first}}))
    half = all_ids[: len(all_ids) // 2]
    steps.append(Step("Primeira metade dos LEDs em azul", "Quais ficaram AZUIS?", {**off, **{i: BLUE for i in half}}))
    steps.append(Step("Tudo em vermelho com controle exclusivo", "E agora, todas ficaram VERMELHAS?",
                      {i: RED for i in all_ids}, exclusive=True))
    return steps


def run_step(device, step: Step) -> dict:
    """Manda as cores do passo e lê de volta o que o iCUE diz ter recebido."""
    s = device.session
    res: dict = {"conectado": s.connected, "estado": s.state}
    if step.exclusive:
        res["controle_exclusivo"] = s.request_control(device.device_id)
    ids = list(step.colors)
    res["leds_enviados"] = len(ids)
    res["SetLedColors"] = s.set_colors(device.device_id, ids, [step.colors[i] for i in ids])
    sample = ids[:: max(1, len(ids) // 6)][:6]
    err, back = s.read_colors(device.device_id, sample)
    res["GetLedColors"] = err
    res["cores_lidas"] = {f"{i >> 16}:{i & 0xFFFF}": f"#{c.r:02x}{c.g:02x}{c.b:02x}" for i, c in zip(sample, back)}
    step.result = res
    return res


def environment(device, manager) -> dict:
    from .games import running_processes

    procs = running_processes()
    env = {
        "syntra": __version__, "windows": platform.version(),
        "administrador": bool(ctypes.windll.shell32.IsUserAnAdmin()) if hasattr(ctypes, "windll") else None,
        "icue_aberto": "icue.exe" in procs,
        "programas_de_rgb_abertos": sorted(p for p in procs if p in CONFLICTS),
        "sdk": getattr(device.session, "details", {}),
        "aparelho": device.name, "id": device.device_id.decode("utf-8", "ignore"),
        "saidas": {n: len(ids) for n, ids in zip(device._names, device._base)},
        "leds_fora_das_saidas": len(device._spill),
        "leds_recusados": sorted(device._bad)[:20],
        "openrgb_com_corsair_aberto": bool(getattr(manager, "corsair_conflict", False)),
    }
    try:
        from .config import config_dir

        det = json.loads((config_dir() / "openrgb" / "OpenRGB.json").read_text(encoding="utf-8"))
        on = [k for k, v in det.get("Detectors", {}).get("detectors", {}).items() if "corsair" in k.lower() and v]
        env["detectores_corsair_ligados_no_openrgb"] = len(on)
    except (OSError, ValueError):
        env["detectores_corsair_ligados_no_openrgb"] = "?"
    return env


def report(device, manager, steps: list[Step]) -> str:
    lines = ["Diagnóstico Corsair do Syntra Studio", time.strftime("%d/%m/%Y %H:%M"), ""]
    for k, v in environment(device, manager).items():
        lines.append(f"{k}: {v}")
    lines.append("")
    for n, st in enumerate(steps, 1):
        lines.append(f"{n}. {st.title}: resposta = {st.answer or '-'}")
        for k, v in st.result.items():
            lines.append(f"     {k}: {v}")
    return "\n".join(lines)


def save(text: str) -> Path:
    for base in (Path.home() / "Desktop", Path.home() / "Área de Trabalho", Path.home()):
        if base.is_dir():
            path = base / "Syntra-diagnostico-Corsair.txt"
            path.write_text(text, encoding="utf-8")
            return path
    raise OSError("não achei uma pasta para salvar o relatório")
