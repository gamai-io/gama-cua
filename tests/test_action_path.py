"""Action path: click_text mora proizvesti receipt koji se provjeri offline, bez daemona.

Ovaj test pokriva rupu iz inventara (gap #3): `cua_click_text` je do sada bio vezan samo na živi HC,
pa se nije moglo provjeriti da li se receipt uopšte zapiše, da li se lanac veže i da li se izmjena vidi.
HC je ovdje zamijenjen funkcijom koja vraća stanja po komandi — sve ostalo je stvarni kod.
"""
import json

import pytest

import gamacua_mcp as g


class FakeHC:
    """Bilježi komande i vraća stanja koja se mijenjaju tačno jednom, na `click_text`."""

    def __init__(self):
        self.calls = []
        self.clicked = False

    def __call__(self, node, cmd, timeout=60):
        self.calls.append(cmd)
        if cmd == "shot_meta":
            sha = "b" * 64 if self.clicked else "a" * 64
            return {"ok": True, "sha256": sha, "size": [1920, 1080], "ms": 12}
        if cmd == "ocr_fast":
            return {"ok": True, "text": "Faktura 4471 | Upiši"}
        if cmd == "windows_json":
            return {"ok": True, "windows": [{"title": "STARA FAKTURA"}]}
        if cmd == "size":
            return {"ok": True, "scale": 1.0, "physical": [1920, 1080]}
        if cmd.startswith("click_text"):
            self.clicked = True
            return {"ok": True, "via": "a11y", "element": "Upiši"}
        return {"ok": False, "err": "neočekivana komanda: " + cmd}


@pytest.fixture()
def wired(monkeypatch, tmp_path):
    fake = FakeHC()
    receipts = tmp_path / "receipts.jsonl"
    monkeypatch.setattr(g, "hc", fake)
    monkeypatch.setattr(g, "RECEIPTS", receipts)
    monkeypatch.setattr(g, "ALLOW", True)
    monkeypatch.setattr(g.time, "sleep", lambda *_: None)
    return fake, receipts


def test_click_text_writes_one_receipt_and_links_it(wired):
    fake, receipts = wired
    first = g.click_text("server", "Upiši")
    assert first["ok"] is True, first
    assert first["changed"] is True, "screenshot se promijenio, receipt mora to reći"
    assert any(c.startswith("click_text") for c in fake.calls), fake.calls
    assert receipts.exists() and len(receipts.read_text().splitlines()) == 1

    second = g.click_text("server", "Upiši")
    lines = [json.loads(line) for line in receipts.read_text().splitlines()]
    assert len(lines) == 2
    assert lines[1]["prev_hash"] == lines[0]["hash"], "drugi receipt mora pokazati na prvi"
    assert second["receipt"]["prev_hash"] == lines[0]["hash"]

    verified = g.receipts_verify()
    assert verified["ok"] is True, verified
    assert verified["count"] == 2
    assert verified["head"] == lines[-1]["hash"]


def test_a_changed_byte_breaks_the_chain(wired):
    _, receipts = wired
    g.click_text("server", "Upiši")
    lines = receipts.read_text().splitlines()
    tampered = json.loads(lines[0])
    tampered["changed"] = not tampered["changed"]      # jedan bajt drugačije
    receipts.write_text(json.dumps(tampered) + "\n")
    result = g.receipts_verify()
    assert result["ok"] is False
    assert result["broken_at"] == 1


def test_unknown_state_does_not_fake_a_change(monkeypatch, tmp_path):
    """Čvor bez hasha (npr. shot_meta bez `sha`/`sha256`) ne smije proizvesti changed: true."""
    class NoHash(FakeHC):
        def __call__(self, node, cmd, timeout=60):
            if cmd == "shot_meta":
                return {"ok": True, "size": [1920, 1080]}
            return super().__call__(node, cmd, timeout)

    fake = NoHash()
    receipts = tmp_path / "r.jsonl"
    monkeypatch.setattr(g, "hc", fake)
    monkeypatch.setattr(g, "RECEIPTS", receipts)
    monkeypatch.setattr(g, "ALLOW", True)
    monkeypatch.setattr(g.time, "sleep", lambda *_: None)
    out = g.click_text("server", "Upiši")
    assert out["changed"] is None, out
    assert out["receipt"]["changed"] is None
    assert out["receipt"]["verdict"] == "no_state"
    assert g.receipts_verify()["ok"] is True


def test_actions_are_refused_unless_enabled(monkeypatch, tmp_path):
    monkeypatch.setattr(g, "RECEIPTS", tmp_path / "r.jsonl")
    monkeypatch.setattr(g, "ALLOW", False)
    out = g.click_text("server", "Upiši")
    assert out["ok"] is False
    assert "GAMACUA_ALLOW_ACTIONS" in out["err"]
    assert not (tmp_path / "r.jsonl").exists(), "odbijen poziv ne smije pisati receipt"


def test_tap_scales_image_coordinates_to_physical(monkeypatch, tmp_path):
    """Koordinata iz snimka mora otići daemonu u fizičkim pikselima (DPI 125 %)."""
    seen = {}

    class Scaled(FakeHC):
        def __call__(self, node, cmd, timeout=60):
            if cmd == "size":
                return {"ok": True, "scale": [1.25, 1.25], "physical": [2400, 1350]}
            if cmd.startswith("tap "):
                seen["tap"] = cmd
                self.clicked = True
                return {"ok": True, "changed": True}
            return super().__call__(node, cmd, timeout)

    fake = Scaled()
    monkeypatch.setattr(g, "hc", fake)
    monkeypatch.setattr(g, "RECEIPTS", tmp_path / "r.jsonl")
    monkeypatch.setattr(g, "ALLOW", True)
    monkeypatch.setattr(g.time, "sleep", lambda *_: None)
    out = g.tap("server", 1000, 600)
    assert seen.get("tap") == "tap 1250 750", seen
    assert out["scaled"] == [1250, 750]
    assert out["receipt"]["args_sha"] and g.receipts_verify()["ok"] is True
