from syntra_studio import fps


def test_related_follows_parent_chain():
    parents = {10: 1, 20: 10, 30: 20, 99: 1}
    assert fps.related(10, 30, parents) and fps.related(30, 10, parents)
    assert not fps.related(99, 30, parents)


def test_current_does_not_borrow_fps_from_unrelated_process(monkeypatch):
    mon = fps.FpsMonitor()
    for i in range(60):
        mon.counter.add(555, 100.0 + i / 60)  # navegador desenhando a 60 fps
    monkeypatch.setattr(fps, "foreground_pid", lambda: 777)  # o jogo da frente não tem quadros visíveis
    monkeypatch.setattr(fps, "related", lambda a, b, parents=None: False)
    monkeypatch.setattr(mon.counter, "stats", lambda pid, now=None: None if pid == 777 else {"fps": 60})
    assert mon.current() == (777, None)
    monkeypatch.setattr(fps, "related", lambda a, b, parents=None: True)
    assert mon.current() == (555, {"fps": 60})
