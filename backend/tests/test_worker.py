"""Job orchestration: two processes (separate, then analyze) and one automatic retry."""
from app import db
from app.worker import Worker


def _song(client, wav_bytes):
    return client.post("/api/songs", files={"file": ("w.wav", wav_bytes(), "audio/wav")}, data={"model": "htdemucs"}).json()["song"]["id"]


def _out(**kw):
    base = {"separated": None, "result": None, "error": None, "code": 0, "err_tail": "", "deleted": False}
    return {**base, **kw}


def _fake_worker(monkeypatch, outcomes):
    w = Worker.__new__(Worker)  # no background thread
    w._cancelled, w.device, w.current, w.proc = set(), "cpu", None, None
    calls = []

    def spawn(sid, args):
        calls.append(args[0])
        return outcomes.pop(0)

    monkeypatch.setattr(w, "_spawn", spawn)
    monkeypatch.setattr(Worker, "RETRY_DELAY_S", 0)
    return w, calls


SEP = {"type": "separated", "stems": ["vocals"], "device": "cuda", "mix": "x/source.wav"}
RES = {"type": "result", "stems": ["vocals"], "analysis": {"key": "C", "bpm": 120}}


def test_two_stage_success(client, wav_bytes, monkeypatch):
    sid = _song(client, wav_bytes)
    w, calls = _fake_worker(monkeypatch, [_out(separated=SEP), _out(result=RES)])
    w._run(db.get_song(sid))
    s = db.get_song(sid)
    assert s["status"] == "done" and s["device"] == "cuda" and s["analysis"]["key"] == "C"
    assert calls == ["htdemucs", "--analyze"]


def test_crash_is_retried_once(client, wav_bytes, monkeypatch):
    sid = _song(client, wav_bytes)
    w, calls = _fake_worker(monkeypatch, [_out(code=3221225477), _out(separated=SEP), _out(result=RES)])
    w._run(db.get_song(sid))
    assert db.get_song(sid)["status"] == "done"
    assert calls == ["htdemucs", "htdemucs", "--analyze"]


def test_analysis_oom_retries_only_analysis(client, wav_bytes, monkeypatch):
    sid = _song(client, wav_bytes)
    oom = _out(error="MemoryError: Unable to allocate 196. MiB", code=1)
    w, calls = _fake_worker(monkeypatch, [_out(separated=SEP), oom, _out(result=RES)])
    w._run(db.get_song(sid))
    assert db.get_song(sid)["status"] == "done"
    assert calls == ["htdemucs", "--analyze", "--analyze"]  # separation not repeated


def test_real_errors_are_not_retried(client, wav_bytes, monkeypatch):
    sid = _song(client, wav_bytes)
    w, calls = _fake_worker(monkeypatch, [_out(error="AudioError: arquivo corrompido", code=1)])
    w._run(db.get_song(sid))
    s = db.get_song(sid)
    assert s["status"] == "error" and "corrompido" in s["error"] and calls == ["htdemucs"]


def test_second_memory_failure_explains(client, wav_bytes, monkeypatch):
    sid = _song(client, wav_bytes)
    w, _ = _fake_worker(monkeypatch, [_out(code=3221225477), _out(code=3221225477)])
    w._run(db.get_song(sid))
    assert "paginação" in db.get_song(sid)["error"]
