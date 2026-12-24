"""Snimi prolaz kao workflow i ponovi ga uz provjeru da se efekti ne razlikuju.

Zasto: "isti posao svaki dan" je ono sto kupac trazi (kao sto konkurencija zove "save a workflow").
Ali snimljen workflow koji se poslije izvrsi bez provjere je isti problem kao agent koji kaze "done":
ako se ekran promijeni, tiho pogriješi. Zato workflow nosi OCEKIVANE efekte po koraku i replay pada
ako se efekti razlikuju.

Format (JSON, jedan fajl):
    {"name": ..., "saved_at": ..., "steps": [...], "effects": [{changed, verified, cells, why}],
     "sha256": "<hash preko steps+effects>"}

Nema mreze, nema tajni, nema vremena u hashu (saved_at je samo informacija, ne ulazi u hash).
"""
from __future__ import annotations

import hashlib
import json
import pathlib
import time
from typing import Any, Callable, Dict, List, Optional

import gamacua_task as task

EFFECT_KEYS = ("changed", "verified", "why")


def _digest(steps: List[Dict[str, Any]], effects: List[Dict[str, Any]]) -> str:
    """Hash preko koraka i ocekivanih efekata; saved_at namjerno ne ulazi."""
    body = json.dumps({"steps": steps, "effects": effects}, sort_keys=True,
                      separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def save(path: str | pathlib.Path, name: str, steps: List[Dict[str, Any]],
         run_result: Dict[str, Any]) -> Dict[str, Any]:
    """Snimi workflow iz rezultata run_task. Cuva samo ono sto se moze ponoviti i provjeriti."""
    effects = []
    for st in run_result.get("steps") or []:
        eff = st.get("effect") or {}
        effects.append({k: eff.get(k) for k in EFFECT_KEYS})
    if not steps:
        raise ValueError("workflow bez koraka se ne snima")
    doc = {"name": name, "saved_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
           "steps": steps, "effects": effects, "sha256": _digest(steps, effects)}
    p = pathlib.Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(doc, indent=1, ensure_ascii=False))
    return doc


def load(path: str | pathlib.Path) -> Dict[str, Any]:
    """Ucitaj i provjeri integritet. Nepoklapanje hasha = odbij, ne 'popravi' tiho."""
    doc = json.loads(pathlib.Path(path).read_text())
    for key in ("name", "steps", "effects", "sha256"):
        if key not in doc:
            raise ValueError("workflow nema polje %r" % key)
    want = _digest(doc["steps"], doc["effects"])
    if want != doc["sha256"]:
        raise ValueError("workflow je izmijenjen (hash se ne slaze)")
    if len(doc["steps"]) != len(doc["effects"]):
        raise ValueError("broj koraka i broj efekata se ne slazu")
    return doc


def compare(expected: Dict[str, Any], actual: Dict[str, Any]) -> Optional[str]:
    """Vrati opis razlike ili None ako se efekat poklapa u onome sto je provjerljivo."""
    for key in EFFECT_KEYS:
        e, a = expected.get(key), actual.get(key)
        if e is None and a is None:
            continue
        if key == "verified":
            if bool(e) != bool(a):
                return "verified %r != %r" % (e, a)
        elif e != a:
            return "%s %r != %r" % (key, e, a)
    return None


def replay(path: str | pathlib.Path, hc: Callable[..., Dict[str, Any]],
           run: Callable[..., Dict[str, Any]] = task.run_task) -> Dict[str, Any]:
    """Ponovi workflow i uporedi efekte. `ok` je False ako se bilo koji korak razlikuje."""
    doc = load(path)
    result = run(doc["steps"], hc)
    diverged = []
    for i, (exp, st) in enumerate(zip(doc["effects"], result.get("steps") or [])):
        diff = compare(exp, st.get("effect") or {})
        if diff:
            diverged.append({"step": i, "diff": diff})
    stopped = result.get("stopped")
    ok = not diverged and stopped is None and bool(result.get("chain", {}).get("ok"))
    return {"ok": ok, "name": doc.get("name"), "steps": len(doc["steps"]),
            "diverged": diverged, "stopped": stopped, "chain": result.get("chain"),
            "receipts": result.get("receipts")}


def _cli(argv: List[str]) -> int:
    """python3 gamacua_workflow.py replay <fajl> --node <cvor> [--direct host:port]"""
    import argparse
    import sys

    ap = argparse.ArgumentParser(description="Replay a saved workflow and compare effects.")
    ap.add_argument("cmd", choices=["replay", "show"])
    ap.add_argument("file")
    ap.add_argument("--node", default="local")
    ap.add_argument("--direct", default="")
    args = ap.parse_args(argv)

    if args.cmd == "show":
        doc = load(args.file)
        print("  %s · koraka %d · sha %s" % (doc.get("name"), len(doc["steps"]), doc["sha256"][:16]))
        for i, (st, eff) in enumerate(zip(doc["steps"], doc["effects"])):
            print("   %2d %-10s %s → changed=%s verified=%s" % (
                i, st.get("verb"), st.get("text") or st.get("name") or st.get("combo") or "",
                eff.get("changed"), eff.get("verified")))
        return 0

    if args.direct:
        import gamacua_eval as ev
        hc = ev._direct_hc(args.direct)
    else:
        import gamacua_mcp as m
        hc = lambda cmd: m.hc(args.node, cmd)
    out = replay(args.file, hc)
    print("  replay: %s | koraka %d | lanac %s" % (
        "ok" if out["ok"] else "ODSTUPANJE", out["steps"], (out.get("chain") or {}).get("ok")))
    for d in out["diverged"]:
        print("   korak %d: %s" % (d["step"], d["diff"]))
    if out.get("stopped"):
        print("   stop: %s" % (out["stopped"],))
    return 0 if out["ok"] else 1


if __name__ == "__main__":
    import sys
    sys.exit(_cli(sys.argv[1:]))
