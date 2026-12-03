import json

import pytest

from syntra_studio.round5 import (
    CMD_GET_DEVICE_INFO,
    PACKET_MAGIC,
    Round5SerialTransport,
    SerialCandidate,
    SUPPORTED_MODEL,
    USB_PIDS,
    USB_VID,
    build_packet,
    candidate_matches,
    device_profile,
    encode_live_frame,
    is_supported_device,
    normalize_render_mode,
    parse_device_info_response,
    parse_packet,
    resolve_display_rotation,
    serial_frame_interval,
)


def response(command, payload):
    return build_packet(command, payload)


def test_command_frame_has_r5ync_header_length_and_checksum():
    frame = build_packet(0x03, bytes((100,)))
    assert frame[:5] == bytes((0x55, 0xAA, 8, 0, 0x03))
    assert int.from_bytes(frame[-2:], "little") == sum(frame[:-2]) & 0xFFFF
    assert parse_packet(frame) == (0x03, bytes((100,)))


def test_parse_packet_rejects_corrupted_checksum_and_length():
    frame = bytearray(build_packet(0x06))
    frame[-1] ^= 0x01
    with pytest.raises(ValueError, match="Checksum"):
        parse_packet(frame)
    with pytest.raises(ValueError, match="Tamanho"):
        parse_packet(build_packet(0x06) + b"\x00")


def test_identification_response_is_parsed_from_the_json_payload():
    info = {"data": {"model": SUPPORTED_MODEL, "width": 480, "height": 480, "version": "3.1"}}
    parsed = parse_device_info_response(response(CMD_GET_DEVICE_INFO, json.dumps(info).encode()))
    assert parsed["status"] == 200
    assert parsed["data"]["model"] == SUPPORTED_MODEL


def test_only_the_exact_round5_panel_model_is_accepted():
    assert is_supported_device({"model": SUPPORTED_MODEL})
    assert not is_supported_device({"model": "TXW818-ST7701S-5.0inch"})
    assert not is_supported_device({"model": "generic USB LCD"})


def test_detects_only_known_round5_serial_vid_pid_pairs():
    assert candidate_matches(SerialCandidate("COM4", "LCD", USB_VID, 0x7788))
    assert candidate_matches(SerialCandidate("COM5", "LCD", USB_VID, 0x7791))
    assert not candidate_matches(SerialCandidate("COM6", "other", 0x1234, 0x7788))
    assert not candidate_matches(SerialCandidate("COM7", "other", USB_VID, 0x9999))

@pytest.mark.parametrize("pid", [0x7791, 0x7792, 0x77A0, 0x7800, 0x7810])
def test_detects_all_documented_hongtai_oem_pid_range(pid):
    assert candidate_matches(SerialCandidate("COM10", "HONGTAI MONITOR", USB_VID, pid))


def test_detects_hongtai_when_windows_only_exposes_the_hwid_string():
    candidate = SerialCandidate("COM11", "HONGTAI MONITOR", None, None,
                                "USB VID:PID=33C3:7792 SER=ABCD")
    assert candidate_matches(candidate)

    candidate = SerialCandidate("COM12", "HONGTAI MONITOR", None, None,
                                "USB\\\\VID_33C3&PID_7810\\\\ABCD")
    assert candidate_matches(candidate)


def test_rejects_other_vendor_and_pids_outside_hongtai_range():
    assert not candidate_matches(SerialCandidate("COM13", "other", 0x1234, 0x7792))
    assert not candidate_matches(SerialCandidate("COM14", "other", USB_VID, 0x7790))
    assert not candidate_matches(SerialCandidate("COM15", "other", USB_VID, 0x7811))


def test_four_inch_panel_profiles_match_r5ync_region_json():
    base = {"model": SUPPORTED_MODEL, "version": "3.1"}
    assert device_profile(base, "highPerformance") == (30, 25)
    assert device_profile(base, "balanced") == (60, 30)
    assert device_profile(base, "highQuality") == (80, 60)

    for region in ("lm_v1", "lm_v6"):
        info = {**base, "region": {"value": region}}
        assert device_profile(info, "highPerformance") == (200, 25)
        assert device_profile(info, "balanced") == (240, 30)
        assert device_profile(info, "highQuality") == (260, 60)

    # lm_v4 é marcado LOVIN_COOL mas não possui overrides de perfil no region.json.
    assert device_profile({**base, "region": {"value": "lm_v4", "isLovinCoolDevice": True}},
                          "highQuality") == (30, 25)
    assert device_profile({"model": "other", "version": "3.1"}) == (80, 60)
    assert device_profile({"model": "other", "version": "2.6"}) == (50, 30)


def test_region_payload_profile_overrides_builtin_render_mode_limits():
    info = {
        "model": SUPPORTED_MODEL,
        "version": "3.1",
        "region": {
            "value": "custom",
            "balanced": {"maxSize": 42, "liveRate": 27},
        },
    }
    assert device_profile(info, "balanced") == (42, 27)


@pytest.mark.parametrize(("angle", "override", "default_rotate", "expected"), [
    (90, "auto", None, 270),
    (270, "auto", None, 90),
    (0, "auto", None, 270),
    (90, "auto", 180, 180),
    (90, 0, None, 0),
    (0, 90, None, 90),
    (180, "auto", None, 180),
])
def test_rotation_uses_hardware_region_and_manual_overrides(angle, override, default_rotate, expected):
    assert resolve_display_rotation(angle, override, default_rotate) == expected


def test_render_mode_normalization_has_balanced_default():
    assert normalize_render_mode(None) == "balanced"
    assert normalize_render_mode("performance") == "highPerformance"
    assert normalize_render_mode("quality") == "highQuality"


def test_serial_frame_interval_respects_both_fps_profile_and_uart_bandwidth():
    tiny = serial_frame_interval(100, 60)
    large = serial_frame_interval(20_000, 60)
    assert tiny == pytest.approx(1 / 60)
    assert large > tiny
    assert large == pytest.approx((20_000 * 10 / 2_000_000) * 1.15)


def test_live_frame_uses_length_jpeg_and_checksum_for_new_firmware():
    jpeg = b"\xff\xd8fake-jpeg\xff\xd9"
    payload = encode_live_frame(jpeg, "3.1")
    assert payload[:4] == len(jpeg).to_bytes(4, "little")
    assert payload[4:-2] == jpeg
    assert int.from_bytes(payload[-2:], "little") == sum(payload[:-2]) & 0xFFFF


def test_old_firmware_receives_raw_jpeg():
    jpeg = b"\xff\xd8old-frame\xff\xd9"
    assert encode_live_frame(jpeg, "2.6") == jpeg


class FakeSerial:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.is_open = True
        self.writes = []
        self.reads = bytearray()
        self.flush_calls = 0

    def reset_input_buffer(self):
        pass

    def write(self, data):
        self.writes.append(bytes(data))
        return len(data)

    def flush(self):
        self.flush_calls += 1

    def read(self, size):
        if not self.reads:
            return b""
        result = bytes(self.reads[:size])
        del self.reads[:size]
        return result

    def close(self):
        self.is_open = False


def test_transport_uses_two_megabaud_8n1_and_closes_cleanly():
    created = []

    def factory(**kwargs):
        port = FakeSerial(**kwargs)
        created.append(port)
        return port

    transport = Round5SerialTransport(serial_factory=factory)
    transport.open("COM9")
    assert created[0].kwargs == {
        "port": "COM9", "baudrate": 2_000_000, "bytesize": 8, "parity": "N",
        "stopbits": 1, "timeout": 0.05, "write_timeout": 1.0,
    }
    transport.send_command_no_wait(0x11)
    assert created[0].writes[0].startswith(PACKET_MAGIC)
    transport.close()
    assert not created[0].is_open



class IdentifyingSerial(FakeSerial):
    def __init__(self, info, **kwargs):
        super().__init__(**kwargs)
        self.info = info

    def write(self, data):
        written = super().write(data)
        if data.startswith(PACKET_MAGIC) and len(data) >= 5 and data[4] == CMD_GET_DEVICE_INFO:
            payload = json.dumps({"data": self.info}).encode("utf-8")
            self.reads.extend(build_packet(CMD_GET_DEVICE_INFO, payload))
        return written


def test_round5_service_only_reports_supported_panel_after_serial_identity_handshake():
    from syntra_studio.round5 import Round5Service

    info = {
        "model": SUPPORTED_MODEL,
        "width": 480,
        "height": 480,
        "version": "3.1",
        "region": "",
    }
    candidate = SerialCandidate("COM12", "USB Serial LCD", USB_VID, 0x7788)
    service = Round5Service(
        config=type("Config", (), {"round5": {}})(),
        port_provider=lambda: [candidate],
        serial_factory=lambda **kwargs: IdentifyingSerial(info, **kwargs),
    )

    service._detect()

    status = service.status()
    assert status.detected
    assert status.port == "COM12"
    assert status.model == SUPPORTED_MODEL
    assert (status.width, status.height) == (480, 480)
    assert (status.max_frame_kb, status.live_rate) == (60, 30)
    service.stop()


def test_round5_service_does_not_show_sidebar_device_for_another_lcd_model():
    from syntra_studio.round5 import Round5Service

    candidate = SerialCandidate("COM13", "USB Serial LCD", USB_VID, 0x7791)
    wrong_model = {"model": "TXW818-ST7701S-5.0inch", "width": 480, "height": 480, "version": "3.1"}
    service = Round5Service(
        config=type("Config", (), {"round5": {}})(),
        port_provider=lambda: [candidate],
        serial_factory=lambda **kwargs: IdentifyingSerial(wrong_model, **kwargs),
    )

    service._detect()

    assert not service.status().detected
    service.stop()



class FakeRound5Transport:
    def __init__(self):
        self.commands = []
        self.frames = []
        self.stopped = []

    def send_command_no_wait(self, command, payload=b""):
        self.commands.append((command, bytes(payload)))

    def send_jpeg(self, frame, firmware):
        self.frames.append((bytes(frame), str(firmware)))

    def stop_live(self, firmware):
        self.stopped.append(str(firmware))


def _streaming_service():
    from syntra_studio.round5 import Round5Service, Round5Status

    service = Round5Service(config=type("Config", (), {"round5": {}})())
    transport = FakeRound5Transport()
    service._transport = transport
    status = Round5Status(
        detected=True, port="COM9", firmware="3.1", live_rate=25,
        width=480, height=480, max_frame_kb=30, state="connected",
    )
    return service, transport, status


def test_stream_keeps_lcd_live_between_frames_and_sends_r5ync_keepalive():
    service, transport, status = _streaming_service()
    service.set_streaming(True)
    service.set_frame(b"first-jpeg")

    service._stream_cycle(status, now=100.0)
    assert transport.commands == [(0x11, b"")]
    assert transport.frames == [(b"first-jpeg", "3.1")]
    assert transport.stopped == []

    # Sem quadro pendente não significa parar o display: o painel deve manter a imagem.
    service._stream_cycle(status, now=100.01)
    assert transport.stopped == []
    assert transport.commands == [(0x11, b"")]

    # R5ync: primeiro keepalive 2 s após iniciar; depois a cada 1,5 s.
    service._stream_cycle(status, now=102.0)
    assert transport.commands == [(0x11, b""), (0x11, b"")]
    service._stream_cycle(status, now=103.5)
    assert transport.commands == [(0x11, b""), (0x11, b""), (0x11, b"")]

    service.set_streaming(False)
    service._stream_cycle(status, now=103.6)
    assert transport.stopped == ["3.1"]


def test_stream_does_not_drop_a_new_frame_before_the_configured_frame_interval():
    service, transport, status = _streaming_service()
    service.set_streaming(True)
    service.set_frame(b"frame-1")
    service._stream_cycle(status, now=10.0)
    assert [frame for frame, _fw in transport.frames] == [b"frame-1"]

    service.set_frame(b"frame-2")
    service._stream_cycle(status, now=10.01)
    assert [frame for frame, _fw in transport.frames] == [b"frame-1"]
    assert service._frame_pending

    service._stream_cycle(status, now=10.041)
    assert [frame for frame, _fw in transport.frames] == [b"frame-1", b"frame-2"]
    assert not service._frame_pending
    assert transport.stopped == []


def test_stopping_stream_clears_the_queued_frame_so_it_cannot_reappear():
    service, transport, status = _streaming_service()
    service.set_streaming(True)
    service.set_frame(b"queued-jpeg")
    service.set_streaming(False)
    service._stream_cycle(status, now=50.0)

    assert transport.frames == []
    assert transport.stopped == []
    assert not service._frame_pending



def test_send_jpeg_does_not_flush_uart_for_every_frame():
    created = []

    def factory(**kwargs):
        port = FakeSerial(**kwargs)
        created.append(port)
        return port

    transport = Round5SerialTransport(serial_factory=factory)
    transport.open("COM20")
    before = created[0].flush_calls
    transport.send_jpeg(b"\xff\xd8frame\xff\xd9", "3.1")
    assert created[0].flush_calls == before
    assert created[0].writes[-1].startswith(len(b"\xff\xd8frame\xff\xd9").to_bytes(4, "little"))
    transport.close()


def test_set_render_mode_updates_current_device_profile():
    from syntra_studio.round5 import Round5Service, Round5Status

    config = type("Config", (), {"round5": {"render_mode": "balanced"}})()
    service = Round5Service(config=config)
    service._set_status(Round5Status(
        detected=True,
        model=SUPPORTED_MODEL,
        firmware="3.1",
        region="lm_v1",
        region_profile={"value": "lm_v1"},
        max_frame_kb=240,
        live_rate=30,
    ))

    assert service.set_render_mode("highQuality") == "highQuality"
    status = service.status()
    assert (status.max_frame_kb, status.live_rate) == (260, 60)
    assert status.render_mode == "highQuality"
    assert config.round5["render_mode"] == "highQuality"
    service.stop()


def test_scan_without_lcd_logs_the_same_port_list_only_once(caplog):
    # Sem o LCD, a busca a cada 2 s repetia dois INFO longos e o log rotativo
    # de 512 KB perdia em minutos o registro do crash de vídeo.
    from syntra_studio.round5 import Round5Service

    ports = [SerialCandidate("COM1", "Communications Port (COM1)", None, None, "ACPI\\PNP0501\\0")]
    service = Round5Service(config=type("Config", (), {"round5": {}})(), port_provider=lambda: ports)
    caplog.set_level("INFO", logger="syntra_studio.round5")

    for _ in range(5):
        service._detect()
    assert len([r for r in caplog.records if r.levelname == "INFO"]) == 2

    ports.append(SerialCandidate("COM7", "USB Serial Device", None, None, "USB\\VID_1234"))
    service._detect()
    assert len([r for r in caplog.records if r.levelname == "INFO"]) == 4
    assert not service.status().detected
    service.stop()


# ------------------------------------------------- caminho de vídeo da página (Qt)
@pytest.fixture
def round5_page(tmp_path, monkeypatch):
    import os

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtMultimedia")
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    from syntra_studio import config as config_module
    from syntra_studio.config import Config
    from syntra_studio.fans import Snapshot
    from syntra_studio.gui.round5_page import Round5Page
    from syntra_studio.round5 import Round5Status

    monkeypatch.setattr(config_module, "config_dir", lambda: tmp_path)

    class FakeService:
        def __init__(self):
            self.frames = []

        def status(self):
            return Round5Status(detected=True, port="COM3", model=SUPPORTED_MODEL, firmware="3.1",
                                width=480, height=480, max_frame_kb=30, live_rate=25, state="ok")

        def render_mode(self):
            return "highPerformance"

        def set_frame(self, jpeg):
            self.frames.append(bytes(jpeg))

        def set_streaming(self, enabled):
            pass

        def set_brightness(self, value):
            return value

        def request_scan(self):
            pass

    win = type("Win", (), {})()
    win.round5 = FakeService()
    win.manager = type("Manager", (), {"config": Config(), "save": lambda self: None})()
    win.fans = type("Fans", (), {"snapshot": lambda self: Snapshot()})()
    win.current = "round5"
    page = Round5Page(win)
    page._selected_path = tmp_path / "clipe.mp4"
    page._sending = True
    yield page
    page._stop()
    page.deleteLater()
    app.processEvents()


class FakeVideoFrame:
    def __init__(self, image, pixel_format="PixelFormat.Format_YUV420P10", fail=False):
        self._image, self._format, self._fail = image, pixel_format, fail

    def isValid(self):
        return True

    def toImage(self):
        if self._fail:
            raise RuntimeError("buffer do decoder indisponível")
        return self._image

    def pixelFormat(self):
        return self._format


def test_video_frame_that_qt_cannot_convert_reports_instead_of_sending_nothing(round5_page, caplog):
    # Vídeo de 10 bits (HEVC de celular): QVideoFrame.toImage() devolve imagem nula.
    from PySide6.QtGui import QImage

    caplog.set_level("WARNING")
    for _ in range(3):
        round5_page._last_video_frame_at = 0.0
        round5_page._video_frame(FakeVideoFrame(QImage()))

    assert round5_page.win.round5.frames == []
    assert "Format_YUV420P10" in round5_page.preview.text()
    assert "H.264" in round5_page.connection.text()
    assert len([r for r in caplog.records if "formato de cor" in r.getMessage()]) == 1


def test_video_frame_error_is_logged_and_playback_keeps_running(round5_page, caplog):
    from PySide6.QtGui import QColor, QImage

    caplog.set_level("WARNING")
    round5_page._video_frame(FakeVideoFrame(QImage(), fail=True))
    assert any("quadro de vídeo" in r.getMessage() for r in caplog.records)

    image = QImage(1920, 1080, QImage.Format_RGB32)
    image.fill(QColor("#3366cc"))
    round5_page._last_video_frame_at = 0.0
    round5_page._video_frame(FakeVideoFrame(image, "PixelFormat.Format_NV12"))
    frames = round5_page.win.round5.frames
    assert len(frames) == 1
    assert frames[0][:2] == b"\xff\xd8" and len(frames[0]) <= 30 * 1024


def test_streaming_does_not_enumerate_serial_ports_on_every_cycle():
    # Durante o vídeo o ciclo roda a cada 5–80 ms; enumerar portas em todos
    # disputava o GIL com a interface. A presença é conferida 1x por segundo.
    from syntra_studio.round5 import PRESENCE_CHECK_INTERVAL, Round5Service, Round5Status

    calls = []
    candidate = SerialCandidate("COM3", "USB Serial LCD", USB_VID, 0x7788)
    service = Round5Service(config=type("Config", (), {"round5": {}})(),
                            port_provider=lambda: calls.append(1) or [candidate])
    status = Round5Status(detected=True, port="COM3")

    now = 100.0
    for _ in range(50):  # 50 ciclos de 20 ms = 1 s de vídeo
        assert service._lcd_still_present(status, now)
        now += 0.02
    assert len(calls) == 1

    assert service._lcd_still_present(status, 100.0 + PRESENCE_CHECK_INTERVAL)
    assert len(calls) == 2

    gone = Round5Status(detected=True, port="COM9")
    assert not service._lcd_still_present(gone, 100.0 + 2 * PRESENCE_CHECK_INTERVAL)
    service.stop()


def test_app_decodes_video_on_cpu_unless_user_overrides(monkeypatch):
    pytest.importorskip("PySide6.QtWidgets")
    try:
        from syntra_studio.gui.app import configure_video_decoding
    except (AttributeError, OSError) as exc:  # janela usa APIs do Windows
        pytest.skip(f"app indisponível fora do Windows: {exc}")
    import os

    monkeypatch.delenv("QT_FFMPEG_DECODING_HW_DEVICE_TYPES", raising=False)
    configure_video_decoding()
    assert os.environ["QT_FFMPEG_DECODING_HW_DEVICE_TYPES"] == ","

    monkeypatch.setenv("QT_FFMPEG_DECODING_HW_DEVICE_TYPES", "d3d11va")
    configure_video_decoding()
    assert os.environ["QT_FFMPEG_DECODING_HW_DEVICE_TYPES"] == "d3d11va"
