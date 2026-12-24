#!/usr/bin/env python3
"""conformance.py — provjeri da li HC daemon poštuje HC/2 ugovor (G1–G7).

Upotreba:  python3 conformance.py --host 127.0.0.1 --port 7100 [--token FILE]
Izlaz:     PASS/FAIL po pravilu + završni skor.
"""
import argparse
import json
import os
import socket
import time

ap = argparse.ArgumentParser()
ap.add_argument("--host", default="127.0.0.1")
ap.add_argument("--port", type=int, default=7100)
ap.add_argument("--token", default=os.path.expanduser("~/.gama_hc_token"))
a = ap.parse_args()

TOK = ""
if os.path.exists(a.token):
    try:
        TOK = open(a.token, encoding="utf-8", errors="ignore").read().strip()
    except Exception:
        pass

sock = socket.create_connection((a.host, a.port), timeout=60)
f = sock.makefile("rw", encoding="utf-8", newline="\n")
results = []


def call(cmd, args=None, tok=True, rid="r"):
    m = {"v": 2, "cmd": cmd, "args": args or {}, "id": rid}
    if tok and TOK:
        m["tok"] = TOK
    f.write(json.dumps(m) + "\n")
    f.flush()
    return json.loads(f.readline())


def check(name, cond, detail=""):
    results.append((name, bool(cond), detail))
    print(f"  {'PASS' if cond else 'FAIL'}  {name:38s} {detail[:70]}")


# G0 hello
h = call("hello", tok=False)
check("hello bez tokena", h.get("ok") and (h.get("data") or {}).get("daemon"), str((h.get("data") or {}).get("backend")))

# G6 auth
if TOK:
    noauth = call("click", {"target": {"x": 1, "y": 1}}, tok=False)
    check("G6 akcija bez tokena odbijena", noauth.get("ok") is False and "auth" in json.dumps(noauth), str(noauth.get("err"))[:40])

# G4 observe sha + dpi
o = call("observe")
d = o.get("data") or {}
check("G4 observe vraća sha", bool(d.get("sha")), (d.get("sha") or "")[:16])
check("G4 observe vraća dpi.scale", isinstance((d.get("dpi") or {}).get("scale"), list), str((d.get("dpi") or {}).get("scale")))
check("G4 observe vraća prozore", isinstance(d.get("windows"), list), f"{len(d.get('windows') or [])} prozora")

# G1/G2 akcija bez efekta mora biti ok:false
t = call("type", {"text": "hc2-conformance-" + str(int(time.time()) % 100000)})
meta = t.get("meta") or {}
if meta.get("changed") is False:
    check("G2 changed=false ⇒ ok=false", t.get("ok") is False and meta.get("why") == "no_visual_change", str(meta.get("why")))
else:
    check("G2 changed polje postoji", "changed" in meta, str(meta.get("changed")))

# G3 timeout: nepoznata komanda mora biti brza i uredna
t0 = time.time()
u = call("nepostojeca_komanda_xyz")
dt = time.time() - t0
check("G3 nepoznata komanda → ok:false", u.get("ok") is False, str(u.get("err"))[:40])
check("G3 odgovor < 5 s", dt < 5, f"{dt:.2f}s")

# G5 hwnd/window
w = call("windows")
check("G5 windows lista", isinstance((w.get("data") or {}).get("windows"), list), f"{len((w.get('data') or {}).get('windows') or [])}")

# G7 audit (samo lokalno)
au = os.path.join("/var/log/gama", "hc2_audit.jsonl") if os.name != "nt" else ""
if au and os.path.exists(au):
    n = sum(1 for _ in open(au, encoding="utf-8", errors="ignore"))
    check("G7 audit zapisuje", n > 0, f"{n} linija")

ok = sum(1 for _, c, _ in results if c)
print(f"\nSKOR: {ok}/{len(results)} ({100*ok//max(1,len(results))}%)")
raise SystemExit(0 if ok == len(results) else 1)
