"""Cross-stage data contracts for the GAMA CUA loop, and the receipt chain.

Implements section 1 of GAMA_CUA_MAX_DESIGN_2026-12-16.md:

    task -> PLANNER -> PlanStep[] -> ROUTER -> GroundResult -> EXECUTOR -> Action
         -> VERIFIER -> Verdict -> RECEIPT WRITER -> chain -> .gamab -> verify

Only the structs in this module cross a stage boundary; no free text crosses.

Chain formula (design, section 1):

    h_n = sha256(prev_hash || payload_hash || seq)

The `||` concatenation is, by explicit decision here, a single 0x00 byte
between components (CHAIN_SEP), on the raw bytes of the hex strings:

    h = sha256(prev_hash.encode() + b"\\x00"
               + payload_hash.encode() + b"\\x00"
               + str(seq).encode()).hexdigest()

A 0x00 byte cannot occur inside hex or a decimal integer, so the encoding is
unambiguous; any other separator would need its own framing argument.

Stdlib only.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence

__all__ = [
    "CHAIN_SEP",
    "GENESIS_HASH",
    "RECEIPT_SCHEMA",
    "EFFECT_SCHEMA",
    "normalize_effect",
    "PlanStep",
    "GroundRequest",
    "GroundResult",
    "Action",
    "Observation",
    "Verdict",
    "Receipt",
    "canonical",
    "payload_hash",
    "chain",
    "verify_chain",
    "receipt_payload",
]

#: Separator between the three chain components. Documented above.
CHAIN_SEP: bytes = b"\x00"

#: prev_hash of the first receipt in a chain.
GENESIS_HASH: str = "0" * 64

#: Version tag carried inside the hashed payload.
RECEIPT_SCHEMA: str = "gama-cua-receipt/v1"
# Efekat akcije ide u payload samo kad postoji; tada se schema podize na v2,
# pa stari receipti (bez efekta) zadrzavaju isti hash i istu schema oznaku.
EFFECT_SCHEMA: str = "gama-cua-receipt/v2"

PLAN_VERBS = frozenset({"click", "type", "key", "open", "wait", "read"})
RISK_LEVELS = frozenset({"low", "medium", "high"})
ACTION_KINDS = frozenset({"uia", "cdp", "coord"})
VERDICT_STATES = frozenset({"pass", "fail", "ambiguous", "no_state"})


# --------------------------------------------------------------------------
# Stage structs
# --------------------------------------------------------------------------


@dataclass
class PlanStep:
    """Planner output. `expect` must be verifier-evaluable (design section 1)."""

    id: int
    verb: str
    target_spec: str
    expect: str
    risk: str

    def __post_init__(self) -> None:
        if not isinstance(self.id, int) or isinstance(self.id, bool):
            raise TypeError("PlanStep.id must be int")
        if self.verb not in PLAN_VERBS:
            raise ValueError(f"PlanStep.verb {self.verb!r} not in {sorted(PLAN_VERBS)}")
        if self.risk not in RISK_LEVELS:
            raise ValueError(f"PlanStep.risk {self.risk!r} not in {sorted(RISK_LEVELS)}")
        for name in ("target_spec", "expect"):
            if not isinstance(getattr(self, name), str):
                raise TypeError(f"PlanStep.{name} must be str")
        if not self.expect.strip():
            raise ValueError("PlanStep.expect must be non-empty (rejected at plan time)")


@dataclass
class GroundRequest:
    """Router input: hash of the shot, never the pixels."""

    shot_sha256: str
    target_spec: str
    viewport: Sequence[int]  # [w, h]
    a11y_digest: Optional[str]
    prior_attempts: int

    def __post_init__(self) -> None:
        _require_sha256("GroundRequest.shot_sha256", self.shot_sha256)
        if len(self.viewport) != 2:
            raise ValueError("GroundRequest.viewport must be [w, h]")
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in self.viewport):
            raise TypeError("GroundRequest.viewport entries must be int")
        if self.a11y_digest is not None:
            _require_sha256("GroundRequest.a11y_digest", self.a11y_digest)
        if not isinstance(self.prior_attempts, int) or self.prior_attempts < 0:
            raise ValueError("GroundRequest.prior_attempts must be a non-negative int")


@dataclass
class GroundResult:
    """Router output; `margin` drives the escalation ladder."""

    bbox: List[float]  # [x1, y1, x2, y2]
    point: Sequence[float]  # [x, y]
    conf: float
    margin: float
    model_id: str
    latency_ms: int

    def __post_init__(self) -> None:
        if len(self.bbox) != 4:
            raise ValueError("GroundResult.bbox must be [x1, y1, x2, y2]")
        if len(self.point) != 2:
            raise ValueError("GroundResult.point must be [x, y]")
        for name in ("conf", "margin"):
            v = getattr(self, name)
            if not isinstance(v, (int, float)) or isinstance(v, bool):
                raise TypeError(f"GroundResult.{name} must be numeric")
        _require_unit_interval("GroundResult.conf", self.conf)
        _require_unit_interval("GroundResult.margin", self.margin)
        if not isinstance(self.model_id, str) or not self.model_id:
            raise ValueError("GroundResult.model_id must be a non-empty str")
        if not isinstance(self.latency_ms, int) or self.latency_ms < 0:
            raise ValueError("GroundResult.latency_ms must be a non-negative int")


@dataclass
class Action:
    """Executor input. `pre_state` gates input: mismatch aborts before sending."""

    kind: str
    payload: Dict[str, Any]
    pre_state: Dict[str, Any]

    def __post_init__(self) -> None:
        if self.kind not in ACTION_KINDS:
            raise ValueError(f"Action.kind {self.kind!r} not in {sorted(ACTION_KINDS)}")
        if not isinstance(self.payload, dict) or not isinstance(self.pre_state, dict):
            raise TypeError("Action.payload and Action.pre_state must be dicts")
        if "shot_sha" not in self.pre_state:
            # No pre-shot hash means no basis for the stale-shot check: refuse.
            raise ValueError("Action.pre_state must contain 'shot_sha'")
        _require_sha256("Action.pre_state['shot_sha']", self.pre_state["shot_sha"])


@dataclass
class Observation:
    """Verifier input: post-action state, described by hashes and text."""

    post_shot_sha256: str
    ocr_text: str
    a11y_digest: Optional[str]
    app_state: Dict[str, Any]

    def __post_init__(self) -> None:
        _require_sha256("Observation.post_shot_sha256", self.post_shot_sha256)
        if not isinstance(self.ocr_text, str):
            raise TypeError("Observation.ocr_text must be str")
        if self.a11y_digest is not None:
            _require_sha256("Observation.a11y_digest", self.a11y_digest)
        if not isinstance(self.app_state, dict):
            raise TypeError("Observation.app_state must be dict")


@dataclass
class Verdict:
    """Verifier output. Flat signals never resolve to `pass` (design section 1)."""

    state: str
    signals: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.state not in VERDICT_STATES:
            raise ValueError(f"Verdict.state {self.state!r} not in {sorted(VERDICT_STATES)}")
        if not isinstance(self.signals, dict):
            raise TypeError("Verdict.signals must be dict")


@dataclass
class Receipt:
    """One step, one receipt. `hash` is filled by `chain()`."""

    seq: int
    prev_hash: str
    payload_hash: str
    hash: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.seq, int) or self.seq < 0:
            raise ValueError("Receipt.seq must be a non-negative int")
        _require_sha256("Receipt.prev_hash", self.prev_hash)
        _require_sha256("Receipt.payload_hash", self.payload_hash)
        if self.hash:
            _require_sha256("Receipt.hash", self.hash)

    def as_dict(self) -> Dict[str, Any]:
        return {
            "seq": self.seq,
            "prev_hash": self.prev_hash,
            "payload_hash": self.payload_hash,
            "hash": self.hash,
        }


# --------------------------------------------------------------------------
# Canonical JSON
# --------------------------------------------------------------------------


def _normalize(obj: Any, path: str = "$") -> Any:
    """Return a JSON-safe copy: -0.0 -> 0.0, NaN/Inf reject, tuples -> lists."""
    if obj is None or isinstance(obj, (bool, str)):
        return obj
    if isinstance(obj, int):
        return obj
    if isinstance(obj, float):
        if math.isnan(obj):
            raise ValueError(f"canonical: NaN not allowed at {path}")
        if math.isinf(obj):
            raise ValueError(f"canonical: Infinity not allowed at {path}")
        if obj == 0.0:
            # -0.0 and 0.0 must hash identically; -0.0 has no distinct meaning here.
            return 0.0
        return obj
    if isinstance(obj, (list, tuple)):
        return [_normalize(v, f"{path}[{i}]") for i, v in enumerate(obj)]
    if isinstance(obj, Mapping):
        out: Dict[str, Any] = {}
        for k, v in obj.items():
            if not isinstance(k, str):
                raise TypeError(f"canonical: mapping keys must be str at {path}, got {type(k).__name__}")
            out[k] = _normalize(v, f"{path}.{k}")
        return out
    raise TypeError(f"canonical: unsupported type {type(obj).__name__} at {path}")


def canonical(obj: Any) -> bytes:
    """Deterministic UTF-8 JSON bytes of `obj`.

    Sorted keys, separators (",", ":"), ensure_ascii=False, no NaN/Infinity,
    floats via repr (json's default float formatting), -0.0 normalized to 0.0.
    Ints stay ints: 1 and 1.0 produce different bytes.
    """
    normalized = _normalize(obj)
    text = json.dumps(
        normalized,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )
    return text.encode("utf-8")


def payload_hash(payload: dict) -> str:
    """sha256 hex of canonical(payload)."""
    if not isinstance(payload, Mapping):
        raise TypeError("payload_hash: payload must be a mapping")
    return hashlib.sha256(canonical(payload)).hexdigest()


# --------------------------------------------------------------------------
# Receipt chain
# --------------------------------------------------------------------------


def _link_hash(prev_hash: str, phash: str, seq: int) -> str:
    """sha256(prev_hash || payload_hash || seq), components joined by 0x00."""
    material = CHAIN_SEP.join(
        (prev_hash.encode("utf-8"), phash.encode("utf-8"), str(seq).encode("utf-8"))
    )
    return hashlib.sha256(material).hexdigest()


def chain(prev_hash: str, payload: dict, seq: int) -> Receipt:
    """Build the next receipt: h = sha256(prev_hash 0x00 payload_hash 0x00 seq)."""
    _require_sha256("chain.prev_hash", prev_hash)
    if not isinstance(seq, int) or isinstance(seq, bool) or seq < 0:
        raise ValueError("chain.seq must be a non-negative int")
    phash = payload_hash(payload)
    return Receipt(seq=seq, prev_hash=prev_hash, payload_hash=phash, hash=_link_hash(prev_hash, phash, seq))


def verify_chain(receipts: list) -> dict:
    """Recompute every link.

    Returns {"ok", "count", "broken_at", "head"}. `broken_at` is the index of
    the first receipt whose hash does not reconstruct, or whose prev_hash does
    not match its predecessor's hash; `head` is the last verified hash (or None
    when the chain is empty / broken at index 0).
    """
    if not isinstance(receipts, (list, tuple)):
        raise TypeError("verify_chain: receipts must be a list")
    result: Dict[str, Any] = {"ok": True, "count": len(receipts), "broken_at": None, "head": None}
    prev: Optional[Receipt] = None
    for i, receipt in enumerate(receipts):
        if not isinstance(receipt, Receipt):
            raise TypeError(f"verify_chain: item {i} is not a Receipt")
        expected = _link_hash(receipt.prev_hash, receipt.payload_hash, receipt.seq)
        linked = prev is None or receipt.prev_hash == prev.hash
        if receipt.hash != expected or not linked:
            result["ok"] = False
            result["broken_at"] = i
            return result
        result["head"] = receipt.hash
        prev = receipt
    return result


# --------------------------------------------------------------------------
# Hashed payload
# --------------------------------------------------------------------------


def normalize_effect(raw: Optional[Mapping[str, Any]]) -> Optional[Dict[str, Any]]:
    """Ocisti dokaz o efektu akcije prije nego udje u hash.

    Zasto: daemon vraca changed/diff/cells/ms/where, ali hash mora ostati deterministicki i
    canonical() puca na NaN/Inf. Zato se brojevi zaokruzuju i nevaljani pretvaraju u None.
    `ms` NIJE dio efekta koji se hasira (vrijeme se mijenja svaki run) — drzi se u step_records.
    """
    if raw is None:
        return None
    if not isinstance(raw, Mapping):
        raise TypeError("normalize_effect: effect must be a mapping")

    def _float(name: str) -> Optional[float]:
        v = raw.get(name)
        if isinstance(v, bool) or v is None:
            return None
        try:
            f = float(v)
        except (TypeError, ValueError):
            return None
        return round(f, 3) if math.isfinite(f) else None

    def _int(name: str) -> Optional[int]:
        v = raw.get(name)
        if isinstance(v, bool) or not isinstance(v, int) or v < 0:
            return None
        return v

    changed = raw.get("changed")
    where = raw.get("where")
    why = raw.get("why")
    out: Dict[str, Any] = {
        "changed": changed if isinstance(changed, bool) else None,
        "verified": raw.get("verified") is True,
        "diff": _float("diff"),
        "cells": _int("cells"),
        "why": why if isinstance(why, str) else None,
    }
    if isinstance(where, Mapping):
        mon = where.get("monitor")
        out["where"] = {"monitor": mon if isinstance(mon, int) and not isinstance(mon, bool) else None}
    else:
        out["where"] = None
    return out


def receipt_payload(
    action: Action,
    observation: Observation,
    verdict: Verdict,
    model_id: str,
    weights_digest: str,
    effect: Optional[Mapping[str, Any]] = None,
) -> dict:
    """The exact dict that gets hashed for one step.

    Covers: action kind + payload + pre_state, pre/post screenshot sha256,
    grounder model id + weights digest, verdict state and signals, and the
    observation digests the verdict was computed from.
    """
    if not isinstance(action, Action):
        raise TypeError("receipt_payload: action must be an Action")
    if not isinstance(observation, Observation):
        raise TypeError("receipt_payload: observation must be an Observation")
    if not isinstance(verdict, Verdict):
        raise TypeError("receipt_payload: verdict must be a Verdict")
    if not isinstance(model_id, str) or not model_id:
        raise ValueError("receipt_payload: model_id must be a non-empty str")
    _require_sha256("receipt_payload.weights_digest", weights_digest)
    pre_shot = action.pre_state.get("shot_sha")
    _require_sha256("receipt_payload.pre_shot_sha256", pre_shot)
    payload = {
        "schema": RECEIPT_SCHEMA,
        "action": {
            "kind": action.kind,
            "payload": action.payload,
            "pre_state": action.pre_state,
        },
        "pre_shot_sha256": pre_shot,
        "post_shot_sha256": observation.post_shot_sha256,
        "verdict": {"state": verdict.state, "signals": verdict.signals},
        "model": {"grounder": model_id, "weights_digest": weights_digest},
        "observation": {
            "a11y_digest": observation.a11y_digest,
            "app_state": observation.app_state,
        },
    }
    eff = normalize_effect(effect)
    if eff is not None:
        payload["schema"] = EFFECT_SCHEMA
        payload["effect"] = eff
    return payload


# --------------------------------------------------------------------------
# Small validators
# --------------------------------------------------------------------------


def _require_sha256(name: str, value: Any) -> None:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a hex str, got {type(value).__name__}")
    if len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError(f"{name} must be 64 lowercase hex chars")


def _require_unit_interval(name: str, value: float) -> None:
    if math.isnan(value) or math.isinf(value) or value < 0.0 or value > 1.0:
        raise ValueError(f"{name} must be within [0.0, 1.0], got {value!r}")
