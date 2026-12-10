"""Sincronização do Ucal Pro com a memória do teclado (teclado simulado, sem hardware).

Cobre os fluxos do projeto: ler ao conectar (o teclado vale mais que a configuração antiga), editar sem gravar,
gravar com conferência por leitura, falhas que nunca viram sucesso, mudança externa (Fn + teclas) e rascunho
protegido."""

import types

from syntra_studio.color import RGB
from syntra_studio.config import DeviceSettings
from syntra_studio.devices import ucal
from syntra_studio.gui import ucal_sync as sy
from syntra_studio.gui.ucal_sync import UcalSync
from tests.test_ucal import VENDOR_PALETTE, _native_io, _set_effect

VENDOR_HEX = [c.to_hex() for c in VENDOR_PALETTE]


class _Worker:
    """Como o worker real (uma fila), mas na hora: o resultado volta pela mesma chamada."""

    def submit(self, fn, done=None):
        try:
            result, exc = fn(), None
        except BaseException as e:  # noqa: BLE001 - o erro volta para quem pediu, como no worker real
            result, exc = None, e
        if done:
            done(result, exc)


class _Manager:
    canvas = None

    def __init__(self):
        self._settings = {}

    def settings(self, device):
        return self._settings.setdefault(device.id, DeviceSettings())


class _Win:
    def __init__(self, *devices):
        self.worker, self.manager = _Worker(), _Manager()
        self.devices = list(devices)
        self.toasts, self.saves, self.current_profile = [], 0, "perfil"
        self._save_timer = types.SimpleNamespace(start=self._saved)

    def _saved(self):
        self.saves += 1

    def toast(self, text, kind="info"):
        self.toasts.append((kind, text))


def _keyboard(tmp_path, monkeypatch, effect=6, level=3, speed=2, color=7, supported=True):
    """Teclado simulado com o efeito ativo escolhido; ``states`` anota cada estado mostrado, na ordem."""
    monkeypatch.setattr(ucal, "config_dir", lambda: tmp_path)  # backups das gravações
    io = _native_io(marker=False)
    _set_effect(io, effect, level, speed, color)
    device = ucal.UcalProDevice(io, {})
    device.signature, device.macro_supported = ucal.UCAL_PRO_SIGNATURE, supported
    win = _Win(device)
    states = []
    sync = UcalSync(win, notify=lambda dev_id, values: states.append(sync.state(device)))
    return io, device, win, sync, states, win.manager.settings(device)


def test_scan_reads_the_keyboard_and_hardware_wins_over_old_local_settings(tmp_path, monkeypatch):
    io, device, win, sync, states, s = _keyboard(tmp_path, monkeypatch)
    s.mode, s.brightness, s.speed, s.palette, s.color_slot = "hw:native_2", 0.1, 3.9, ["#000000"] * 7, 1
    sync.on_scan(win.devices)
    assert states[0] == sy.READING and states[-1] == sy.SYNCED
    assert (s.mode, s.brightness, s.speed, s.color_slot) == ("hw:native_6", 0.75, 2.0, 7)
    assert s.palette == VENDOR_HEX and s.colors[0] == VENDOR_HEX[0]
    assert io.sent == []                            # ler nunca grava
    assert win.saves >= 1 and win.current_profile is None
    info = sync.info(device)
    assert info.title == "Sincronizado" and info.tone == "ok" and not info.can_save and info.can_read


def test_unknown_keyboard_mode_is_unsupported_and_settings_stay_untouched(tmp_path, monkeypatch):
    io, device, win, sync, states, s = _keyboard(tmp_path, monkeypatch)
    io.config[0x0A] = 19
    s.mode, s.brightness = "hw:native_2", 0.4
    before = DeviceSettings(**vars(s))
    sync.on_scan(win.devices)
    info = sync.info(device)
    assert info.title == "Recurso não suportado" and "modo 19" in info.detail and not info.can_save
    assert vars(s) == vars(before)                  # nada foi inventado nem sobrescrito


def test_empty_color_block_is_not_replaced_by_invented_colors(tmp_path, monkeypatch):
    io, device, win, sync, states, s = _keyboard(tmp_path, monkeypatch, effect=14, level=2, speed=1, color=0)
    sync.on_scan(win.devices)
    assert sync.state(device) == sy.SYNCED
    assert s.palette == ["#000000"] * 7             # o teclado não tem cores gravadas: nada de cores de fábrica
    assert "não tem cores gravadas" in sync.palette_note(device)


def test_editing_never_writes_and_pending_follows_the_draft(tmp_path, monkeypatch):
    io, device, win, sync, states, s = _keyboard(tmp_path, monkeypatch)
    sync.on_scan(win.devices)
    s.brightness = 0.25
    sync.edited(device)
    info = sync.info(device)
    assert info.title == "Alterações pendentes" and info.can_save and "No teclado agora: Roda de arco-íris" in info.detail
    s.brightness = 0.75                              # voltou ao que o teclado tem: de novo sincronizado
    sync.edited(device)
    assert sync.state(device) == sy.SYNCED
    s.speed = 2.4                                    # a barra tem mais passos que o teclado (0-4): mesmo nível
    sync.edited(device)
    assert sync.state(device) == sy.SYNCED
    assert io.sent == []                             # nenhuma edição mandou nada ao USB


def test_save_writes_then_reads_back_before_showing_synchronized(tmp_path, monkeypatch):
    io, device, win, sync, states, s = _keyboard(tmp_path, monkeypatch)
    reads = []
    original = device.read_state
    device.read_state = lambda: (reads.append(1), original())[1]
    sync.on_scan(win.devices)
    s.brightness, s.speed = 0.25, 3.0
    s.palette = ["#112233"] + s.palette[1:]
    sync.edited(device)
    states.clear()
    sync.save(device)
    assert states == [sy.SAVING, sy.VERIFYING, sy.SYNCED]
    assert len(reads) == 2                           # a leitura do início e a de conferência depois de gravar
    assert io.sent == [0x0A, 0x04]                   # uma gravação: tabela de cores e configuração
    assert io.config[0x38 + 2 * 6] == 1 and io.config[0x38 + 2 * 6 + 1] >> 4 == 3
    assert win.toasts[-1][0] == "info" and "conferido" in win.toasts[-1][1]
    assert not sync.record(device).edited and sync.info(device).title == "Sincronizado"


def test_failed_write_is_never_shown_as_synchronized(tmp_path, monkeypatch):
    io, device, win, sync, states, s = _keyboard(tmp_path, monkeypatch)
    sync.on_scan(win.devices)

    def boom(reports):
        raise OSError("USB caiu")
    io.send = boom
    s.brightness = 0.25
    sync.edited(device)
    states.clear()
    sync.save(device)
    assert sy.SYNCED not in states and states[-1] == sy.SAVE_FAILED
    info = sync.info(device)
    assert info.title == "Falha de gravação" and "USB caiu" in info.detail and info.can_save  # dá para tentar de novo
    assert win.toasts[-1][0] == "error" and sync.record(device).edited and s.brightness == 0.25


def test_keyboard_that_answers_differently_after_the_write_is_flagged(tmp_path, monkeypatch):
    io, device, win, sync, states, s = _keyboard(tmp_path, monkeypatch)
    sync.on_scan(win.devices)
    stored = device.store_native_effect

    def store_then_firmware_changes(*args, **kwargs):
        result = stored(*args, **kwargs)
        io.config[0x38 + 2 * 6] = 4                  # o firmware mexeu no brilho depois da gravação
        return result
    device.store_native_effect = store_then_firmware_changes
    s.brightness = 0.25
    sync.edited(device)
    sync.save(device)
    info = sync.info(device)
    assert info.title == "Falha de gravação" and "diferentes" in info.detail
    assert win.toasts[-1][0] == "error" and sync.record(device).edited


def test_unreadable_keyboard_is_a_read_failure_not_a_default(tmp_path, monkeypatch):
    io, device, win, sync, states, s = _keyboard(tmp_path, monkeypatch)
    s.mode, s.brightness = "hw:native_2", 0.4

    def unreadable(request):
        raise OSError("sem resposta do teclado")
    io.read_feature = unreadable
    sync.on_scan(win.devices)
    info = sync.info(device)
    assert info.title == "Falha de leitura" and "Sem resposta do teclado." in info.detail and not info.can_save and info.can_read
    assert (s.mode, s.brightness) == ("hw:native_2", 0.4)   # o rascunho local fica como estava


def test_external_change_on_the_keyboard_is_picked_up_on_reread(tmp_path, monkeypatch):
    io, device, win, sync, states, s = _keyboard(tmp_path, monkeypatch)
    sync.on_scan(win.devices)
    _set_effect(io, 3, 2, 3, 7)                      # a pessoa apertou Fn + teclas: Arco-íris
    sync.read(device, "teste")
    assert s.mode == "hw:native_3" and s.brightness == 0.5 and s.speed == 3.0
    assert sync.state(device) == sy.SYNCED and io.sent == []


def test_unsaved_draft_is_not_overwritten_by_a_reread_unless_discarded(tmp_path, monkeypatch):
    io, device, win, sync, states, s = _keyboard(tmp_path, monkeypatch)
    sync.on_scan(win.devices)
    s.brightness = 0.25
    sync.edited(device)
    _set_effect(io, 3, 2, 3, 7)                      # o teclado mudou por fora
    sync.read(device, "teste")
    assert s.mode == "hw:native_6" and s.brightness == 0.25   # o rascunho desta sessão não some em silêncio
    info = sync.info(device)
    assert info.title == "Alterações pendentes" and "No teclado agora: Arco-íris" in info.detail
    sync.read(device, "teste", discard=True)         # a pessoa pediu para descartar
    assert s.mode == "hw:native_3" and sync.state(device) == sy.SYNCED and not sync.record(device).drafts


def test_changes_made_outside_the_page_count_as_a_draft(tmp_path, monkeypatch):
    """Perfil e "Todos" mexem nas configurações sem passar pela página: o teclado não sobrescreve isso."""
    io, device, win, sync, states, s = _keyboard(tmp_path, monkeypatch)
    sync.on_scan(win.devices)
    s.mode = "sw:rainbow"                            # aplicar "Todos"
    sync.attach(device)
    assert sync.record(device).edited and sync.state(device) == sy.PENDING
    sync.read(device, "teste")
    assert s.mode == "sw:rainbow"


def test_switching_effect_loads_that_effects_stored_values_and_keeps_the_draft(tmp_path, monkeypatch):
    io, device, win, sync, states, s = _keyboard(tmp_path, monkeypatch)
    io.config[0x38 + 2 * 2], io.config[0x38 + 2 * 2 + 1] = 1, (4 << 4) | 5   # Respiração: brilho 1, vel. 4, cor 6
    sync.on_scan(win.devices)
    s.mode = "hw:native_2"
    sync.edited(device)
    assert (s.brightness, s.speed, s.color_slot, s.palette) == (0.25, 4.0, 5, VENDOR_HEX)
    assert s.colors[0] == VENDOR_HEX[5]
    s.brightness = 0.5
    sync.edited(device)
    s.mode = "hw:native_6"
    sync.edited(device)
    assert (s.brightness, s.speed, s.color_slot) == (0.75, 2.0, 7)           # valores do outro efeito, do teclado
    s.mode = "hw:native_2"
    sync.edited(device)
    assert s.brightness == 0.5                                                # o rascunho dele voltou


def test_per_key_image_is_adopted_compared_and_saved(tmp_path, monkeypatch):
    io, device, win, sync, states, s = _keyboard(tmp_path, monkeypatch)
    io.config[0x0A], io.config[0x09] = 21, 1
    zone = device.zones[0]
    frame = [RGB((i * 8) % 256, (i * 16) % 256, 8 * (i % 30)) for i in range(zone.led_count)]
    io.per_key[:] = ucal.encode_per_key(device.slots_for(frame))
    s.brightness = 0.4
    sync.on_scan(win.devices)
    assert s.mode == "sw:custom" and s.brightness == 1.0 and len(s.custom) == zone.led_count
    assert sync.state(device) == sy.SYNCED
    cell = zone.keys.index("A")
    s.custom[cell] = "#123456"
    sync.edited(device)
    assert sync.state(device) == sy.PENDING
    sync.save(device)
    assert sync.state(device) == sy.SYNCED and 0x06 in io.sent
    slot = device.mapping.get("A", ucal.default_mapping()["A"])
    assert ucal.decode_per_key(bytes(io.per_key))[slot] == RGB(0x10, 0x38, 0x58)  # #123456 em degraus de 8


def test_unidentified_keyboard_has_no_read_and_stays_a_local_draft(tmp_path, monkeypatch):
    io, device, win, sync, states, s = _keyboard(tmp_path, monkeypatch, supported=False)
    sync.on_scan(win.devices)
    info = sync.info(device)
    assert info.title == "Recurso não suportado" and not info.can_read and not info.can_save
    assert io.sent == []


def test_answers_from_a_replaced_keyboard_object_are_dropped(tmp_path, monkeypatch):
    io, device, win, sync, states, s = _keyboard(tmp_path, monkeypatch)
    pending = []
    win.worker = types.SimpleNamespace(submit=lambda fn, done=None: pending.append((fn, done)))
    sync.read(device, "teste")
    win.devices = []                                 # uma nova busca trocou o objeto do teclado
    fn, done = pending.pop()
    done(fn(), None)
    assert sync.record(device).snapshot is None and s.mode != "hw:native_6"
