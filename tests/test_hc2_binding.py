"""HC/2 daemon: observation-bound actions, v1 compatibility aliases, fail-closed auth."""
import json
import os
import socket
import subprocess
import sys
import time
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def _rpc(port, payload, timeout=10):
    with socket.create_connection(("127.0.0.1", port), timeout=timeout) as c:
        f = c.makefile("rw", encoding="utf-8", newline="\n")
        f.write(json.dumps(payload) + "\n"); f.flush()
        return json.loads(f.readline())


def _v1(port, line, tok):
    return _rpc(port, {"cmd": line, "tok": tok})


@pytest.fixture(scope="module")
def daemon(tmp_path_factory):
    if not os.environ.get("DISPLAY"):
        pytest.skip("no DISPLAY (run under xvfb-run for the HC daemon tests)")
    tmp = tmp_path_factory.mktemp("hc2")
    tf = tmp / "token"
    tok = "test-" + os.urandom(6).hex()
    tf.write_text(tok)
    port = _free_port()
    env = dict(os.environ, HC2_TOKEN_FILE=str(tf))
    env.pop("GAMA_HC_TOKEN", None)
    proc = subprocess.Popen([sys.executable, str(ROOT / "hc2d.py"), "--port", str(port), "--bind", "127.0.0.1"],
                            env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    for _ in range(60):
        try:
            r = _rpc(port, {"cmd": "hello"}, timeout=2)
            if r.get("ok"):
                break
        except Exception:
            time.sleep(0.15)
    else:
        proc.kill()
        pytest.fail("daemon did not start")
    yield port, tok
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except Exception:
        proc.kill()


def test_hello_and_caps_advertise_observation_binding(daemon):
    port, tok = daemon
    h = _rpc(port, {"v": 2, "cmd": "hello", "args": {}, "tok": tok, "id": "h1"})
    assert h["data"]["coord_space"] == "screenshot"
    assert h["data"]["expect_sha"] is True
    c = _rpc(port, {"v": 2, "cmd": "caps", "args": {}, "tok": tok, "id": "c1"})
    assert c["data"]["expect_sha"] is True
    assert "wait_idle" in c["data"]["caps"]


def test_v1_size_exposes_scale_and_coord_space(daemon):
    port, tok = daemon
    r = _v1(port, "size", tok)
    assert r["ok"] is True
    assert r["coord_space"] == "screenshot"
    assert isinstance(r["scale"], list) and len(r["scale"]) == 2


def test_stale_observation_refuses_click_before_acting(daemon):
    port, tok = daemon
    shot = _v1(port, "shot_meta", tok)
    if not shot.get("ok"):
        pytest.skip("no screenshot backend in this environment (install mss/scrot/imagemagick)")
    bad = _v1(port, "@" + "0" * 64 + " tap 10 10", tok)
    assert bad["ok"] is False
    assert bad.get("why") == "stale_observation"


def test_v1_aliases_used_by_gamacua_exist(daemon):
    port, tok = daemon
    o = _v1(port, "ocr_fast", tok)
    assert o["ok"] is True and "ocr" in o
    w = _v1(port, "windows_json", tok)
    assert w["ok"] is True and isinstance(w["windows"], list)
    i = _v1(port, "wait_idle", tok)
    assert i["ok"] is True and i.get("why") == "non_visual"


def test_v1_parse_unquotes_json_strings_and_maps_waits():
    sys.path.insert(0, str(ROOT))
    import hc2d
    assert hc2d.v1_parse('type_into "abc"') == ("type", {"text": "abc"})
    assert hc2d.v1_parse('click_text "Upiši"') == ("click", {"target": {"text": "Upiši"}})
    assert hc2d.v1_parse('wait_text "Faktura"') == ("verify", {"expect": {"text": "Faktura"}})
    assert hc2d.v1_parse("ocr_fast") == ("ocr", {})
    assert hc2d.v1_parse("windows_json") == ("windows", {})
    assert hc2d.v1_parse("wait_idle") == ("wait_idle", {})


def test_daemon_refuses_to_start_without_token(tmp_path):
    env = {k: v for k, v in os.environ.items() if k not in ("GAMA_HC_TOKEN", "HC2_TOKEN_FILE")}
    env["HC2_NO_TOKEN_LOOKUP"] = "1"
    env["HOME"] = str(tmp_path)
    p = subprocess.run([sys.executable, str(ROOT / "hc2d.py"), "--port", str(_free_port()), "--bind", "127.0.0.1"],
                       env=env, capture_output=True, text=True, timeout=15)
    assert p.returncode == 2
    assert "refusing to start without auth" in (p.stdout + p.stderr)


def test_invalid_key_combo_is_rejected():
    sys.path.insert(0, str(ROOT))
    import hc2d
    with pytest.raises(ValueError):
        hc2d.do_key("Return; rm -rf /")
    with pytest.raises(ValueError):
        hc2d.do_key("$(whoami)")
