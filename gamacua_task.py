"""Multi-step HC task runner: korak po korak, sa dokazom po koraku.

Zasto ovaj modul: do sada je gamacua znao pojedinacne alate (observe/click_text/type/tap).
Veliki CUA agenti se razlikuju po tome sto vode zadatak: planiraju korake, provjere da li je
korak ostavio efekat, i stanu kad ne ostave — uz zapis koji se moze provjeriti.

Ovaj runner ne izmislja planer: koraci se zadaju kao lista (JSON). Ono sto nosi je:
  * svaki korak -> jedan receipt (lanac isti kao u gamacua_contracts)
  * efekat iz daemona (changed/verified/cells/why) ide u receipt (schema v2)
  * stop pravila: kucanje bez traga, high-risk klik bez vida, budžet koraka
    (taster bez traga je nedokazan efekat, ne kvar — navigacioni tasteri legitimno ne mijenjaju piksele)
  * nema skrivenog stanja: sve sto se dogodi je u izlazu

Koristenje:
    from gamacua_task import run_task
    out = run_task(steps, hc, shot_sha="...")
    out["stopped"], out["receipts"], out["steps"]
"""
from __future__ import annotations

import hashlib
import json
import time
from typing import Any, Callable, Dict, List, Optional

import gamacua_contracts as contracts
import gamacua_loop as loop
import gamacua_router as router

# Samo kucanje MORA ostaviti trag. Tasteri cesto legitimno ne mijenjaju piksele (Ctrl+Home kad si
# vec na A1, Shift, F5) — za njih je efekat dokaz, ne uslov. Mjereno na Excelu 2026-12-16.
MUST_CHANGE = ("type",)
DESTRUCTIVE = ("type", "key", "key_combo", "tap", "click_text", "click_id", "click_label", "uiact")
TAP_VERBS = ("click_text", "click_id", "click_label", "tap")
STOP_BUDGET = "max_steps"
STOP_UNVERIFIED = loop.STOP_UNVERIFIED_EFFECT


def _shot_sha(hc: Callable[..., Dict[str, Any]]) -> str:
    """Hash trenutnog ekrana; daemon ga vraca uz screenshot."""
    r = hc("screenshot") or {}
    # Windows daemon vraca "sha256", hc2d (Linux) vraca "sha" — isti podatak, razlicit kljuc.
    sha = r.get("sha256") or r.get("sha") or ""
    if len(sha) != 64 or any(ch not in "0123456789abcdef" for ch in sha.lower()):
        # fail-closed: bez snimka nema dokaza, pa se ne izmislja hash
        raise RuntimeError("screenshot nema sha256 — korak se ne moze dokazati")
    return sha


def _send(hc: Callable[..., Dict[str, Any]], step: Dict[str, Any]) -> Dict[str, Any]:
    """Prevedi korak u HC komandu. Nepoznat verb je greska, ne tihi preskok."""
    verb = (step.get("verb") or "").lower()
    if verb == "type":
        return hc("type " + str(step.get("text") or ""))
    if verb == "key":
        return hc("key " + str(step.get("combo") or ""))
    if verb == "focus":
        return hc("focus " + str(step.get("title") or ""))
    if verb == "key_combo":
        return hc("key_combo " + str(step.get("combo") or ""))
    if verb == "tap":
        return hc("tap %d %d" % (int(step["x"]), int(step["y"])))
    if verb == "click_text":
        return hc("click_text " + str(step.get("text") or ""))
    if verb == "click_id":
        eid = step.get("element_id", step.get("id", ""))
        return hc("click_id %s %s" % (eid, step.get("shot_sha") or ""))
    if verb == "click_label":
        return hc("click_text " + str(step.get("text") or ""))
    if verb == "uiact":
        return hc("uiact " + str(step.get("name") or ""))
    if verb == "wait":
        time.sleep(float(step.get("seconds") or 1))
        return {"ok": True, "waited": True}
    raise ValueError("nepoznat verb: %r" % verb)


def _effect(resp: Dict[str, Any]) -> Dict[str, Any]:
    return {k: resp.get(k) for k in ("changed", "verified", "diff", "cells", "ms", "where", "why")}


def _wait_until(hc: Callable[..., Dict[str, Any]], cond: Dict[str, Any]) -> Dict[str, Any]:
    """Cekaj uslov poslije koraka: {"text": "..."} ili {"idle": true}.

    Vraca {"ok": bool, "detail": str}. Ne izmislja uspjeh: ako uslov ne prodje, vrati false.
    """
    if not isinstance(cond, dict) or not cond:
        return {"ok": True, "detail": "nema uslova"}
    if cond.get("text"):
        r = hc("wait_text " + str(cond["text"]))
    elif cond.get("idle"):
        r = hc("wait_idle")
    else:
        return {"ok": False, "detail": "nepoznat uslov: %r" % (cond,)}
    return {"ok": bool((r or {}).get("ok")), "detail": str(r)[:200]}


def run_task(
    steps: List[Dict[str, Any]],
    hc: Callable[..., Dict[str, Any]],
    *,
    max_steps: int = 50,
    weights_digest: str = "0" * 64,
    model_id: str = "hc",
    start_at: int = 0,
    policy: Any = None,
    context: Optional[Dict[str, Any]] = None,
    review: bool = False,
    approved: Optional[List[int]] = None,
    review_cb: Optional[Callable[[Dict[str, Any], int], Any]] = None,
) -> Dict[str, Any]:
    """Izvrsi listu koraka i vrati receipts + stop razlog. Bez skrivenog stanja."""
    receipts: List[contracts.Receipt] = []
    out_steps: List[Dict[str, Any]] = []
    journal: List[Dict[str, Any]] = []
    stopped: Optional[Dict[str, Any]] = None
    head = "0" * 64   # prvi receipt: nema prethodnog, ali polje mora biti 64 hex

    for i, step in enumerate(steps):
        if i < int(start_at):
            continue
        if len(receipts) >= max_steps:
            stopped = {"reason": STOP_BUDGET, "step": i}
            break
        route_info = None
        if step.get("candidates"):
            decision = router.route({"target_spec": step.get("target_spec") or step.get("text") or "",
                                     "shot_sha256": "0" * 64, "allow_actions": True},
                                    step["candidates"])
            route_info = {"reason": decision.get("reason"), "model_id": (decision.get("chosen") or {}).get("model_id")}
            if not decision.get("ok"):
                stopped = {"reason": "ungrounded", "step": i, "detail": decision.get("detail")}
                break
            chosen = decision["chosen"]
            point = chosen.get("point") or chosen.get("bbox")
            if not point:
                stopped = {"reason": "ungrounded", "step": i, "detail": "kandidat bez tačke"}
                break
            x, y = (point if len(point) == 2 else
                    ((point[0] + point[2]) / 2.0, (point[1] + point[3]) / 2.0))
            step = dict(step, verb="tap", x=int(x), y=int(y))

        pre_sha = _shot_sha(hc)
        verb_now = str(step.get("verb") or "").lower()
        # OBSERVATION_BOUND_V1: ako je korak vezan za opservaciju (step["shot_sha"]), stanje mora biti isto.
        want_sha = str(step.get("shot_sha") or "")
        if want_sha and want_sha != pre_sha:
            stopped = {"reason": "stale_observation", "step": i,
                       "detail": {"expected": want_sha[:16], "actual": pre_sha[:16]}}
            break
        call_id = hashlib.sha256(json.dumps({
            "verb": verb_now,
            "args": {k: v for k, v in step.items() if k not in ("verb", "risk", "retry", "retry_wait_s", "until", "candidates")},
            "before_sha": pre_sha,
        }, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]

        # REVIEW_V1 / EXACT_CALL_APPROVAL_V1: odobrenje je vezano za tacan poziv (call_id) I stanje ekrana.
        # `approved` moze biti lista indeksa (stari API) ili lista call_id stringova (novi, vezani API).
        if review and verb_now in DESTRUCTIVE:
            approved_list = list(approved or [])
            if i not in approved_list and call_id not in approved_list:
                if review_cb is None:
                    stopped = {"reason": "review_required", "step": i,
                               "proposal": {"verb": verb_now,
                                            "args": {k: v for k, v in step.items() if k != "verb"},
                                            "text": step.get("text") or step.get("name") or step.get("combo"),
                                            "call_id": call_id, "before_sha": pre_sha}}
                    break
                decision = str(review_cb(step, i) or "").strip().lower()
                if decision not in ("allow", "allow_once", "yes", "true", "1"):
                    stopped = {"reason": "review_cancelled", "step": i}
                    break

        if policy is not None:
            verdict_pol = policy.check(step, context or {})
            if not verdict_pol.get("allow"):
                stopped = {"reason": "denied", "step": i, "why": verdict_pol.get("reason"),
                           "detail": verdict_pol.get("detail")}
                break

        # IN_FLIGHT_JOURNAL_V1: upisi PRIJE slanja; na timeout se ne ponavlja slijepo, nego reconcile.
        journal.append({"step": i, "verb": verb_now, "call_id": call_id, "pre_sha": pre_sha,
                        "status": "inflight"})
        attempts = 1 + max(0, int(step.get("retry") or 0))
        resp = {}
        reconciled = None
        for attempt in range(attempts):
            resp = _send(hc, step) or {}
            eff = _effect(resp)
            if str(resp.get("err") or "").lower() == "timeout":
                try:
                    fresh = _shot_sha(hc)
                except Exception:
                    fresh = ""
                if not fresh:
                    outcome = "timeout_unknown"
                elif fresh == pre_sha:
                    outcome = "timeout_not_applied"
                else:
                    outcome = "timeout_uncertain"
                reconciled = {"outcome": outcome, "pre_sha": pre_sha[:16], "fresh_sha": fresh[:16]}
                journal[-1]["status"] = outcome
                break
            if eff.get("verified") or not step.get("retry"):
                break
            time.sleep(float(step.get("retry_wait_s") or 0.4))
        if reconciled is not None:
            # NOCA control: reconciliation instead of replay — nikad automatski ponovni send.
            stopped = {"reason": "reconcile_required", "step": i, "detail": reconciled}
            break
        ok = bool(resp.get("ok")) or eff.get("why") in ("no_visual_change", "no_visible_effect")

        if not ok:
            journal[-1]["status"] = "refused"
            stopped = {"reason": "act_refused", "step": i, "err": str(resp.get("err"))[:120]}
            break
        journal[-1]["status"] = "done"

        post_sha = _shot_sha(hc)
        action = contracts.Action(kind="uia", payload={"verb": step.get("verb"),
                                                      "args": {k: v for k, v in step.items() if k != "verb"}},
                                  pre_state={"shot_sha": pre_sha})
        observation = contracts.Observation(post_shot_sha256=post_sha, ocr_text="",
                                            a11y_digest=None, app_state={"step": i})
        if eff.get("verified"):
            _state = "pass"           # ekran je potvrdio efekat
        elif eff.get("changed") is None:
            _state = "no_state"       # ekran se nije mogao stabilizovati
        else:
            _state = "ambiguous"      # akcija poslana, efekat nije dokazan
        verdict = contracts.Verdict(state=_state, signals={"changed": eff.get("changed")})
        payload = contracts.receipt_payload(action, observation, verdict, model_id, weights_digest, effect=eff)
        rec = contracts.chain(head, payload, len(receipts))
        receipts.append(rec)
        head = rec.hash
        rec_step = {"step": i, "verb": step.get("verb"), "effect": contracts.normalize_effect(eff),
                    "seq": rec.seq}
        if route_info:
            rec_step["route"] = route_info
        out_steps.append(rec_step)

        if step.get("until"):
            w = _wait_until(hc, step["until"])
            out_steps[-1]["until"] = w
            if not w["ok"]:
                stopped = {"reason": "condition_not_met", "step": i, "detail": w["detail"]}
                break

        verb = (step.get("verb") or "").lower()
        if verb in MUST_CHANGE and eff.get("changed") is False:
            stopped = {"reason": STOP_UNVERIFIED, "step": i, "why": eff.get("why")}
            break
        if verb in TAP_VERBS and step.get("risk") == "high" and not eff.get("verified"):
            stopped = {"reason": STOP_UNVERIFIED, "step": i, "why": eff.get("why")}
            break

    chain = contracts.verify_chain(receipts)
    next_index = (out_steps[-1]["step"] + 1) if out_steps else int(start_at)
    return {
        "ok": bool(chain["ok"] and stopped is None),
        "checkpoint": {"next_step": next_index, "done": stopped is None and next_index >= len(steps)},
        "steps": out_steps,
        "receipts": [r.as_dict() for r in receipts],
        "chain": {"ok": bool(chain["ok"]), "count": int(chain["count"]), "head": chain["head"]},
        "journal": journal,
        "stopped": stopped,
    }
