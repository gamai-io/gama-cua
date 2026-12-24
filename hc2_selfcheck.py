#!/usr/bin/env python3
"""hc2 self-verify: prove the daemon works on THIS machine, without touching the
running one and without typing or clicking on the operator's desktop.

What it does:
  1. picks a free port and a temporary token file,
  2. starts `hc2d.py --port <free> --bind 127.0.0.1` as a child process,
  3. runs read-only checks (who, size, windows, observe, auth refusal, unknown command),
  4. stops the child and prints one JSON line.

It never sends `type`, `tap`, `key` or `scroll`, so it cannot disturb the session
that is already open on the display.

    python3 hc2_selfcheck.py                # human summary + JSON
    python3 hc2_selfcheck.py --json         # JSON only
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DAEMON = os.path.join(HERE, "hc2d.py")


def free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def rpc(port: int, cmd: str, args=None, token: str = "", timeout: float = 10.0):
    payload = json.dumps({"cmd": cmd, "args": args or {}, "tok": token, "id": "selfcheck"}).encode()
    t0 = time.perf_counter()
    with socket.create_connection(("127.0.0.1", port), timeout=timeout) as s:
        s.sendall(payload + b"\n")
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
    dt = (time.perf_counter() - t0) * 1000.0
    try:
        return json.loads(buf.decode("utf-8", "replace")), dt
    except Exception:
        return {"ok": False, "err": "bad_json", "raw": buf[:120].decode("utf-8", "replace")}, dt


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="hc2 selfcheck")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--keep", action="store_true", help="leave the temp daemon running")
    a = ap.parse_args(argv)

    checks = []

    def add(name, ok, detail=""):
        checks.append({"check": name, "ok": bool(ok), "detail": str(detail)[:120]})

    if not os.path.exists(DAEMON):
        print(json.dumps({"ok": False, "err": "hc2d.py not found next to this script"}))
        return 2

    tmp = tempfile.mkdtemp(prefix="hc2-selfcheck.")
    token_file = os.path.join(tmp, "token")
    token = "selfcheck-" + os.urandom(8).hex()
    with open(token_file, "w", encoding="utf-8") as fh:
        fh.write(token)
    os.chmod(token_file, 0o600)

    port = free_port()
    env = dict(os.environ)
    env["HC2_TOKEN_FILE"] = token_file
    env.setdefault("DISPLAY", ":1")
    log = open(os.path.join(tmp, "daemon.log"), "w", encoding="utf-8")
    proc = subprocess.Popen([sys.executable, DAEMON, "--port", str(port), "--bind", "127.0.0.1"],
                            cwd=HERE, env=env, stdout=log, stderr=subprocess.STDOUT, text=True)
    started = time.time()
    up = False
    for _ in range(60):
        if proc.poll() is not None:
            break
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                up = True
                break
        except OSError:
            time.sleep(0.25)

    add("daemon starts", up, "port %d" % port)
    if up:
        hello, _ = rpc(port, "hello", token=token)
        hd = hello.get("data") or {}
        add("hello returns the daemon", bool(hello.get("ok")) and bool(hd.get("daemon")),
            str(hd.get("daemon") or hello.get("err"))[:40])

        noauth, _ = rpc(port, "windows", token="")
        add("action without token refused", noauth.get("ok") is False and noauth.get("err") == "token",
            str(noauth.get("err"))[:40])

        caps, _ = rpc(port, "caps", token=token)
        cl = (caps.get("data") or {}).get("caps") or []
        add("caps lists the action surface", caps.get("ok") and len(cl) >= 8, "%d caps" % len(cl))

        win, _ = rpc(port, "windows", token=token)
        add("windows returns a list", win.get("ok") and isinstance((win.get("data") or {}).get("windows"), list),
            str(win.get("err"))[:60])

        obs, ms = rpc(port, "observe", token=token)
        od = obs.get("data") or {}
        add("observe returns a screen hash", bool(od.get("sha")), (od.get("sha") or "")[:16])
        add("observe under 5 s", ms < 5000, "%.0f ms" % ms)

        unknown, ums = rpc(port, "definitely_not_a_command", token=token)
        add("unknown command fails cleanly", unknown.get("ok") is False, str(unknown.get("err"))[:40])
        add("unknown command under 5 s", ums < 5000, "%.0f ms" % ums)

    if not a.keep:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()
    log.close()
    total_ms = (time.time() - started) * 1000.0

    passed = sum(1 for c in checks if c["ok"])
    out = {"ok": passed == len(checks), "passed": passed, "total": len(checks),
           "ms": round(total_ms), "port": port, "checks": checks}
    if a.json:
        print(json.dumps(out, ensure_ascii=False))
    else:
        for c in checks:
            print(("  PASS  " if c["ok"] else "  FAIL  ") + c["check"] + ("  (" + c["detail"] + ")" if c["detail"] else ""))
        print("\n  %d/%d in %.0f ms on port %d" % (passed, len(checks), total_ms, port))
        print(json.dumps({k: out[k] for k in ("ok", "passed", "total", "ms")}, ensure_ascii=False))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
