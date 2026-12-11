"""Identifica, só por leitura, o que o Windows sabe do hardware do PC: SSD/HD, pentes de RAM um a um, mouse e fone.

Nada aqui escreve em aparelho nem abre o USB: é a lista do próprio Windows (``Get-PhysicalDisk``,
``Win32_PhysicalMemory`` e ``Get-PnpDevice``). A parte que interpreta os dados (``parse``) é pura e testada com
dados simulados; só ``query`` chama o PowerShell (no Windows).

Evidência dos IDs conhecidos (``KNOWN_USB``): o instalador do "Redragon K619-RGB" (v1.6.6, lido sem executar) traz um
``Cfg.ini`` com ``VID=0x258A`` e ``PID=0x0049``. O instalador do software oficial do M686 ("Redragon M686 RGB", v3.1) traz
um ``Cfg.ini`` com ``VID=0x25A7``, ``PID=0xFA35`` e ``PID2=0xFA34`` (lido sem executar nada). O ``25A7:FA34`` também está
na lista USB do usuário, e ele confirmou que ``3554:FA09`` é o mesmo mouse (outro modo de conexão). O ``04D9:FC5D`` é do
software "M720-RGB" (outro mouse) e não é o do M686. Qualquer outro mouse vem na lista com o VID:PID dele.

O Rapoo VT9 PRO vem do instalador "Rapoo Game Dev Driver" 1.6.29 (lido sem executar): ``rapoo_model.PIDS`` guarda o PID de cada
variante (VID ``24AE``). Um receptor 2.4G desses expõe interface de teclado além da de mouse; como ``KNOWN_USB`` é conferido antes
da classe do Windows, ele vira o mouse (e não o card "Teclado Genérico").
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import unicodedata
from dataclasses import dataclass, field

from . import rapoo_model

# (VID, PID) -> (tipo, nome, de onde vem a informação)
KNOWN_USB: dict[tuple[str, str], tuple[str, str, str]] = {
    ("04D9", "FC5D"): ("mouse", "Redragon Vampire M720 (software M720-RGB)", "ID usado pelo software M720-RGB; não é o do M686"),
    ("25A7", "FA35"): ("mouse", "Redragon Vampire Elite M686", "ID do Cfg.ini do software oficial do M686 (VID/PID)"),
    ("25A7", "FA34"): ("mouse", "Redragon Vampire Elite M686", "ID do Cfg.ini do software oficial do M686 (PID2) e da lista do usuário"),
    ("3554", "FA09"): ("mouse", "Redragon Vampire Elite M686", "ID confirmado pelo usuário (funciona no mouse dele)"),
    ("0ECB", "205C"): ("headset", "JBL Quantum 610", "ID da lista USB do usuário; o driver da JBL lista 0ECB:205C como Quantum 610"),
    ("258A", "0049"): ("keyboard", "Redragon Horus K619 RGB", "ID do Cfg.ini do software oficial K619-RGB v1.6.6 (VID=0x258A, PID=0x0049)"),
    ("046D", "C05A"): ("mouse", "Logitech M90", "ID 046D:C05A = M90/M100 na lista pública usb.ids; mouse sem software nem luz"),
    **rapoo_model.known_usb(),
}
# fabricantes de mesas digitalizadoras: aparecem como "mouse" no Windows (caneta), mas não são mouse nem teclado
TABLET_VENDORS = {"056A"}  # Wacom
# único mouse cujo protocolo o Syntra conhece (leitura/gravação, bateria): os outros só têm os ajustes do Windows
M686_NAME = "Redragon Vampire Elite M686"
GENERIC_KEYBOARD = "Teclado Genérico"
K619_NAME = "Redragon Horus K619 RGB"
RAPOO_NAME = rapoo_model.NAME
# trechos do nome que identificam o aparelho mesmo sem ID conhecido: (trecho, tipo, nome mostrado)
NAME_RULES: tuple[tuple[str, str, str], ...] = (
    ("m686", "mouse", "Redragon Vampire Elite M686"),
    ("quantum 610", "headset", "JBL Quantum 610"),
    ("k619", "keyboard", K619_NAME),
)
# fabricante da memória pelo código JEDEC, quando o Windows devolve só o código
JEDEC = {"029E": "Corsair", "04CD": "G.Skill", "859B": "Crucial", "802C": "Micron", "80AD": "SK hynix",
         "80CE": "Samsung", "0198": "Kingston", "9801": "Kingston"}
ID_RE = re.compile(r"VID_([0-9A-F]{4})&PID_([0-9A-F]{4})", re.I)

PS = r"""
$ErrorActionPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$disks = @(Get-PhysicalDisk | Select-Object FriendlyName, MediaType, BusType, Size, HealthStatus, SerialNumber)
$ram = @(Get-CimInstance Win32_PhysicalMemory | Select-Object Manufacturer, PartNumber, Capacity, Speed, ConfiguredClockSpeed, DeviceLocator, SerialNumber)
$all = @(Get-PnpDevice -PresentOnly | Where-Object {
    $_.InstanceId -match 'VID_[0-9A-F]{4}&PID_[0-9A-F]{4}' -or $_.FriendlyName -match 'M686|Quantum|K619'
})
# VID&PID que têm item de mouse ou teclado: só o nó USB deles precisa do nome que o aparelho informa
$mouseIds = @{}
foreach ($m in $all) {
    if (($m.Class -eq 'Mouse' -or $m.Class -eq 'Keyboard') -and $m.InstanceId -match 'VID_([0-9A-F]{4})&PID_([0-9A-F]{4})') { $mouseIds["$($Matches[1])&$($Matches[2])"] = $true }
}
$pnp = @($all | ForEach-Object {
    $d = $null
    # nome que o próprio aparelho informa pelo USB ("USB Optical Mouse"): é o que o Windows mostra em Configurações
    if ($_.InstanceId -match '^USB\\VID_([0-9A-F]{4})&PID_([0-9A-F]{4})\\' -and $mouseIds["$($Matches[1])&$($Matches[2])"]) {
        try { $d = (Get-PnpDeviceProperty -InstanceId $_.InstanceId -KeyName 'DEVPKEY_Device_BusReportedDeviceDesc').Data } catch { $d = $null }
    }
    [pscustomobject]@{ FriendlyName = $_.FriendlyName; InstanceId = $_.InstanceId; Class = $_.Class; Desc = $d }
})
# estado de cada entrada de áudio (1 ativa, 2 desativada, 4 ausente, 8 desconectada): fone sem fio desligado não fica ativo
$ep = @(Get-PnpDevice -Class AudioEndpoint | ForEach-Object {
    $g = ''
    if ($_.InstanceId -match '\}\.(\{[0-9a-fA-F-]+\})$') { $g = $Matches[1] }
    $st = $null
    foreach ($k in 'Render', 'Capture') {
        $v = (Get-ItemProperty -LiteralPath "HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\MMDevices\Audio\$k\$g").DeviceState
        if ($null -ne $v) { $st = [int]$v }
    }
    [pscustomobject]@{ FriendlyName = $_.FriendlyName; InstanceId = $_.InstanceId; Class = 'AudioEndpoint'; State = $st }
})
@{ disks = $disks; ram = $ram; pnp = @($pnp + $ep) } | ConvertTo-Json -Depth 4 -Compress
"""


@dataclass
class Disk:
    name: str
    kind: str  # "SSD", "HD", "SSD NVMe" ou ""
    bus: str
    size_gb: int
    health: str
    serial_tail: str  # só o fim do serial, para distinguir dois iguais


@dataclass
class Stick:
    slot: str
    maker: str
    part: str
    gb: int
    mhz: int
    serial_tail: str
    kit: str = ""  # "Kit A", "Kit B"…


@dataclass
class Peripheral:
    kind: str  # "mouse" | "headset" | "keyboard"
    name: str
    ids: str  # "04D9:FC5D" ou ""
    note: str = ""
    known: bool = False  # nome vindo da tabela (não do nome genérico do Windows): a chave não depende do ID

    @property
    def controllable(self) -> bool:
        """Só o M686 tem protocolo no Syntra (DPI, bateria, luz em estudo); mouse comum só tem os ajustes do Windows."""
        return self.kind == "mouse" and self.name == M686_NAME

    @property
    def rapoo(self) -> bool:
        """Rapoo VT9 PRO: só rascunho das funções do software oficial (``rapoo_model``); nada é enviado ao mouse."""
        return self.kind == "mouse" and self.name == RAPOO_NAME

    @property
    def key(self) -> str:
        """Identificador estável para a lateral/Início: o nome (aparelho conhecido) ou o ID USB."""
        plain = unicodedata.normalize("NFKD", self.name).encode("ascii", "ignore").decode()
        slug = re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")
        if self.known or not self.ids:
            return f"{self.kind}-{slug}"
        return f"{self.kind}-{self.ids.replace(':', '-')}"

    @property
    def location(self) -> str:
        """No formato que a biblioteca de fotos entende para os vínculos ``usb:VVVV:PPPP`` (todos os IDs do aparelho)."""
        return " ".join(f"vid_{i[:4].lower()}&pid_{i[5:].lower()}" for i in self.ids.split(", ") if i)


@dataclass
class Inventory:
    disks: list[Disk] = field(default_factory=list)
    sticks: list[Stick] = field(default_factory=list)
    peripherals: list[Peripheral] = field(default_factory=list)

    def kits(self) -> dict[str, list[Stick]]:
        out: dict[str, list[Stick]] = {}
        for s in self.sticks:
            out.setdefault(s.kit, []).append(s)
        return out


def _list(value) -> list[dict]:
    if value is None:
        return []
    return [x for x in (value if isinstance(value, list) else [value]) if isinstance(x, dict)]


def _text(value) -> str:
    return " ".join(("" if value is None else str(value)).split())


def _has(name: str, fragment: str) -> bool:
    """O trecho está no nome, ignorando maiúsculas e espaços ("Quantum610" também casa com "quantum 610")."""
    squash = lambda t: re.sub(r"[\s_-]", "", t.lower())  # noqa: E731
    return squash(fragment) in squash(name)


def _says_mouse(group: list[dict]) -> bool:
    """Grupo com interface de teclado e de mouse: é mouse só se o aparelho se diz mouse ("USB Optical Mouse")."""
    return any(_has(_text(e.get("Desc")), "mouse") for e in group)


_BRAND_WORDS = re.compile(r"\b(logitech|gaming|mouse|wireless|optical|usb)\b")


def same_device_key(p: "Peripheral") -> str:
    """Chave para juntar o mesmo mouse que o Windows lista com nomes diferentes ("Logitech G203 Lightsync" e
    "G203 LIGHTSYNC Gaming Mouse"): sem marca nem palavras genéricas, só letras e números. Outros tipos usam o nome inteiro."""
    name = _text(p.name).lower()
    if p.kind != "mouse":
        return name
    core = re.sub(r"[^a-z0-9]+", "", _BRAND_WORDS.sub(" ", name))
    return core or name


_GENERIC_MOUSE = re.compile(r"^(|24g|24ghz|hid|hidcompliant|receiver|dongle|pointer|input|device)$")


def is_generic_mouse(p: "Peripheral") -> bool:
    """Nome que não diz qual mouse é ("2.4G Mouse", "USB Optical Mouse", "Mouse"): costuma ser outra interface do mesmo aparelho."""
    core = re.sub(r"[^a-z0-9]+", "", _BRAND_WORDS.sub(" ", _text(p.name).lower()))
    return p.kind == "mouse" and not p.known and bool(_GENERIC_MOUSE.match(core))


def _vendors(p: "Peripheral") -> set[str]:
    return {i.split(":")[0] for i in p.ids.split(", ") if ":" in i}


def _tail(serial) -> str:
    s = re.sub(r"[\s_.-]", "", _text(serial))
    return s[-4:] if s else ""


def _maker(raw: str) -> str:
    raw = _text(raw)
    key = raw.upper().replace("0X", "")
    return JEDEC.get(key, raw if raw.lower() not in ("", "unknown", "undefined") else "")


# O PowerShell entrega estes campos do CIM como número ou como nome, conforme o caminho: aceita os dois
_MEDIA = {"3": "hdd", "4": "ssd", "5": "scm"}
_BUS = {"17": "nvme", "11": "sata", "7": "usb", "8": "raid", "3": "ata"}
_HEALTH = {"0": "Healthy", "1": "Warning", "2": "Unhealthy", "5": ""}


def _enum(value, table: dict[str, str]) -> str:
    text = _text(value)
    return table.get(text, text).lower() if table is not _HEALTH else table.get(text, text)


def _disk_kind(media, bus) -> str:
    bus = _enum(bus, _BUS)
    media = _enum(media, _MEDIA)
    if bus == "nvme":
        return "SSD NVMe"
    if media == "ssd":
        return "SSD"
    if media == "hdd":
        return "HD"
    return ""


def parse_disks(rows) -> list[Disk]:
    out = []
    for r in _list(rows):
        size = r.get("Size")
        gb = round(int(size) / 1e9) if isinstance(size, (int, float)) and size else 0
        out.append(Disk(_text(r.get("FriendlyName")) or "Disco", _disk_kind(r.get("MediaType"), r.get("BusType")),
                        _enum(r.get("BusType"), _BUS).upper(), gb, _enum(r.get("HealthStatus"), _HEALTH), _tail(r.get("SerialNumber"))))
    return out


def parse_ram(rows) -> list[Stick]:
    """Um item por pente. Pentes com o mesmo fabricante e código do produto formam um kit (A, B…)."""
    sticks = []
    for r in _list(rows):
        cap = r.get("Capacity")
        gb = round(int(cap) / 2**30) if isinstance(cap, (int, float)) and cap else 0
        mhz = int(r.get("ConfiguredClockSpeed") or r.get("Speed") or 0)
        sticks.append(Stick(_text(r.get("DeviceLocator")) or "?", _maker(r.get("Manufacturer")),
                            _text(r.get("PartNumber")), gb, mhz, _tail(r.get("SerialNumber"))))
    sticks.sort(key=lambda s: s.slot)
    names: dict[tuple[str, str], str] = {}
    for s in sticks:
        key = (s.maker.lower(), s.part.upper())
        if key not in names:
            names[key] = "Kit " + chr(ord("A") + len(names))
        s.kit = names[key]
    return sticks


def parse_peripherals(rows) -> list[Peripheral]:
    """Mouse (por classe ou ID conhecido) e fone (por nome). O que não é conhecido vem só com VID:PID.

    Vários IDs do mesmo aparelho viram um card só. Fone sem fio desligado some: o receptor USB continua plugado, mas as
    entradas de áudio dele deixam de estar ativas (``State`` != 1)."""
    entries = _list(rows)
    endpoints = [e for e in entries if _text(e.get("Class")).lower() == "audioendpoint"]
    others = [e for e in entries if e not in endpoints]
    found: list[Peripheral] = []

    by_id: dict[tuple[str, str], list[dict]] = {}
    for e in others:
        m = ID_RE.search(_text(e.get("InstanceId")))
        if m:
            by_id.setdefault((m.group(1).upper(), m.group(2).upper()), []).append(e)
    for key, group in by_id.items():
        if key[0] in TABLET_VENDORS and key not in KNOWN_USB:
            continue
        ids = f"{key[0]}:{key[1]}"
        names = [_text(e.get("FriendlyName")) for e in group if _text(e.get("FriendlyName"))]
        classes = {_text(e.get("Class")).lower() for e in group}
        is_mouse = "mouse" in classes
        if key in KNOWN_USB:
            kind, name, note = KNOWN_USB[key]
            found.append(Peripheral(kind, name, ids, note, known=True))
            continue
        rule = next(((k, shown, n) for n in names for frag, k, shown in NAME_RULES if _has(n, frag)), None)
        if rule:
            found.append(Peripheral(rule[0], rule[1], ids, f"pelo nome no Windows: {rule[2]}", known=True))
        elif is_mouse and ("keyboard" not in classes or _says_mouse(group)):
            descs = [_text(e.get("Desc")) for e in group if _text(e.get("Desc"))]
            mouse_names = [_text(e.get("FriendlyName")) for e in group
                           if _text(e.get("Class")).lower() == "mouse" and _text(e.get("FriendlyName"))]
            name = (descs or mouse_names or names or ["Mouse"])[0]
            found.append(Peripheral("mouse", name, ids, "ID ainda sem nome conhecido"))
        elif "keyboard" in classes:
            # teclado USB (até o que expõe uma interface de mouse para macros/mídia): todos viram o mesmo card
            found.append(Peripheral("keyboard", GENERIC_KEYBOARD, ids, "teclado USB sem controle de luz no Syntra", known=True))
    # entradas sem VID:PID (Bluetooth, áudio) reconhecidas só pelo nome; áudio só vale se ainda estiver ativo
    for e in others + [x for x in endpoints if x.get("State") in (None, 1)]:
        name = _text(e.get("FriendlyName"))
        if ID_RE.search(_text(e.get("InstanceId"))):
            continue  # os que têm VID:PID já foram tratados acima
        for frag, kind, shown in NAME_RULES:
            if _has(name, frag):
                found.append(Peripheral(kind, shown, "", f"pelo nome no Windows: {name}", known=True))

    # junta o que é o mesmo aparelho (mesmo tipo e nome): os IDs viram uma lista
    merged: dict[tuple[str, str], Peripheral] = {}
    for p in found:
        cur = merged.get((p.kind, same_device_key(p)))
        if cur is None:
            merged[(p.kind, same_device_key(p))] = Peripheral(p.kind, p.name, p.ids, p.note, p.known)
            continue
        ids = [i for i in (cur.ids.split(", ") + p.ids.split(", ")) if i]
        cur.ids = ", ".join(sorted(set(ids)))
        cur.known = cur.known or p.known
    out = list(merged.values())

    # mouse de nome genérico ("2.4G Mouse") do mesmo fabricante (VID) de outro mouse com nome próprio: é outra interface dele
    for g in [p for p in out if is_generic_mouse(p)]:
        owner = next((p for p in out if p is not g and p.kind == "mouse" and not is_generic_mouse(p) and _vendors(p) & _vendors(g)), None)
        if owner:
            owner.ids = ", ".join(sorted({i for i in (owner.ids.split(", ") + g.ids.split(", ")) if i}))
            out.remove(g)

    # fone desligado: o receptor USB segue plugado, mas as entradas de áudio dele não estão ativas
    def powered(p: Peripheral) -> bool:
        frags = [f for f, k, shown in NAME_RULES if k == p.kind and shown == p.name]
        states = [e.get("State") for e in endpoints if e.get("State") is not None
                  and any(_has(_text(e.get("FriendlyName")), f) for f in frags)]
        return not (p.kind == "headset" and states and 1 not in states)

    return [p for p in out if powered(p)]


def parse(raw: dict) -> Inventory:
    return Inventory(parse_disks(raw.get("disks")), parse_ram(raw.get("ram")), parse_peripherals(raw.get("pnp")))


def query() -> Inventory:
    """Lê o Windows (PowerShell, até uns segundos). Fora do Windows devolve vazio."""
    if sys.platform != "win32":
        return Inventory()
    out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", PS], capture_output=True,
                         text=True, encoding="utf-8", errors="ignore", timeout=60, creationflags=0x08000000).stdout.strip()
    return parse(json.loads(out)) if out else Inventory()


def as_text(inv: Inventory) -> str:
    lines = ["ARMAZENAMENTO"]
    lines += [f"  {d.name} — {d.kind or 'tipo desconhecido'}, {d.size_gb} GB"
              f"{', ' + d.health if d.health else ''}{' [..' + d.serial_tail + ']' if d.serial_tail else ''}"
              for d in inv.disks] or ["  nenhum encontrado"]
    lines.append("MEMÓRIA RAM")
    for kit, sticks in inv.kits().items():
        for s in sticks:
            lines.append(f"  {kit} · {s.slot}: {s.maker or 'fabricante ?'} {s.part or '?'} — {s.gb} GB"
                         f"{', ' + str(s.mhz) + ' MHz' if s.mhz else ''}{' [..' + s.serial_tail + ']' if s.serial_tail else ''}")
    if not inv.sticks:
        lines.append("  nenhum encontrado")
    lines.append("MOUSE E FONE")
    lines += [f"  {p.name}{' [' + p.ids + ']' if p.ids else ''} ({p.note})" if p.note else f"  {p.name}" for p in inv.peripherals]
    if not inv.peripherals:
        lines.append("  nenhum reconhecido")
    return "\n".join(lines)
