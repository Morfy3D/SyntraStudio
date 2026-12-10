"""Sincronização do Redragon Ucal Pro com a memória do teclado.

A memória do teclado é a fonte da verdade do que está gravado; o que a pessoa edita na tela é rascunho.
Este módulo mora na janela (a página do aparelho é recriada a cada visita) e guarda, por teclado:

* o último estado lido de verdade (``UcalState``) e quando foi lido;
* os rascunhos por efeito e se a pessoa mexeu nesta sessão;
* a fase da operação (lendo, gravando, conferindo, falhas...), da qual sai o estado mostrado.

Regras (fluxos de sincronização do projeto):

* ler é sempre só leitura; nada é gravado sem ``save()`` (o botão explícito da página);
* na conexão o que o teclado tem vale mais que a configuração local antiga, mas nunca sobrescreve em silêncio
  um rascunho que a pessoa fez nesta sessão;
* "Sincronizado" só aparece quando o rascunho codifica exatamente o que a leitura devolveu (mesma codificação
  da gravação: ``ucal.draft_signature`` x ``UcalState.signature``);
* depois de gravar, o teclado é lido de volta e comparado antes de mostrar sucesso;
* o que não dá para representar (modo desconhecido, teclado não identificado) não vira valor inventado:
  o estado é "Recurso não suportado" e as configurações ficam como estavam.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Callable

from ..color import RGB
from ..devices import ucal
from ..effects import EffectState
from .editor import mode_info, preview_frame

log = logging.getLogger(__name__)

# Estados mostrados (os da especificação de sincronização)
DISCONNECTED = "disconnected"
CONNECTED = "connected"
READING = "reading"
SYNCED = "synced"
PENDING = "pending"
SAVING = "saving"
VERIFYING = "verifying"
READ_FAILED = "read_failed"
SAVE_FAILED = "save_failed"
UNSUPPORTED = "unsupported"
_READY = "ready"  # há um estado lido: aparece Sincronizado ou Alterações pendentes, conforme o rascunho

TITLES = {
    DISCONNECTED: "Desconectado",
    CONNECTED: "Conectado",
    READING: "Lendo memória",
    SYNCED: "Sincronizado",
    PENDING: "Alterações pendentes",
    SAVING: "Gravando",
    VERIFYING: "Verificando gravação",
    READ_FAILED: "Falha de leitura",
    SAVE_FAILED: "Falha de gravação",
    UNSUPPORTED: "Recurso não suportado",
}
TONES = {DISCONNECTED: "muted", CONNECTED: "info", READING: "info", SYNCED: "ok", PENDING: "warn", SAVING: "info",
         VERIFYING: "info", READ_FAILED: "error", SAVE_FAILED: "error", UNSUPPORTED: "muted"}


@dataclass(frozen=True)
class EffectDraft:
    """Valores de um efeito nativo que a pessoa editou e ainda não gravou."""

    brightness: float
    speed: float
    color_slot: int
    palette: tuple[str, ...]


@dataclass
class SyncRecord:
    phase: str = CONNECTED
    snapshot: ucal.UcalState | None = None
    error: str = ""
    read_at: float = 0.0
    drafts: dict[int, EffectDraft] = field(default_factory=dict)
    loaded_for: int | None = None   # efeito dono do brilho/velocidade/cor/paleta que estão nas configurações
    edited: bool = False            # a pessoa mexeu e não gravou: a leitura não sobrescreve
    fingerprint: str | None = None  # configurações como a última sincronização/edição deixou
    token: int = 0                  # respostas de rodadas antigas (ou de outro objeto de teclado) são descartadas
    busy_device: object | None = None


@dataclass(frozen=True)
class SyncInfo:
    state: str
    title: str
    detail: str
    tone: str
    can_save: bool
    can_read: bool
    busy: bool  # gravando ou conferindo: o editor não aceita edição


def selection(device, settings) -> tuple[str, int | None]:
    """O que as configurações pedem: efeito nativo, imagem por tecla, efeito do app (vira imagem) ou cor única."""
    info = mode_info(device, settings.mode)
    if info["hw"]:
        effect = str(info["effect"])
        if effect.startswith("native_"):
            return "native", int(effect.removeprefix("native_"))
        return "global", None
    if info["effect"] == "custom":
        return "custom", None
    return "image", None


def fingerprint(settings) -> str:
    return json.dumps(dataclasses.asdict(settings), sort_keys=True, default=str)


def _sentence(text: str) -> str:
    """Mensagem de erro como frase: maiúscula no começo e ponto no fim."""
    text = text.strip()
    if not text:
        return ""
    text = text[0].upper() + text[1:]
    return text if text.endswith((".", "!", "?")) else text + "."


def effect_name(state: ucal.UcalState) -> str:
    if state.is_custom:
        return "imagem por tecla"
    return ucal.NATIVE_EFFECTS[state.effect][0] if state.is_native else f"modo {state.effect}"


class UcalSync:
    """Estado de sincronização de cada Ucal, na janela. ``notify(id, values)`` avisa a página que está aberta."""

    def __init__(self, win, notify: Callable[[str, bool], None] | None = None) -> None:
        self.win = win
        self._notify = notify
        self._records: dict[str, SyncRecord] = {}

    # ------------------------------------------------------------------ consulta
    def record(self, device) -> SyncRecord:
        return self._records.setdefault(device.id, SyncRecord())

    def _settings(self, device):
        return self.win.manager.settings(device)

    def state(self, device) -> str:
        rec = self.record(device)
        if rec.phase == _READY:
            return PENDING if self.differs(device) else SYNCED
        return rec.phase

    def differs(self, device) -> bool:
        """O rascunho é diferente do que o teclado tem? Sem leitura não dá para dizer que está igual."""
        rec = self.record(device)
        snap = rec.snapshot
        if snap is None:
            return True
        settings = self._settings(device)
        kind, effect = selection(device, settings)
        if kind == "native":
            if snap.effect != effect or effect not in ucal.NATIVE_EFFECTS:
                return True
            return self._draft_signature(effect, settings, snap) != snap.signature(effect)
        if kind in ("custom", "image"):
            if not snap.is_custom:
                return True
            frame = preview_frame(settings, device, 0.0, EffectState(), self.win.manager.canvas)
            return not device.image_matches(frame.get(0) or [], snap.per_key)
        return True

    @staticmethod
    def _palette_of(effect: int, palette_hex, snap: ucal.UcalState | None) -> tuple[RGB, ...] | None:
        """Paleta do rascunho; sem as 7 cores, vale a que o teclado tem (a gravação também não a tocaria)."""
        if effect not in ucal.USER_COLOR_EFFECTS:
            return None
        if len(palette_hex) == ucal.PALETTE_SLOTS:
            return tuple(RGB.from_hex(c) for c in palette_hex)
        return snap.palettes.get(effect) if snap is not None else None

    def _draft_signature(self, effect: int, settings, snap: ucal.UcalState) -> tuple:
        return ucal.draft_signature(effect, settings.brightness, settings.speed, settings.color_slot,
                                    self._palette_of(effect, settings.palette, snap))

    def info(self, device) -> SyncInfo:
        rec = self.record(device)
        state = self.state(device)
        busy = rec.phase in (SAVING, VERIFYING)
        when = time.strftime("%H:%M:%S", time.localtime(rec.read_at)) if rec.read_at else ""
        snap = rec.snapshot
        if state == SYNCED:
            kind, _ = selection(device, self._settings(device))
            what = ("A imagem por tecla que aparece é a que está gravada" if kind in ("custom", "image")
                    else "O que aparece aqui é o que está gravado no teclado")
            detail = f"{what} (lido às {when}). A prévia é aproximada: o efeito roda no firmware do teclado."
        elif state == PENDING:
            now = f" No teclado agora: {effect_name(snap)}." if snap is not None else ""
            detail = ("Nada foi enviado ao teclado ainda. Clique em Gravar na memória do teclado quando terminar; "
                      f"depois o Syntra lê de volta para conferir.{now}")
        elif state == READING:
            detail = "Só leitura: nada está sendo gravado no teclado."
        elif state == SAVING:
            detail = "Gravando na memória do controlador. Não desconecte o teclado."
        elif state == VERIFYING:
            detail = "Lendo de volta o que o teclado guardou para conferir."
        elif state == READ_FAILED:
            detail = (f"{_sentence(rec.error)} O que aparece é o rascunho local, não o que está no teclado. "
                      "Clique em Ler do teclado para tentar de novo.")
        elif state == SAVE_FAILED:
            detail = f"{_sentence(rec.error)} As alterações continuam em rascunho; nada foi dado como gravado."
        elif state == UNSUPPORTED:
            detail = rec.error or getattr(device, "macro_status", "")
        elif state == DISCONNECTED:
            detail = ("O teclado não responde. Reconecte o cabo USB e clique em Ler do teclado. "
                      "O que aparece é o rascunho local.")
        else:
            detail = "Teclado identificado; a memória ainda não foi lida."
        supported = bool(getattr(device, "macro_supported", False))
        can_read = supported and not busy and rec.phase != READING
        if not supported:  # teclado não identificado: só o modo legado de cor única, sem leitura nem conferência
            can_save = rec.edited and not busy
        elif state in (PENDING, SAVE_FAILED):
            can_save = not busy and snap is not None
        elif state == UNSUPPORTED:
            can_save = rec.edited and snap is not None and not busy
        else:
            can_save = False
        return SyncInfo(state, TITLES[state], detail, TONES[state], can_save, can_read, busy)

    def palette_note(self, device) -> str:
        """Aviso quando o teclado não tem cores gravadas para o efeito escolhido (não inventamos cores)."""
        settings = self._settings(device)
        kind, effect = selection(device, settings)
        if kind != "native" or effect not in ucal.USER_COLOR_EFFECTS or len(settings.palette) != ucal.PALETTE_SLOTS:
            return ""
        if any(RGB.from_hex(c) != RGB(0, 0, 0) for c in settings.palette):
            return ""
        return ("O teclado não tem cores gravadas para este efeito. Escolha as cores, ou use as cores padrão, "
                "e grave na memória.")

    # ------------------------------------------------------------------ ciclo de vida
    def on_scan(self, devices) -> None:
        """A busca de dispositivos terminou: cada Ucal achado é identificado e lido (só leitura)."""
        seen = set()
        for device in devices:
            if getattr(device, "kind", "") != "ucal":
                continue
            seen.add(device.id)
            rec = self.record(device)
            rec.busy_device = None
            rec.token += 1  # respostas pendentes do objeto antigo não valem mais
            if rec.phase in (SAVING, VERIFYING):
                rec.phase = CONNECTED
            if not getattr(device, "macro_supported", False):
                rec.phase, rec.error = UNSUPPORTED, getattr(device, "macro_status", "")
                self._changed(device)
            else:
                self.read(device, "busca de dispositivos")
        for dev_id, rec in self._records.items():
            if dev_id not in seen and rec.phase != DISCONNECTED:
                rec.phase, rec.token = DISCONNECTED, rec.token + 1
                rec.busy_device = None

    def attach(self, device) -> None:
        """A página do teclado abriu: confere se as configurações mudaram por fora (perfil, Todos...)."""
        rec = self.record(device)
        self._external_change(device, rec)

    def _external_change(self, device, rec: SyncRecord) -> None:
        """Perfil, "Todos" e afins mexem nas configurações sem passar pela página: isso também é rascunho."""
        settings = self._settings(device)
        fp = fingerprint(settings)
        if rec.fingerprint is not None and fp != rec.fingerprint:
            rec.edited = True
            kind, effect = selection(device, settings)
            rec.loaded_for = effect if kind == "native" else None
        rec.fingerprint = fp

    def read(self, device, reason: str = "", discard: bool = False) -> None:
        """Lê a memória do teclado (só leitura). ``discard`` abandona o rascunho e passa a valer o que o teclado tem."""
        rec = self.record(device)
        if rec.phase in (SAVING, VERIFYING):
            return
        if not getattr(device, "macro_supported", False):
            rec.phase, rec.error = UNSUPPORTED, getattr(device, "macro_status", "")
            self._changed(device)
            return
        if rec.phase == READING and rec.busy_device is device and not discard:
            return
        if discard:
            rec.edited = False
            rec.drafts.clear()
        else:
            self._external_change(device, rec)
        rec.token += 1
        token = rec.token
        rec.phase, rec.error, rec.busy_device = READING, "", device
        log.info("Ucal Pro: lendo a memória do teclado (%s)", reason or "pedido")
        self._changed(device)

        def done(state, exc) -> None:
            if not self._alive(device, rec, token):
                return
            rec.busy_device = None
            if exc is not None:
                rec.phase, rec.error = READ_FAILED, str(exc) or exc.__class__.__name__
                log.warning("Ucal Pro: falha ao ler a memória: %s", rec.error)
                self._changed(device)
                return
            rec.snapshot, rec.read_at = state, time.time()
            settings = self._settings(device)
            if rec.edited:  # rascunho desta sessão: o teclado não sobrescreve
                rec.phase, rec.error = _READY, ""
                self._changed(device)
            else:
                self._adopt(device, rec, settings, state)
                self._changed(device, values=True)

        self.win.worker.submit(device.read_state, done)

    def _alive(self, device, rec: SyncRecord, token: int) -> bool:
        return rec.token == token and any(d is device for d in self.win.devices)

    # ------------------------------------------------------------------ adoção do que o teclado tem
    def _adopt(self, device, rec: SyncRecord, settings, state: ucal.UcalState) -> None:
        """Passa o estado lido para as configurações; o que não dá para representar não é inventado."""
        offered = {e.id for e in device.hardware_effects()}
        before = fingerprint(settings)
        if state.is_native and f"native_{state.effect}" in offered:
            settings.mode = f"hw:native_{state.effect}"
            rec.drafts.clear()
            self._load_effect(rec, settings, state.effect, use_drafts=False)
            rec.loaded_for = state.effect
        elif state.is_custom:
            settings.mode = "sw:custom"
            settings.custom = [c.to_hex() for c in device.colors_from_slots(state.per_key)]
            settings.brightness = 1.0  # a imagem por tecla guarda as cores finais: não há brilho a aplicar por cima
            rec.drafts.clear()
            rec.loaded_for = None
        else:
            rec.phase = UNSUPPORTED
            rec.error = (f"O teclado está no modo {state.effect}, que o Syntra Studio ainda não reconhece. "
                         "As configurações da tela não foram alteradas.")
            rec.fingerprint = fingerprint(settings)
            return
        rec.phase, rec.error, rec.edited = _READY, "", False
        rec.fingerprint = fingerprint(settings)
        if rec.fingerprint != before:
            self.win.current_profile = None  # o perfil escolhido não descreve mais este teclado
            self.win._save_timer.start()

    def _load_effect(self, rec: SyncRecord, settings, effect: int, use_drafts: bool) -> None:
        """Traz para as configurações os valores de um efeito: o rascunho dele ou, sem rascunho, os do teclado."""
        _name, offset, has_color = ucal.NATIVE_EFFECTS[effect]
        draft = rec.drafts.get(effect) if use_drafts else None
        snap = rec.snapshot
        if draft is not None:
            settings.brightness, settings.speed, settings.color_slot = draft.brightness, draft.speed, draft.color_slot
            settings.palette = list(draft.palette)
        elif snap is not None and effect in snap.effects:
            stored = snap.effects[effect]
            settings.brightness = stored.brightness / ucal.LEVEL_MAX
            if effect not in (0, 1):
                settings.speed = max(0.1, float(stored.speed))
            if has_color:
                settings.color_slot = min(stored.color, ucal.MULTICOLOR_SLOT)
            if effect in ucal.USER_COLOR_EFFECTS and effect in snap.palettes:
                settings.palette = [c.to_hex() for c in snap.palettes[effect]]
        if effect in ucal.USER_COLOR_EFFECTS and len(settings.palette) == ucal.PALETTE_SLOTS:
            slot = int(settings.color_slot)
            active = settings.palette[slot] if 0 <= slot < len(settings.palette) else settings.palette[0]
            settings.colors = [active, *settings.colors[1:2]]

    # ------------------------------------------------------------------ edição
    def edited(self, device) -> None:
        """A pessoa mexeu no rascunho. Trocar de efeito guarda o que estava editado e traz os valores do novo."""
        rec = self.record(device)
        if rec.phase in (SAVING, VERIFYING):
            return
        settings = self._settings(device)
        rec.edited = True
        values = self._follow_selection(device, rec, settings)
        if rec.phase in (SAVE_FAILED, UNSUPPORTED) and rec.snapshot is not None and getattr(
                device, "macro_supported", False):
            rec.phase, rec.error = _READY, ""
        rec.fingerprint = fingerprint(settings)
        self._changed(device, values=values)

    def _follow_selection(self, device, rec: SyncRecord, settings) -> bool:
        kind, effect = selection(device, settings)
        if kind == "native":
            if rec.loaded_for == effect:
                return False
            if rec.loaded_for is not None:
                self._stash(rec, settings, rec.loaded_for)
            self._load_effect(rec, settings, effect, use_drafts=True)
            rec.loaded_for = effect
            return True
        if rec.loaded_for is not None:
            self._stash(rec, settings, rec.loaded_for)
            rec.loaded_for = None
        return False

    def _stash(self, rec: SyncRecord, settings, effect: int) -> None:
        """Guarda os valores do efeito que está saindo, se forem diferentes dos que o teclado tem."""
        draft = EffectDraft(float(settings.brightness), float(settings.speed), int(settings.color_slot),
                            tuple(settings.palette))
        snap = rec.snapshot
        if snap is not None and effect in ucal.NATIVE_EFFECTS:
            mine = ucal.draft_signature(effect, draft.brightness, draft.speed, draft.color_slot,
                                        self._palette_of(effect, draft.palette, snap))
            if mine == snap.signature(effect):
                rec.drafts.pop(effect, None)
                return
        rec.drafts[effect] = draft

    # ------------------------------------------------------------------ gravação (só pelo botão)
    def save(self, device) -> None:
        """Grava o rascunho na memória do teclado, lê de volta e só então mostra sucesso."""
        rec = self.record(device)
        info = self.info(device)
        if not info.can_save or rec.phase in (SAVING, VERIFYING, READING):
            return
        settings = self._settings(device)
        job, success = self._job(device, settings)
        rec.token += 1
        token = rec.token
        rec.phase, rec.error, rec.busy_device = SAVING, "", device
        log.info("Ucal Pro: gravando na memória do teclado (%s)", settings.mode)
        self._changed(device)

        def done(_result, exc) -> None:
            if not self._alive(device, rec, token):
                return
            if exc is not None:
                rec.error = str(exc) or exc.__class__.__name__
                log.warning("Ucal Pro: falha ao gravar: %s", rec.error)
                self._failed(device, rec, token)
                return
            if not getattr(device, "macro_supported", False):  # modo legado: o teclado não deixa conferir
                rec.phase, rec.edited, rec.busy_device = UNSUPPORTED, False, None
                rec.error = getattr(device, "macro_status", "")
                self.win.toast(f"{success} A leitura não está disponível neste teclado, então não foi conferida.")
                self._changed(device)
                return
            self._verify(device, rec, token, success)

        self.win.worker.submit(job, done)

    def _failed(self, device, rec: SyncRecord, token: int) -> None:
        """A gravação falhou: avisa e relê o teclado (sem adotar) para o estado mostrado ser o verdadeiro."""
        rec.phase, rec.busy_device = SAVE_FAILED, None
        self.win.toast(f"Falha ao gravar no Ucal Pro: {rec.error}", "error")
        self._changed(device)

        def refreshed(state, exc) -> None:
            if exc is None and self._alive(device, rec, token):
                rec.snapshot, rec.read_at = state, time.time()
                self._changed(device)

        if getattr(device, "macro_supported", False):
            self.win.worker.submit(device.read_state, refreshed)

    def _verify(self, device, rec: SyncRecord, token: int, success: str) -> None:
        rec.phase = VERIFYING
        self._changed(device)

        def done(state, exc) -> None:
            if not self._alive(device, rec, token):
                return
            rec.busy_device = None
            if exc is not None:
                rec.phase = SAVE_FAILED
                rec.error = f"A gravação foi enviada, mas o teclado não pôde ser lido de volta ({exc})."
                self.win.toast("Gravado, mas não foi possível conferir a leitura do teclado.", "error")
                self._changed(device)
                return
            rec.snapshot, rec.read_at = state, time.time()
            rec.phase, rec.error = _READY, ""
            if self.differs(device):
                rec.phase = SAVE_FAILED
                rec.error = "O teclado devolveu valores diferentes dos gravados."
                self.win.toast("O teclado não confirmou a gravação.", "error")
            else:
                rec.edited = False
                rec.drafts.clear()
                self.win.toast(success)
            rec.fingerprint = fingerprint(self._settings(device))
            self._changed(device)

        self.win.worker.submit(device.read_state, done)

    def _job(self, device, settings) -> tuple[Callable[[], object], str]:
        info = mode_info(device, settings.mode)
        if info["hw"] and info["effect"] == "global":
            color = RGB.from_hex((list(settings.colors) or ["#ffffff"])[0])
            return (lambda: device.store_global(color)), "Cor única gravada na memória do Ucal Pro."
        if info["hw"]:
            effect_id = int(str(info["effect"]).removeprefix("native_"))
            color = RGB.from_hex((list(settings.colors) or ["#ffffff"])[0]) if info["colors"] else None
            palette = ([RGB.from_hex(c) for c in settings.palette]
                       if len(settings.palette) == getattr(device, "palette_slots", 0) and info["colors"] else None)
            slot = int(settings.color_slot) if palette is not None else None
            brightness, speed = float(settings.brightness), float(settings.speed)
            return ((lambda: device.store_native_effect(effect_id, color, brightness=brightness, speed=speed,
                                                        palette=palette, color_slot=slot)),
                    f"Modo RGB nativo {info['name']} gravado e conferido na memória do Ucal Pro.")
        frame = preview_frame(settings, device, 0.0, EffectState(), self.win.manager.canvas)
        if info["effect"] == "custom":
            return (lambda: device.store_custom_frame(frame)), "Personalização por tecla gravada e conferida."
        return (lambda: device.store_frame(frame)), "Imagem estática do efeito gravada e conferida."

    # ------------------------------------------------------------------ aviso à tela
    def _changed(self, device, values: bool = False) -> None:
        if self._notify is not None:
            try:
                self._notify(device.id, values)
            except Exception:  # a tela nunca derruba o fluxo de hardware
                log.exception("Ucal Pro: falha ao atualizar a tela de sincronização")
