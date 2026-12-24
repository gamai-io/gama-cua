"""gamacua_evidence.py — evidence-gated completion (offline, stdlib only).

NOCA-style control: a model's claim "done" is not evidence. A task is complete only when every
requirement of the plan cites at least one observation recorded during the run (screenshot sha,
OCR/UIA readback, command output) and no action has an unresolved outcome.

    obs = {"id": "obs-1", "sha": "…64hex…", "kind": "screenshot|ocr|uia|command", "detail": "…"}
    req = {"id": "r1", "description": "invoice saved", "cites": ["obs-1"]}

Pure function: no daemon, no token, no network, no clock. Deterministic output.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List


def canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _sha_ok(v: Any) -> bool:
    """A citation must carry a non-empty digest-like string (>= 8 hex chars or a sha-prefixed value)."""
    if not isinstance(v, str):
        return False
    s = v.strip().lower()
    if len(s) < 8:
        return False
    return all(ch in "0123456789abcdef" for ch in s[:min(len(s), 64)])


def _valid_obs(o: Any) -> bool:
    return (isinstance(o, dict) and isinstance(o.get("id"), str) and bool(o["id"].strip())
            and _sha_ok(o.get("sha")))


def gate(requirements: Any, observations: Any, unresolved: int = 0) -> Dict[str, Any]:
    """Decide whether a task is complete.

    Returns {"ok": True, "complete": bool, "missing": [...], "invalid_citations": [...],
             "unresolved": int, "requirements": n, "observations": n, "ledger_sha256": hex}
    or {"ok": False, "err": ...} on malformed input (fail closed: complete is never True then).
    """
    if not isinstance(requirements, list):
        return {"ok": False, "complete": False, "err": "requirements must be a list"}
    if not isinstance(observations, list):
        return {"ok": False, "complete": False, "err": "observations must be a list"}
    try:
        unresolved = int(unresolved)
    except Exception:
        return {"ok": False, "complete": False, "err": "unresolved must be an integer"}
    if unresolved < 0:
        return {"ok": False, "complete": False, "err": "unresolved must be >= 0"}
    if not requirements:
        return {"ok": False, "complete": False, "err": "no requirements: nothing to gate"}

    obs_by_id: Dict[str, Dict[str, Any]] = {}
    dropped_obs: List[Dict[str, Any]] = []
    for o in observations:
        if not _valid_obs(o):
            dropped_obs.append({"id": (o.get("id") if isinstance(o, dict) else None), "why": "invalid observation (id/sha)"})
            continue
        if o["id"] in obs_by_id:
            dropped_obs.append({"id": o["id"], "why": "duplicate observation id"})
            continue
        obs_by_id[o["id"]] = o

    missing: List[Dict[str, Any]] = []
    invalid: List[Dict[str, Any]] = []
    seen_req: Dict[str, int] = {}
    for idx, r in enumerate(requirements):
        if not isinstance(r, dict) or not isinstance(r.get("id"), str) or not r["id"].strip():
            missing.append({"index": idx, "id": None, "why": "requirement without id"})
            continue
        rid = r["id"]
        seen_req[rid] = seen_req.get(rid, 0) + 1
        cites = r.get("cites")
        if not isinstance(cites, list) or not cites:
            missing.append({"id": rid, "why": "no citations"})
            continue
        good = 0
        for c in cites:
            if not isinstance(c, str) or c not in obs_by_id:
                invalid.append({"requirement": rid, "obs_id": c, "why": "observation not recorded"})
                continue
            good += 1
        if good == 0:
            missing.append({"id": rid, "why": "no valid citation"})

    for rid, n in sorted(seen_req.items()):
        if n > 1:
            invalid.append({"requirement": rid, "obs_id": None, "why": "duplicate requirement id"})

    complete = (not missing) and (not invalid) and unresolved == 0 and all(n == 1 for n in seen_req.values())
    ledger = {"requirements": requirements, "observations": sorted(obs_by_id.values(), key=lambda o: o["id"]),
              "unresolved": unresolved}
    return {
        "ok": True,
        "complete": bool(complete),
        "missing": missing,
        "invalid_citations": invalid,
        "dropped_observations": dropped_obs,
        "unresolved": unresolved,
        "requirements": len(seen_req),
        "observations": len(obs_by_id),
        "ledger_sha256": hashlib.sha256(canonical(ledger)).hexdigest(),
    }
