#!/usr/bin/env python3
"""gamacua javni demo — 10 koraka, samo neutralne stvari (Notepad + naš tekst).

Ne dira korisničke fajlove, interne sisteme, naloge ni kredencijale.
Svaki korak piše potpisan receipt (before/after sha, changed, proof).
"""
import importlib.util
import json
import os
import pathlib
import time

os.environ["GAMACUA_ALLOW_ACTIONS"] = "1"
BASE = pathlib.Path(__file__).resolve().parent
os.environ.setdefault("GAMACUA_RECEIPTS", str(BASE / "demo" / "receipts_public.jsonl"))
(BASE / "demo").mkdir(parents=True, exist_ok=True)
pathlib.Path(os.environ["GAMACUA_RECEIPTS"]).unlink(missing_ok=True)

spec = importlib.util.spec_from_file_location("g", str(BASE / "gamacua_mcp.py"))
g = importlib.util.module_from_spec(spec)
spec.loader.exec_module(g)

N = os.environ.get("GAMACUA_NODE", "local")
steps = []


def act(name, cmd, note=""):
    """Izvrši HC komandu i napiši receipt sa before/after sha."""
    b = g.observe(N).get("shot_sha") or ""
    r = g.hc(N, cmd)
    time.sleep(0.6)
    a = g.observe(N).get("shot_sha") or ""
    ch = (b != a)
    rec = g.receipt(N, cmd.split(" ")[0], {"cmd": cmd[:60]}, b, a, ch,
                    {"daemon_ok": bool(r.get("ok"))}, "ok" if (r.get("ok") and ch) else "fail")
    r2 = {"ok": bool(r.get("ok")), "changed": ch, "receipt": rec}
    add(name, r2, note)
    return r2


def add(name, res, note=""):
    steps.append({
        "n": len(steps) + 1, "step": name, "ok": bool(res.get("ok")),
        "changed": res.get("changed"),
        "hash": ((res.get("receipt") or {}).get("hash") or "")[:12],
        "note": note,
    })
    print(f"  {len(steps):2d}. {name:30s} ok={res.get('ok')} changed={res.get('changed')} {note}")


# 1 baseline
o = g.observe(N)
add("observe (baseline)", {"ok": o.get("ok"), "changed": None}, f"scale={o.get('scale')} sha={(o.get('shot_sha') or '')[:8]}")

# 2 otvori Notepad
r = g.hc(N, "open notepad")
time.sleep(2)
add("open notepad", {"ok": r.get("ok"), "changed": None}, "neutralna aplikacija")

# 3 potvrdi prozor
w = g.hc(N, "windows")
titles = [x.get("title", "") for x in (w.get("windows") or [])]
ok_w = any("Blok za pisanje" in t or "Notepad" in t for t in titles)
add("window present", {"ok": ok_w, "changed": None}, f"{len(titles)} prozora")

# 4 klik na meni (dokaz klik+dpi)
r = g.click_text_ocr(N, "Datoteka")
add("click label 'Datoteka'", r, "meni se otvorio" if r.get("changed") else "")

# 5 zatvori meni
act("key esc", "key esc", "meni zatvoren")

# 6 upiši tekst
txt = "gamacua public demo " + time.strftime("%Y-%m-%d %H:%M")
act("type text", "type " + txt, txt[:32])

# 7 potvrdi da je tekst na ekranu (OCR)
time.sleep(1)
boxes = (g.hc(N, "ocr_win").get("boxes") or [])
found = any("gamacua" in (b.get("text") or "").lower() for b in boxes)
add("verify text via OCR", {"ok": found, "changed": found}, f"{len(boxes)} boxeva")

# 8 drugi red
act("key enter", "key enter", "")

# 9 zatvori Notepad (bez čuvanja)
act("close notepad (alt+f4)", "key alt+f4", "dijalog za čuvanje ako se pojavi")
time.sleep(0.8)

# 10 odbaci čuvanje ako dijalog postoji
d = g.click_text_ocr(N, "Ne")
add("discard changes", d, "neutralno: naš test tekst")

summary = {
    "node": N, "steps": len(steps),
    "ok_steps": sum(1 for s in steps if s["ok"]),
    "changed_steps": sum(1 for s in steps if s["changed"]),
    "receipts": len(open(os.environ["GAMACUA_RECEIPTS"]).read().strip().splitlines()),
    "scope": "samo Notepad i naš test tekst; bez korisničkih fajlova, naloga i internih sistema",
}
(BASE / "demo" / "summary_public.json").write_text(
    json.dumps({"summary": summary, "steps": steps}, indent=1, ensure_ascii=False))
print("\nSUMMARY:", json.dumps(summary, ensure_ascii=False))
