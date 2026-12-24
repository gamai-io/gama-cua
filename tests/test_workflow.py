"""Workflow: snimi, provjeri integritet, ponovi, i padni kad se efekti razlikuju."""
import hashlib
import json

import pytest

import gamacua_workflow as wf


class FakeHC:
    def __init__(self, replies):
        self.replies = list(replies)
        self.n = 0

    def __call__(self, cmd, **kw):
        if cmd == "screenshot":
            self.n += 1
            return {"ok": True, "sha256": hashlib.sha256(("s%d" % self.n).encode()).hexdigest()}
        return self.replies.pop(0) if self.replies else {"ok": True, "changed": True, "verified": True}


STEPS = [{"verb": "type", "text": "4471"}]
RUN = {"steps": [{"step": 0, "effect": {"changed": True, "verified": True, "why": None}}],
       "stopped": None, "chain": {"ok": True, "count": 1, "head": "a" * 64}, "receipts": []}


def test_save_then_load_roundtrip(tmp_path):
    path = tmp_path / "w.json"
    doc = wf.save(path, "unos-4471", STEPS, RUN)
    back = wf.load(path)
    assert back["name"] == "unos-4471" and back["steps"] == STEPS
    assert back["sha256"] == doc["sha256"]


def test_tampered_workflow_is_refused(tmp_path):
    path = tmp_path / "w.json"
    wf.save(path, "x", STEPS, RUN)
    d = json.loads(path.read_text())
    d["steps"][0]["text"] = "9999"
    path.write_text(json.dumps(d))
    with pytest.raises(ValueError):
        wf.load(path)


def test_saved_at_is_not_part_of_the_hash(tmp_path):
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    wf.save(a, "x", STEPS, RUN)
    wf.save(b, "x", STEPS, RUN)
    da, db = json.loads(a.read_text()), json.loads(b.read_text())
    da["saved_at"], db["saved_at"] = "2026-01-01T00:00:00Z", "2027-01-01T00:00:00Z"
    a.write_text(json.dumps(da)); b.write_text(json.dumps(db))
    assert wf.load(a)["sha256"] == wf.load(b)["sha256"]


def test_replay_ok_when_effects_match(tmp_path):
    path = tmp_path / "w.json"
    wf.save(path, "x", STEPS, RUN)
    hc = FakeHC([{"ok": True, "changed": True, "verified": True}])
    out = wf.replay(path, hc)
    assert out["ok"] is True and out["diverged"] == []


def test_replay_fails_when_effect_diverges(tmp_path):
    path = tmp_path / "w.json"
    wf.save(path, "x", STEPS, RUN)
    hc = FakeHC([{"ok": False, "changed": False, "why": "no_visual_change"}])
    out = wf.replay(path, hc)
    assert out["ok"] is False
    assert out["diverged"] and "changed" in out["diverged"][0]["diff"]


def test_empty_workflow_is_not_saved(tmp_path):
    with pytest.raises(ValueError):
        wf.save(tmp_path / "w.json", "x", [], RUN)
