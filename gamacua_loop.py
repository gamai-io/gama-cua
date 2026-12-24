"""The multi-step CUA loop: plan -> ground -> route -> act -> verify -> receipt.

Implements the loop in section 1 of GAMA_CUA_MAX_DESIGN_2026-12-16.md:

        task -> PLANNER -> PlanStep[] -> ROUTER -> GroundResult -> EXECUTOR
             -> OBSERVATION -> VERIFIER -> RECEIPT WRITER -> chain

Invariants (all enforced here, not by the caller):

* **One executed action = exactly one receipt.** A receipt is appended *after*
  ``act`` returned ``ok=True`` and after ``verify`` produced a ``Verdict``; the
  hash covers action + pre/post shot hashes + model ids + verdict signals
  (``contracts.receipt_payload``). Nothing is invented for a step that never
  acted.
* **A refused step gets no receipt.** Ungrounded (router produced no trusted
  candidate) and captcha-refused steps are counted in ``counters`` and named in
  ``stopped``, and they leave ``receipts`` untouched. So the audit relation

      len(receipts) == counters["acts"] == len(steps)

  holds on every return path, and it is what proves "no unreceipted input".
* **No I/O.** Every dep is injected; this module reads no clock other than
  ``time.monotonic`` for the ``max_seconds`` budget, prints nothing, writes no
  files. Same deps + same script => same receipts (hashes included).

Injected deps (``deps`` dict, all callables):

    observe() -> Observation                    fresh state, before any act
    plan(observation, history) -> [PlanStep]     [] means "done"
    ground(step, observation) -> [dict]          candidates for the router
    act(step, ground_result) -> (ok, Observation)  ground_result = router decision
    verify(step, observation) -> Verdict

``ground`` returns router candidates; the decision dict handed to ``act`` is the
verbatim output of ``cua_router.route`` (so ``decision["chosen"]`` is the
element the action is aimed at, ``decision["reason"]`` says which rung won).

Stop rules and the reason codes they report in ``stopped["reason"]``:

    "max_steps"           budgets: executed actions reached the step limit
    "max_seconds"         budgets: wall clock (time.monotonic) exceeded
    "stuck"               same (verb, target_spec) twice in a row, no failed
                          verdict in between to justify the retry
    "unverified_effect"   input was sent, but the executor's own screen evidence says
                          nothing changed (typing) or an unverified click on a
                          high-risk step -- the receipt stays, the run stops
    "captcha_refused"     observation text carries a captcha / "verify you are
                          human" marker: stop, hand off, send no input
    "verification_failed" the verifier said "fail" twice for one step signature
    "ungrounded"          router found no trusted candidate, and the single
                          allowed re-plan did not fix it
    "act_refused"         executor declined before input (ok=False) -- abort,
                          because a non-OK executor state must not be retried
                          blindly

A failed verdict is retried once for the same step (that retry is what
distinguishes "verification_failed" from "stuck"); a pass resets the counter.
Exceptions raised by a dep propagate -- no fake success is manufactured.

Stdlib only, plus ``contracts`` (same directory) and ``cua_router``
(``gamacua_router``): every struct and every hash comes from there.
"""

from __future__ import annotations

import hashlib
import sys
import time
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

from gamacua_contracts import (
    GENESIS_HASH,
    Action,
    Observation,
    PlanStep,
    Receipt,
    Verdict,
    chain,
    receipt_payload,
    verify_chain,
    normalize_effect,
)

__all__ = [
    "run",
    "DEFAULT_MAX_STEPS",
    "DEFAULT_MAX_SECONDS",
    "MAX_REPLANS",
    "FAIL_LIMIT",
    "CAPTCHA_MARKERS",
    "STOP_BUDGET_STEPS",
    "STOP_BUDGET_SECONDS",
    "STOP_STUCK",
    "STOP_CAPTCHA",
    "STOP_VERIFY",
    "STOP_UNGROUNDED",
    "STOP_ACT_REFUSED",
    "STOP_UNCONFIRMED",
]

def _import_router():
    """Import the bundled deterministic router (``gamacua_router``); no host paths."""
    try:
        import gamacua_router as _r  # type: ignore[import-not-found]

        return _r
    except ImportError:
        import cua_router as _r  # type: ignore[import-not-found]

        return _r


cua_router = _import_router()

#: Default budgets (design section 1: bounded loop, never unbounded).
DEFAULT_MAX_STEPS = 40
DEFAULT_MAX_SECONDS = 300.0

#: The design allows exactly one re-plan per UNGROUNDED event (section 1 table).
MAX_REPLANS = 1

#: "fail" this many times for one step signature -> verification_failed.
FAIL_LIMIT = 2

#: Case-insensitive markers that mean "hand off, never solve".
CAPTCHA_MARKERS: Tuple[str, ...] = ("captcha", "verify you are human")

STOP_BUDGET_STEPS = "max_steps"
STOP_BUDGET_SECONDS = "max_seconds"
STOP_STUCK = "stuck"
STOP_CAPTCHA = "captcha_refused"
STOP_VERIFY = "verification_failed"
STOP_UNGROUNDED = "ungrounded"
STOP_ACT_REFUSED = "act_refused"
STOP_UNVERIFIED_EFFECT = "unverified_effect"
STOP_UNCONFIRMED = "unconfirmed"

MODEL_TIERS = frozenset({"gama8b", "gama27b", "som"})

_DEP_KEYS = ("observe", "plan", "ground", "act", "verify")
_ACTION_KINDS = frozenset({"uia", "cdp", "coord"})
_KIND_BY_MODEL = {"a11y": "uia", "uia": "uia", "cdp": "cdp", "dom": "cdp"}

#: Namespaced marker for "this dep did not tell us the weights digest".
#: It can never collide with a real digest, so a receipt carrying it is
#: distinguishable from one that cites real weights.
_WEIGHTS_UNKNOWN_PREFIX = b"gama-cua/weights-unknown/v1\x00"


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------


def _num(value: Any, default: float = 0.0) -> float:
    """Safe float for a candidate's conf/margin (None/str -> default)."""
    if isinstance(value, bool):
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _is_sha256(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(c in "0123456789abcdef" for c in value)
    )


def _weights_digest(model_id: str, source: Any) -> str:
    """Resolve the grounder weights digest for the receipt payload.

    ``source`` is ``deps["weights_digest"]``: a 64-hex str, a mapping
    model_id -> digest, or a callable model_id -> digest. Anything else (or a
    miss) yields the namespaced marker, so the receipt says "digest unknown"
    instead of pretending to know the weights.
    """
    candidate: Any = None
    if isinstance(source, str):
        candidate = source
    elif isinstance(source, Mapping):
        candidate = source.get(model_id)
    elif callable(source):
        candidate = source(model_id)
    if _is_sha256(candidate):
        return candidate
    return hashlib.sha256(_WEIGHTS_UNKNOWN_PREFIX + model_id.encode("utf-8")).hexdigest()


def _model_id(decision: Mapping[str, Any]) -> str:
    chosen = decision.get("chosen") if isinstance(decision, Mapping) else None
    if isinstance(chosen, Mapping):
        mid = chosen.get("model_id")
        if isinstance(mid, str) and mid:
            return mid
    return "unknown"


def _action_kind(chosen: Mapping[str, Any]) -> str:
    extra = chosen.get("extra")
    if isinstance(extra, Mapping):
        kind = extra.get("action_kind")
        if kind in _ACTION_KINDS:
            return kind
    return _KIND_BY_MODEL.get(str(chosen.get("model_id", "")).lower(), "coord")


def _build_action(step: PlanStep, decision: Mapping[str, Any], pre_obs: Observation) -> Action:
    """Turn (step, router decision) into the Action the receipt hashes."""
    chosen = decision.get("chosen")
    if not isinstance(chosen, Mapping):
        raise TypeError("router decision without a 'chosen' candidate")
    bbox = chosen.get("bbox")
    point = chosen.get("point")
    payload: Dict[str, Any] = {
        "step_id": step.id,
        "verb": step.verb,
        "target_spec": step.target_spec,
        "expect": step.expect,
        "risk": step.risk,
        "route": {"reason": decision.get("reason"), "model_id": _model_id(decision)},
        "bbox": list(bbox) if isinstance(bbox, (list, tuple)) else [],
        "point": list(point) if isinstance(point, (list, tuple)) else [],
        "conf": _num(chosen.get("conf")),
        "margin": _num(chosen.get("margin")),
    }
    pre_state: Dict[str, Any] = {
        "shot_sha": pre_obs.post_shot_sha256,
        "step_id": step.id,
    }
    return Action(kind=_action_kind(chosen), payload=payload, pre_state=pre_state)


def _observation_text(observation: Observation) -> str:
    """Lowercased OCR text plus every str value in app_state (sorted keys)."""
    parts: List[str] = [observation.ocr_text or ""]
    state = observation.app_state or {}
    for key in sorted(state):
        value = state[key]
        if isinstance(value, str):
            parts.append(value)
    return " ".join(parts).lower()


def _has_captcha(observation: Observation) -> bool:
    text = _observation_text(observation)
    return any(marker in text for marker in CAPTCHA_MARKERS)


def _validate_deps(deps: Any) -> None:
    if not isinstance(deps, Mapping):
        raise TypeError("deps must be a mapping of injected callables")
    missing = [key for key in _DEP_KEYS if not callable(deps.get(key))]
    if missing:
        raise ValueError("deps is missing callables: " + ", ".join(missing))


def _limits(budget: Optional[Mapping[str, Any]]) -> Tuple[int, float]:
    if budget is None:
        return DEFAULT_MAX_STEPS, DEFAULT_MAX_SECONDS
    if not isinstance(budget, Mapping):
        raise TypeError("budget must be a mapping or None")
    steps = budget.get("max_steps", DEFAULT_MAX_STEPS)
    seconds = budget.get("max_seconds", DEFAULT_MAX_SECONDS)
    if not isinstance(steps, int) or isinstance(steps, bool) or steps < 0:
        raise ValueError("budget['max_steps'] must be a non-negative int")
    if not isinstance(seconds, (int, float)) or isinstance(seconds, bool) or seconds < 0:
        raise ValueError("budget['max_seconds'] must be a non-negative number")
    return int(steps), float(seconds)


def _as_steps(planned: Any) -> List[PlanStep]:
    if not isinstance(planned, (list, tuple)):
        raise TypeError("plan() must return a list of PlanStep")
    out: List[PlanStep] = []
    for i, step in enumerate(planned):
        if not isinstance(step, PlanStep):
            raise TypeError(f"plan() item {i} is not a PlanStep")
        out.append(step)
    return out


def _signature(step: PlanStep) -> Tuple[str, str]:
    return (step.verb, step.target_spec)


# --------------------------------------------------------------------------
# The loop
# --------------------------------------------------------------------------


def run(task: str, deps: dict, budget: Optional[dict] = None) -> dict:
    """Run the grounded loop for ``task`` and return its audited outcome.

    ``deps`` carries the five injected stages (see the module docstring);
    ``deps["weights_digest"]`` optionally supplies the grounder weights digest
    (str, mapping model_id -> digest, or callable). ``budget`` may carry
    ``max_steps`` (default 40) and ``max_seconds`` (default 300).

    Returns exactly::

        {
          "ok": bool,                  # finished cleanly AND chain verified
          "steps": [ {id, verb, target_spec, expect, risk, verdict,
                      seq, model_id, route_reason}, ... ],
          "receipts": [Receipt, ...],  # one per executed action, in order
          "chain": {"ok": bool, "count": int, "head": str|None},
          "stopped": {"reason": str, "step_id": int|None} | None,
          "elapsed_s": float,
          "counters": {"ungrounded": int, "replans": int, "acts": int,
                       "refused": int, "receipts": int},
        }

    ``ok`` is False whenever the loop stopped on a rule (including "stuck" and
    a budget cut-off): a partial run is never reported as success. ``steps``
    has one record per receipt (``len(steps) == len(receipts) ==
    counters["acts"]``); ``counters["refused"]`` counts every step that was
    refused before acting (ungrounded, captcha, executor refusal), i.e. exactly
    the steps that have no receipt.
    """
    _validate_deps(deps)
    if not isinstance(task, str):
        raise TypeError("task must be a str")
    max_steps, max_seconds = _limits(budget)
    observe: Callable[[], Observation] = deps["observe"]
    plan: Callable[..., Any] = deps["plan"]
    ground: Callable[..., Any] = deps["ground"]
    act: Callable[..., Any] = deps["act"]
    verify: Callable[..., Any] = deps["verify"]

    started = time.monotonic()
    counters: Dict[str, int] = {
        "ungrounded": 0,
        "replans": 0,
        "acts": 0,
        "refused": 0,
        "receipts": 0,
    }
    receipts: List[Receipt] = []
    step_records: List[Dict[str, Any]] = []
    history: List[Dict[str, Any]] = []
    stopped: Optional[Dict[str, Any]] = None
    head = GENESIS_HASH

    replans_left = MAX_REPLANS
    prev_sig: Optional[Tuple[str, str]] = None
    prev_failed = False
    fail_counts: Dict[Tuple[str, str], int] = {}
    attempts: Dict[Tuple[str, str], int] = {}

    observation = observe()
    if not isinstance(observation, Observation):
        raise TypeError("observe() must return an Observation")
    queue = _as_steps(plan(observation, list(history)))

    while True:
        if not queue:
            break  # planner said "done": clean finish, stopped stays None

        step = queue[0]

        # --- budgets, checked before any work on the next step -------------
        if time.monotonic() - started > max_seconds:
            stopped = {"reason": STOP_BUDGET_SECONDS, "step_id": step.id}
            break
        if counters["acts"] >= max_steps:
            stopped = {"reason": STOP_BUDGET_STEPS, "step_id": step.id}
            break

        sig = _signature(step)

        # --- captcha: hand off before ground/act, no input, no receipt -----
        if _has_captcha(observation):
            counters["refused"] += 1
            stopped = {"reason": STOP_CAPTCHA, "step_id": step.id}
            break

        # --- stuck: identical step again without a failed verdict to retry -
        if sig == prev_sig and not prev_failed:
            counters["refused"] += 1
            stopped = {"reason": STOP_STUCK, "step_id": step.id}
            break

        # --- ground + deterministic routing -------------------------------
        candidates = ground(step, observation)
        request = {
            "target_spec": step.target_spec,
            "shot_sha256": observation.post_shot_sha256,
            "a11y_digest": observation.a11y_digest,
            "prior_attempts": attempts.get(sig, 0),
            "allow_actions": True,
        }
        decision = cua_router.route(request, list(candidates or []))
        if not isinstance(decision, Mapping) or "ok" not in decision:
            raise TypeError("cua_router.route did not return a decision dict")

        if not decision.get("ok"):
            counters["ungrounded"] += 1
            counters["refused"] += 1  # refused step: counted, never receipted
            exhausted = replans_left <= 0
            history.append(
                {
                    "event": "ungrounded",
                    "step_id": step.id,
                    "verb": step.verb,
                    "target_spec": step.target_spec,
                    "reason": decision.get("reason"),
                    "replanned": not exhausted,
                }
            )
            if exhausted:
                stopped = {"reason": STOP_UNGROUNDED, "step_id": step.id}
                break
            replans_left -= 1
            counters["replans"] += 1
            observation = observe()
            if not isinstance(observation, Observation):
                raise TypeError("observe() must return an Observation")
            queue = _as_steps(plan(observation, list(history)))
            # a fresh plan is a fresh attempt: the old adjacency no longer
            # says anything about the new sequence.
            prev_sig = None
            prev_failed = False
            fail_counts.clear()
            continue

        queue.pop(0)
        attempts[sig] = attempts.get(sig, 0) + 1

        # --- execute ------------------------------------------------------
        # --- confirm: drugi pogled na izabrani komad, prije ijednog efekta ---
        # Confirm se traži samo kad je odluku donio MODEL. Deterministički slojevi
        # (descriptor, cache, a11y unique, OCR exact) su već provjereni po konstrukciji;
        # tražiti drugi pogled od modela za njih bilo bi plaćanje za potvrdu sopstvene računice.
        confirm_hook = deps.get("confirm")
        decided_by_model = _model_id(decision) in MODEL_TIERS
        if callable(confirm_hook) and decided_by_model:
            verdict_confirm = confirm_hook(step, decision)
            accepted = bool((verdict_confirm or {}).get("accept")) if isinstance(verdict_confirm, Mapping) \
                else bool(verdict_confirm)
            if not accepted:
                counters["refused"] += 1
                history.append({
                    "event": "unconfirmed",
                    "step_id": step.id,
                    "verb": step.verb,
                    "target_spec": step.target_spec,
                    "confirm": verdict_confirm if isinstance(verdict_confirm, Mapping) else None,
                })
                stopped = {"reason": STOP_UNCONFIRMED, "step_id": step.id}
                break

        pre_obs = observation
        acted = act(step, decision)
        if not isinstance(acted, (tuple, list)) or len(acted) < 2:
            raise TypeError("act() must return (ok, Observation[, effect])")
        ok, post_obs = acted[0], acted[1]
        effect = acted[2] if len(acted) > 2 else None
        if not isinstance(post_obs, Observation):
            raise TypeError("act() must return (bool, Observation)")
        if not ok:
            counters["refused"] += 1
            history.append(
                {
                    "event": "act_refused",
                    "step_id": step.id,
                    "verb": step.verb,
                    "target_spec": step.target_spec,
                }
            )
            stopped = {"reason": STOP_ACT_REFUSED, "step_id": step.id}
            break
        counters["acts"] += 1

        # --- verify + receipt (the action happened: it gets a receipt) -----
        verdict = verify(step, post_obs)
        if not isinstance(verdict, Verdict):
            raise TypeError("verify() must return a Verdict")
        model_id = _model_id(decision)
        action = _build_action(step, decision, pre_obs)
        hashed = receipt_payload(
            action,
            post_obs,
            verdict,
            model_id,
            _weights_digest(model_id, deps.get("weights_digest")),
            effect=effect,
        )
        receipt = chain(head, hashed, len(receipts))
        receipts.append(receipt)
        head = receipt.hash

        step_records.append(
            {
                "id": step.id,
                "verb": step.verb,
                "target_spec": step.target_spec,
                "expect": step.expect,
                "risk": step.risk,
                "verdict": verdict.state,
                "seq": receipt.seq,
                "model_id": model_id,
                "route_reason": decision.get("reason"),
                **({"effect": normalize_effect(effect)} if effect is not None else {}),
            }
        )
        history.append(
            {
                "event": "act",
                "step_id": step.id,
                "verb": step.verb,
                "target_spec": step.target_spec,
                "verdict": verdict.state,
                "seq": receipt.seq,
            }
        )

        # --- effect evidence: input sent but the screen says nothing happened --
        # Ispred fail-grane: ako kucanje nije ostavilo trag, ponavljanje istog unosa u
        # isto polje nema smisla, a "verification_failed" bi sakrio pravi razlog.
        eff = normalize_effect(effect)
        if eff is not None:
            must_change = step.verb in ("type",)   # samo kucanje mora ostaviti trag; tasteri su dokaz (vidi gamacua_task)
            no_trace = must_change and eff["changed"] is False
            unseen = step.risk == "high" and not eff["verified"]
            if no_trace or unseen:
                if must_change:
                    fail_counts.pop(sig, None)
                stopped = {"reason": STOP_UNVERIFIED_EFFECT, "step_id": step.id}
                break

        prev_sig = sig
        prev_failed = verdict.state == "fail"
        observation = post_obs

        # --- failed verdict: one retry, then verification_failed -----------
        if verdict.state == "fail":
            fail_counts[sig] = fail_counts.get(sig, 0) + 1
            if fail_counts[sig] >= FAIL_LIMIT:
                stopped = {"reason": STOP_VERIFY, "step_id": step.id}
                break
            queue.insert(0, step)  # retry on the fresh post-action state
            continue
        fail_counts.pop(sig, None)  # a pass clears the retry allowance

        # --- an executed action that revealed a captcha: receipt kept ------
        if _has_captcha(post_obs):
            stopped = {"reason": STOP_CAPTCHA, "step_id": step.id}
            break


    chain_info = verify_chain(receipts)
    chain_out = {
        "ok": bool(chain_info["ok"]),
        "count": int(chain_info["count"]),
        "head": chain_info["head"],
    }
    counters["receipts"] = len(receipts)

    return {
        "ok": bool(chain_out["ok"] and stopped is None),
        "steps": step_records,
        "receipts": receipts,
        "chain": chain_out,
        "stopped": stopped,
        "elapsed_s": float(time.monotonic() - started),
        "counters": counters,
    }
