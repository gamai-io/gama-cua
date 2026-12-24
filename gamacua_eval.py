"""Eval kit: kupac pokrene svoje zadatke na svom ekranu i dobije broj + lanac dokaza.

    python3 gamacua_eval.py tasks.json [--node podrum] [--out eval_result.json] [--pack ime]

`tasks.json`:
    {
      "name": "erp-unos",
      "node": "podrum",
      "policy": {"deny_apps": ["windowsterminal.exe"]},
      "tasks": [
        {"id": "unos-1", "steps": [{"verb": "type", "text": "4471"}], "expect_title": "4471"},
        {"id": "readonly", "steps": [{"verb": "type", "text": "x"}], "expect_stop": "unverified_effect"}
      ]
    }

Rezultat po zadatku: ok (svi koraci + ocekivani naslov), stopped (razlog), receipts, chain.
Skript ne izmislja uspjeh: `expect_title` se provjerava na stvarnom naslovu prozora.
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import sys
from typing import Any, Callable, Dict, List

import gamacua_guard as guard
import gamacua_task as task

DEFAULT_NODE = "local"


def titles(hc: Callable[[str], Dict[str, Any]]) -> List[str]:
    r = hc("windows") or {}
    return [str(w.get("title") or "") for w in (r.get("windows") or [])]


def uia_has(hc: Callable[[str], Dict[str, Any]], name: str) -> bool:
    """Da li je ime vidljivo u UIA stablu fokusiranog prozora (npr. dugme kalkulatora)."""
    tree = hc("uiatree") or {}
    needle = str(name).lower()
    return any(needle in str(n.get("name") or "").lower() for n in (tree.get("nodes") or []))


def ocr_has(hc: Callable[[str], Dict[str, Any]], needle: str) -> bool:
    """Da li OCR snimka sadrzi tekst (npr. vrijednost u celiji koju UIA ne izlaze).

    Probava `ocr_win` (Windows) pa `ocr` (Linux/tesseract) — isti oblik odgovora.
    """
    r = hc("ocr_win") or {}
    if not (r.get("ok") or r.get("boxes") or r.get("data")):
        r = hc("ocr") or {}
    boxes = r.get("boxes") or r.get("data", {}).get("boxes") or []
    needle = str(needle).strip().lower()
    return any(needle in str(b.get("text") or "").strip().lower() for b in boxes)


def run_eval(spec: Dict[str, Any], hc_factory: Callable[[str], Callable[[str], Dict[str, Any]]],
             workflow_base: str = "") -> Dict[str, Any]:
    """Izvrsi zadatke; ako je dat workflow_base, prvi prolaz snima a svaki sljedeci replaya."""
    """Izvrsi sve zadatke iz spec-a. hc_factory(node) -> hc(cmd) -> dict."""
    node = spec.get("node") or DEFAULT_NODE
    hc = hc_factory(node)
    pol = spec.get("policy") or {}
    policy = guard.Policy(**pol) if pol else None
    results = []
    passed = 0
    for t in spec.get("tasks") or []:
        steps_t = t.get("steps") or []
        do_review = bool(t.get("review", spec.get("review", False)))
        approved = t.get("approved")
        if approved is None and do_review and spec.get("auto_approve"):
            approved = list(range(len(steps_t)))
        wf_path = None
        wf_mode = None
        if workflow_base:
            import gamacua_workflow as _wf
            import pathlib as _pl
            wf_path = _pl.Path("%s_%s.json" % (workflow_base, str(t.get("id") or "task")))
            if wf_path.exists():
                doc = _wf.load(wf_path)
                steps_t = doc["steps"]
                out = task.run_task(steps_t, hc, policy=policy,
                                    context=t.get("context") or {}, start_at=0,
                                    review=do_review, approved=approved)
                diverged = []
                for i, (exp, st) in enumerate(zip(doc["effects"], out.get("steps") or [])):
                    diff = _wf.compare(exp, st.get("effect") or {})
                    if diff:
                        diverged.append({"step": i, "diff": diff})
                out["diverged"] = diverged
                wf_mode = "replayed"
            else:
                out = task.run_task(steps_t, hc, policy=policy,
                                    context=t.get("context") or {}, start_at=0,
                                    review=do_review, approved=approved)
                if not out.get("stopped"):
                    _wf.save(wf_path, str(t.get("id") or "task"), steps_t, out)
                    wf_mode = "saved"
                else:
                    wf_mode = "not-saved"
        else:
            out = task.run_task(steps_t, hc, policy=policy,
                                context=t.get("context") or {}, start_at=0,
                                review=do_review, approved=approved)
        want_title = t.get("expect_title")
        want_stop = t.get("expect_stop")
        ok = True
        detail = []
        if want_stop:
            got = (out.get("stopped") or {}).get("reason")
            if got != want_stop:
                ok = False
                detail.append("stop %r != %r" % (got, want_stop))
        elif out.get("stopped"):
            ok = False
            detail.append("neocekivan stop: %r" % (out["stopped"].get("reason"),))
        if want_title:
            if not any(want_title in x for x in titles(hc)):
                ok = False
                detail.append("naslov ne sadrzi %r" % want_title)
        want_ocr = t.get("expect_ocr")
        if want_ocr and not ocr_has(hc, want_ocr):
            ok = False
            detail.append("OCR ne sadrzi %r" % want_ocr)
        want_uia = t.get("expect_uia")
        if want_uia and not uia_has(hc, want_uia):
            ok = False
            detail.append("UIA ne sadrzi %r" % want_uia)
        if wf_mode == "replayed" and out.get("diverged"):
            ok = False
            detail.append("workflow diverged: %s" % ", ".join(d["diff"] for d in out["diverged"]))
        ok = bool(ok and out.get("chain", {}).get("ok"))
        passed += 1 if ok else 0
        results.append({"id": t.get("id"), "ok": ok, "detail": detail, "workflow": wf_mode,
                        "diverged": out.get("diverged"),
                        "stopped": out.get("stopped"), "chain": out.get("chain"),
                        "steps": out.get("steps"), "receipts": out.get("receipts")})
    total = len(results)
    return {"name": spec.get("name") or "eval", "node": node, "tasks": total, "passed": passed,
            "pct": round(100.0 * passed / total, 2) if total else 0.0, "results": results}


def _direct_hc(addr: str) -> Callable[[str], Dict[str, Any]]:
    """Direktan linijski JSON protokol (bez fleet mosta) — za mjerenja i za cvorove bez v1 mape.

    Token: GAMACUA_HC_TOKEN ili ~/.gama_hc_token.
    """
    import os as _os
    import socket as _socket
    host, _, port = addr.partition(":")
    port = int(port or 7100)
    tok = _os.environ.get("GAMACUA_HC_TOKEN", "")
    if not tok:
        p = pathlib.Path.home() / ".gama_hc_token"
        tok = p.read_text().strip() if p.exists() else ""

    def _msg(cmd: str) -> Dict[str, Any]:
        """Pretvori v1 liniju u {cmd, args} koji hc2d razumije (isti posao kao v1_parse)."""
        parts = (cmd or "").strip().split()
        if not parts:
            return {"cmd": ""}
        head, rest = parts[0].lower(), parts[1:]
        if head in ("focus", "focus_win") and rest:
            return {"cmd": "focus", "args": {"title": " ".join(rest)}}
        if head == "type":
            return {"cmd": "type", "args": {"text": " ".join(rest)}}
        if head in ("key", "key_combo") and rest:
            return {"cmd": "key", "args": {"combo": " ".join(rest)}}
        if head in ("tap", "click") and len(rest) >= 2:
            return {"cmd": "click", "args": {"target": {"x": float(rest[0]), "y": float(rest[1])}}}
        return {"cmd": cmd}

    def call(cmd: str) -> Dict[str, Any]:
        payload = json.dumps(dict(_msg(cmd), tok=tok)).encode() + b"\n"
        with _socket.create_connection((host, port), timeout=10) as s:
            s.settimeout(60)
            s.sendall(payload)
            buf = b""
            while not buf.endswith(b"\n"):
                chunk = s.recv(1 << 16)
                if not chunk:
                    break
                buf += chunk
        try:
            return json.loads(buf.decode("utf-8", "replace").strip() or "{}")
        except Exception:
            return {"ok": False, "err": "necitljiv odgovor"}
    return call


def _real_hc(node: str) -> Callable[[str], Dict[str, Any]]:
    import gamacua_mcp as m
    return lambda cmd: m.hc(node, cmd)


PACKER = os.environ.get("GAMACUA_PACKER", "")


def _pack(out: Dict[str, Any], base: str) -> List[Dict[str, Any]]:
    """Spakuj receipte po zadatku u .gamab (nas paketar). Ako paketar nema, prijavi, ne glumi."""
    import json as _json
    import subprocess
    res = []
    for r in out["results"]:
        recs = r.get("receipts") or []
        if not recs:
            continue
        name = "%s_%s" % (base, str(r.get("id") or "task"))
        src = pathlib.Path(name + "_receipts.json")
        src.write_text(_json.dumps([{**x, "model_id": "hc",
                                     "verdict": "pass" if (st.get("effect") or {}).get("verified") else "ambiguous"}
                                    for x, st in zip(recs, r.get("steps") or [])], indent=1))
        if not PACKER or not pathlib.Path(PACKER).exists():
            res.append({"task": r.get("id"), "ok": False, "err": "nema paketara: " + PACKER})
            continue
        p = subprocess.run([sys.executable, PACKER, str(src), name], capture_output=True, text=True)
        res.append({"task": r.get("id"), "ok": p.returncode == 0,
                    "detail": (p.stdout or p.stderr).strip().splitlines()[-1][:160] if (p.stdout or p.stderr) else ""})
    return res


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run a task file and report pass/fail with receipts.")
    ap.add_argument("tasks")
    ap.add_argument("--node", default=None)
    ap.add_argument("--out", default="eval_result.json")
    ap.add_argument("--pack", default="", help="osnovno ime paketa; pravi .gamab po zadatku")
    ap.add_argument("--save-workflow", default="", help="prefiks; snimi svaki zadatak kao workflow")
    ap.add_argument("--workflow", default="", help="prefiks; prvi prolaz snima, sljedeci replaya i poredi")
    ap.add_argument("--direct", default="", help="host:port — zaobiđi fleet most (linijski JSON)")
    ap.add_argument("--review", action="store_true", help="svaki korak ide kroz odobrenje")
    ap.add_argument("--no-auto-approve", action="store_true",
                    help="sa --review: ne odobravaj nista (ocekuje se stop review_required)")
    args = ap.parse_args(argv)

    spec = json.loads(pathlib.Path(args.tasks).read_text())
    if args.node:
        spec["node"] = args.node
    if args.review:
        spec["review"] = True
        spec["auto_approve"] = not args.no_auto_approve
    factory = _direct_hc(args.direct) if args.direct else _real_hc
    out = run_eval(spec, (lambda node: factory) if args.direct else factory, workflow_base=args.workflow)
    pathlib.Path(args.out).write_text(json.dumps(out, indent=1, ensure_ascii=False))
    if args.pack:
        out["packed"] = _pack(out, args.pack)
    if args.save_workflow:
        import gamacua_workflow as _wf
        saved = []
        for r in out["results"]:
            if not r.get("ok"):
                continue
            name = "%s_%s.json" % (args.save_workflow, str(r.get("id") or "task"))
            steps = next((t.get("steps") for t in (spec.get("tasks") or []) if t.get("id") == r.get("id")), [])
            if not steps:
                continue
            _wf.save(name, str(r.get("id")), steps, {"steps": r.get("steps") or []})
            saved.append(name)
        out["workflows"] = saved
        for s in saved:
            print("  workflow: %s" % s)
    print("  %s: %d/%d = %.2f %%  (cvor %s)" % (out["name"], out["passed"], out["tasks"], out["pct"], out["node"]))
    for r in out["results"]:
        print("  %-14s %-5s %s" % (r["id"], "ok" if r["ok"] else "FAIL", ", ".join(r["detail"])[:90]))
    return 0 if out["passed"] == out["tasks"] else 1


if __name__ == "__main__":
    sys.exit(main())
