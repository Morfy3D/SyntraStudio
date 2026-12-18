from syntra_studio import conflicts


def test_close_stops_services_then_kills_and_verifies(monkeypatch):
    calls = []
    monkeypatch.setattr(conflicts, "_run", lambda cmd, timeout=20: calls.append(cmd[:2]) or type("R", (), {"stdout": ""})())
    monkeypatch.setattr(conflicts.time, "sleep", lambda s: None)
    monkeypatch.setattr(conflicts.sys, "platform", "win32")
    ok, _ = conflicts.close(["razerappengine.exe"], "Razer Synapse")
    assert ok
    assert calls[0] == ["sc", "stop"]
    assert ["taskkill", "/F"] in calls


def test_close_reports_when_app_keeps_coming_back(monkeypatch):
    monkeypatch.setattr(conflicts, "_run",
                        lambda cmd, timeout=20: type("R", (), {"stdout": '"razerappengine.exe","1"'})())
    monkeypatch.setattr(conflicts.time, "sleep", lambda s: None)
    monkeypatch.setattr(conflicts.sys, "platform", "win32")
    ok, msg = conflicts.close(["razerappengine.exe"], "Razer Synapse")
    assert not ok and "razerappengine.exe" in msg
