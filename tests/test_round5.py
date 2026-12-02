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
    parse_device_info_response,
    parse_packet,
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


def test_known_four_inch_panel_uses_conservative_r5ync_frame_profile():
    assert device_profile({"model": SUPPORTED_MODEL, "version": "3.1"}) == (30, 25)
    assert device_profile({"model": "other", "version": "3.1"}) == (80, 60)
    assert device_profile({"model": "other", "version": "2.6"}) == (50, 30)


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

    def reset_input_buffer(self):
        pass

    def write(self, data):
        self.writes.append(bytes(data))
        return len(data)

    def flush(self):
        pass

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
    assert (status.max_frame_kb, status.live_rate) == (30, 25)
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
