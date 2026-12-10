"""Safe local macro editor and codecs for the Redragon Ucal Pro / SH68F90A profile."""

from __future__ import annotations

import json
import shutil
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from .config import config_dir

MAX_MACROS = 16
PAGE_SIZE = 512
# OemDrv.exe (via OpenAula): o catálogo inteiro cabe em UMA página de 512 B. Páginas extras não foram provadas.
MAX_BLOB_BYTES = PAGE_SIZE
EVENT_SIZE = 4
DIRECTORY_ENTRY_SIZE = 4
MAX_NAME_CHARS = 30      # OpenAula/OemDrv: name[:30] em UTF-16LE
MAX_DELAY_MS = 0xFFFFF   # atraso de 20 bits no evento
KEYMAP_LAYERS = 3
KEYMAP_SLOTS = 126
KEYCODE_SIZE = 4
REPEAT_VALUES = {"once": 1, "while_held": 4, "until_other_key": 2}
# O software do fabricante oferece "N vezes", "até soltar a tecla" e "até pressionar qualquer tecla"
# (Text/*/text.xml, tc_macro_msg17-19), mas os códigos desses modos no keymap NÃO foram provados
# (1 = uma vez vem do OpenAula/captura; 2 e 4 são palpites). Até haver captura, só "once" é gravado.
PROVEN_REPEATS = {"once"}


@dataclass
class MacroStep:
    kind: str = "key"
    code: int = 0
    release: bool = False
    delay_ms: int = 0
    label: str = ""

    def validate(self) -> None:
        if self.kind not in {"key", "mouse"}:
            raise ValueError("Tipo de evento de macro inválido.")
        if not 1 <= int(self.code) <= 255:
            raise ValueError("Código de tecla/botão fora do intervalo.")
        if not 0 <= int(self.delay_ms) <= MAX_DELAY_MS:
            raise ValueError(f"Atraso deve estar entre 0 e {MAX_DELAY_MS} ms.")


@dataclass
class MacroDefinition:
    name: str = "Macro"
    repeat: str = "once"
    steps: list[MacroStep] = field(default_factory=list)

    def validate(self) -> None:
        if self.repeat not in REPEAT_VALUES:
            raise ValueError("Modo de repetição inválido.")
        if not self.name.strip():
            raise ValueError("Dê um nome ao macro.")
        for step in self.steps:
            step.validate()


def _encode_name(name: str) -> bytes:
    """Nome em UTF-16LE com prefixo do tamanho em BYTES (formato do OemDrv.exe, via OpenAula)."""
    chars = name.strip()
    # Só caracteres do plano básico: um par substituto contaria dois "caracteres" no firmware.
    chars = "".join(c for c in chars if ord(c) <= 0xFFFF)[:MAX_NAME_CHARS]
    raw = chars.encode("utf-16-le")
    if not raw:
        raise ValueError("O nome do macro ficou vazio após limitar o tamanho.")
    return bytes([len(raw)]) + raw


def encode_step(step: MacroStep) -> bytes:
    """Evento de 4 bytes: [0x80 se PRESSIONAR | tipo<<4 | atraso[19:16]] [atraso>>8] [atraso] [código].

    Tipo 0 = tecla, 1 = modificador (E0-E7), 2 = botão do mouse. Em MacroStep, release=True significa SOLTAR.
    """
    step.validate()
    code = int(step.code)
    code_class = 2 if step.kind == "mouse" else (1 if 0xE0 <= code <= 0xE7 else 0)
    delay = int(step.delay_ms)
    flags = (0 if step.release else 0x80) | (code_class << 4) | ((delay >> 16) & 0x0F)
    return bytes([flags, (delay >> 8) & 0xFF, delay & 0xFF, code])


def encode_macro_body(macro: MacroDefinition) -> bytes:
    macro.validate()
    if not macro.steps:
        raise ValueError(f"O macro '{macro.name}' precisa ter ao menos um evento.")
    body = bytearray(_encode_name(macro.name))
    for step in macro.steps:
        body.extend(encode_step(step))
    return bytes(body)


def estimate_blob_size(macros: list[MacroDefinition]) -> int:
    """Bytes que o catálogo ocupa no teclado (diretório + nomes + eventos), sem validar o conteúdo."""
    total = DIRECTORY_ENTRY_SIZE * len(macros)
    for macro in macros:
        chars = "".join(c for c in macro.name.strip() if ord(c) <= 0xFFFF)[:MAX_NAME_CHARS]
        total += 1 + 2 * len(chars) + EVENT_SIZE * len(macro.steps)
    return total


def build_macro_blob(macros: list[MacroDefinition]) -> bytes:
    """Catalog (offset/length little endian) followed by each name and events."""
    if not macros:
        raise ValueError("Crie ao menos um macro antes de gravar no teclado.")
    if len(macros) > MAX_MACROS:
        raise ValueError(f"O Ucal Pro aceita no máximo {MAX_MACROS} macros.")
    bodies = [encode_macro_body(m) for m in macros]
    directory_size = len(macros) * DIRECTORY_ENTRY_SIZE
    total = directory_size + sum(len(body) for body in bodies)
    if total > MAX_BLOB_BYTES or total > 0xFFFF:
        raise ValueError(f"Os macros ocupam {total} bytes; o limite seguro é {MAX_BLOB_BYTES}.")
    blob = bytearray(total)
    offset = directory_size
    for index, body in enumerate(bodies):
        if offset > 0xFFFF or len(body) > 0xFFFF:
            raise ValueError("O catálogo ultrapassou o limite de offsets de 16 bits.")
        entry = index * DIRECTORY_ENTRY_SIZE
        blob[entry:entry + 2] = offset.to_bytes(2, "little")
        blob[entry + 2:entry + 4] = len(body).to_bytes(2, "little")
        blob[offset:offset + len(body)] = body
        offset += len(body)
    return bytes(blob)


def paged_macro_frames(blob: bytes) -> list[bytes]:
    """Create report-0x06 pages for opcode 0x05. The device object adds the header."""
    if not blob or len(blob) > MAX_BLOB_BYTES:
        raise ValueError("Bloco de macros vazio ou acima do limite.")
    return [blob[i:i + PAGE_SIZE] for i in range(0, len(blob), PAGE_SIZE)]


def macro_keycode(index: int, repeat: str) -> bytes:
    if not 0 <= int(index) < MAX_MACROS:
        raise ValueError("Índice de macro fora de 0–15.")
    try:
        repeat_code = REPEAT_VALUES[repeat]
    except KeyError as exc:
        raise ValueError("Modo de repetição inválido.") from exc
    if repeat not in PROVEN_REPEATS:
        raise ValueError("Este modo de repetição ainda não foi comprovado no K673; use \"Uma vez\".")
    # [type=3, repeat, usage2=1, index]. usage2=1 is required by firmware.
    return bytes([3, repeat_code, 1, int(index)])


def set_keymap_macro(keymap: bytes, slot: int, index: int, repeat: str) -> bytes:
    if len(keymap) != KEYMAP_SLOTS * KEYCODE_SIZE:
        raise ValueError(f"Keymap deve ter exatamente {KEYMAP_SLOTS * KEYCODE_SIZE} bytes.")
    if not 0 <= int(slot) < KEYMAP_SLOTS:
        raise ValueError("Slot físico de tecla fora do intervalo.")
    updated = bytearray(keymap)
    start = int(slot) * KEYCODE_SIZE
    updated[start:start + KEYCODE_SIZE] = macro_keycode(index, repeat)
    return bytes(updated)


def validate_ucal_keymap_layout(keymap: bytes, key_slots: dict[str, int]) -> None:
    """Confirma que slots físicos do LED correspondem aos slots do keymap antes de atribuir macros."""
    if len(keymap) != KEYMAP_SLOTS * KEYCODE_SIZE:
        raise ValueError("Keymap incompleto; não é seguro associar teclas.")
    anchors = {"Escape": 0x29, "A": 0x04, "W": 0x1A, "Enter": 0x28, "Space": 0x2C}
    checked = 0
    for name, expected_usage in anchors.items():
        slot = key_slots.get(name)
        if slot is None or not 0 <= int(slot) < KEYMAP_SLOTS:
            raise ValueError(f"Posição da tecla {name} não existe no mapa físico.")
        start = int(slot) * KEYCODE_SIZE
        kind, modifiers, usage2, usage1 = keymap[start:start + KEYCODE_SIZE]
        if kind != 0 or modifiers != 0 or expected_usage not in (usage1, usage2):
            raise ValueError(
                f"O firmware não confirmou a posição física de {name}. "
                "Associação de macros bloqueada para evitar gravar na tecla errada."
            )
        checked += 1
    if checked != len(anchors):
        raise ValueError("Não foi possível validar a geometria completa do keymap.")


def keymap_macro_bindings(keymap: bytes) -> dict[int, tuple[int, int]]:
    if len(keymap) != KEYMAP_SLOTS * KEYCODE_SIZE:
        raise ValueError("Keymap incompleto.")
    found = {}
    for slot in range(KEYMAP_SLOTS):
        start = slot * KEYCODE_SIZE
        kind, repeat, usage2, index = keymap[start:start + KEYCODE_SIZE]
        if kind == 3 and usage2 == 1 and index < MAX_MACROS and repeat in (1, 2, 4):
            found[slot] = (index, repeat)
    return found


class UcalMacroStore:
    """Macros são mantidos localmente, pois o firmware não os devolve em leituras."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (config_dir() / "macros.json")
        self.backup_path = self.path.with_suffix(self.path.suffix + ".bak")

    def load(self) -> list[MacroDefinition]:
        if not self.path.exists():
            return []
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or raw.get("format") != 1 or not isinstance(raw.get("macros"), list):
            raise ValueError("Arquivo de macros incompatível; nenhum dado foi sobrescrito.")
        result = []
        for item in raw["macros"]:
            if not isinstance(item, dict):
                raise ValueError("Arquivo de macros contém um registro inválido.")
            steps = [MacroStep(**step) for step in item.get("steps", [])]
            macro = MacroDefinition(str(item.get("name", "Macro")), str(item.get("repeat", "once")), steps)
            macro.validate()
            result.append(macro)
        if len(result) > MAX_MACROS:
            raise ValueError(f"Arquivo contém mais de {MAX_MACROS} macros.")
        return result

    def save(self, macros: list[MacroDefinition]) -> None:
        if len(macros) > MAX_MACROS:
            raise ValueError(f"O limite é {MAX_MACROS} macros.")
        for macro in macros:
            macro.validate()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        if self.path.exists() and not self.backup_path.exists():
            shutil.copy2(self.path, self.backup_path)
        data = {"format": 1, "macros": [asdict(m) for m in macros]}
        temp = self.path.with_suffix(self.path.suffix + ".tmp")
        temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(self.path)

    def backup_keymaps(self, signature: bytes, keymaps: list[bytes]) -> Path:
        if len(signature) != 6 or len(keymaps) != KEYMAP_LAYERS:
            raise ValueError("Snapshot de backup incompleto.")
        directory = self.path.parent / "macro-keymap-backups"
        directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        destination = directory / f"ucal-{stamp}.json"
        data = {
            "format": 1,
            "device_signature": signature.hex(),
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "keymaps": [item.hex() for item in keymaps],
        }
        destination.write_text(json.dumps(data, indent=2), encoding="utf-8")
        return destination
