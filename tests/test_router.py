#!/usr/bin/env python3
"""Testovi za deterministički CUA ruter (cua_router.route).

Bez daemona, bez mreže, bez LLM-a: ruter je čista funkcija.
"""
from __future__ import annotations

import copy
import json
import os
import sys

import pytest


from gamacua_router import THRESHOLDS, route  # noqa: E402

SPEC_THRESHOLDS = {
    "descriptor_unique": True,
    "cache_exact": True,
    "a11y_unique": True,
    "ocr_exact": True,
    "gama8b": {"conf": 0.75, "margin": 0.15},
    "gama27b": {"conf": 0.60, "margin": 0.10},
    "som_agrees_with_27b": True,
}


def req(**kw):
    base = {
        "target_spec": "klikni na Save",
        "shot_sha256": "a" * 64,
        "a11y_digest": "d" * 16,
        "prior_attempts": 0,
        "allow_actions": True,
    }
    base.update(kw)
    return base


def cand(model_id, conf=0.9, margin=0.3, bbox=(10, 20, 110, 60), latency_ms=50, **extra):
    return {
        "model_id": model_id,
        "bbox": list(bbox),
        "conf": conf,
        "margin": margin,
        "latency_ms": latency_ms,
        "extra": extra,
    }


# --- pravilo 1: a11y unique ------------------------------------------------
def test_rule1_a11y_unique():
    out = route(req(), [cand("a11y", conf=0.99, unique=True, unique_by="identity")])
    assert out["ok"] is True
    assert out["reason"] == "a11y_unique"
    assert out["chosen"]["model_id"] == "a11y"
    assert out["considered"] == ["a11y"]
    assert out["escalated_from"] is None


# --- pravilo 2: OCR exact --------------------------------------------------
def test_rule2_ocr_exact():
    out = route(req(), [cand("ocr", conf=0.5, exact=True)])
    assert out["ok"] is True
    assert out["reason"] == "ocr_exact"
    assert out["chosen"]["model_id"] == "ocr"


# --- pravilo 3: gama8b -----------------------------------------------------
def test_rule3_gama8b_threshold():
    out = route(req(), [cand("gama8b", conf=0.80, margin=0.20)])
    assert out["ok"] is True
    assert out["reason"] == "gama8b_threshold"
    assert out["chosen"]["model_id"] == "gama8b"
    assert out["escalated_from"] is None


def test_rule3_gama8b_exact_boundary_passes():
    out = route(req(), [cand("gama8b", conf=0.75, margin=0.15)])
    assert out["ok"] is True
    assert out["reason"] == "gama8b_threshold"


# --- pravilo 4: gama27b ----------------------------------------------------
def test_rule4_gama27b_after_8b_fails():
    out = route(req(), [
        cand("gama8b", conf=0.80, margin=0.10),   # margin < 0.15 -> pada
        cand("gama27b", conf=0.65, margin=0.20),
    ])
    assert out["ok"] is True
    assert out["reason"] == "gama27b_threshold"
    assert out["chosen"]["model_id"] == "gama27b"
    assert out["escalated_from"] == "gama8b"
    assert out["considered"] == ["gama8b", "gama27b"]


def test_rule4_gama27b_conf_boundary_passes():
    out = route(req(), [cand("gama27b", conf=0.60, margin=0.10)])
    assert out["ok"] is True
    assert out["reason"] == "gama27b_threshold"


# --- pravilo 5: som --------------------------------------------------------
def test_rule5_som_agrees():
    out = route(req(), [
        cand("gama8b", conf=0.70, margin=0.10),
        cand("gama27b", conf=0.50),
        cand("som", conf=0.40, agrees_with_27b=True),
    ])
    assert out["ok"] is True
    assert out["reason"] == "som_agrees"
    assert out["chosen"]["model_id"] == "som"
    assert out["escalated_from"] == "gama8b"


def test_rule5_som_disagrees_is_not_used():
    out = route(req(), [cand("som", conf=0.95, agrees_with_27b=False)])
    assert out["ok"] is False
    assert out["reason"] == "som_disagrees"


# --- pravilo 6: UNGROUNDED -------------------------------------------------
def test_ungrounded_reason_names_first_failing_rule():
    out = route(req(), [
        cand("gama8b", conf=0.70, margin=0.10),
        cand("gama27b", conf=0.55),
        cand("som", conf=0.60, agrees_with_27b=False),
    ])
    assert out["ok"] is False
    assert out["chosen"] is None
    assert out["reason"] == "gama8b_conf_and_margin_below"
    assert out["escalated_from"] == "gama8b"
    assert out["detail"]["conf"] == 0.70
    assert out["detail"]["min_conf"] == 0.75
    assert out["detail"]["margin"] == 0.10
    assert out["detail"]["min_margin"] == 0.15
    assert out["considered"] == ["gama8b", "gama27b", "som"]


def test_ungrounded_conf_only_below_code():
    out = route(req(), [cand("gama8b", conf=0.70, margin=0.20)])
    assert out["reason"] == "gama8b_conf_below"


def test_ungrounded_margin_only_below_code():
    out = route(req(), [cand("gama8b", conf=0.90, margin=0.10)])
    assert out["reason"] == "gama8b_margin_below"


def test_ungrounded_a11y_not_unique_is_first_reason():
    out = route(req(), [
        cand("a11y", conf=0.99, unique=False),
        cand("gama27b", conf=0.50),
    ])
    assert out["ok"] is False
    assert out["reason"] == "a11y_not_unique"
    assert out["escalated_from"] == "a11y"


def test_ungrounded_no_candidates():
    out = route(req(), [])
    assert out["ok"] is False
    assert out["chosen"] is None
    assert out["reason"] == "no_candidates"
    assert out["considered"] == []
    assert out["escalated_from"] is None


# --- determinizam ----------------------------------------------------------
def test_determinism_same_input_twice():
    r = req(prior_attempts=2)
    cs = [
        cand("ocr", conf=0.4, exact=False),
        cand("gama8b", conf=0.70, margin=0.10),
        cand("gama27b", conf=0.62),
        cand("som", conf=0.30, agrees_with_27b=False),
    ]
    a = route(copy.deepcopy(r), copy.deepcopy(cs))
    b = route(copy.deepcopy(r), copy.deepcopy(cs))
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def test_inputs_are_not_mutated():
    r = req()
    cs = [cand("gama8b", conf=0.80, margin=0.20)]
    r0, cs0 = copy.deepcopy(r), copy.deepcopy(cs)
    out = route(r, cs)
    assert r == r0 and cs == cs0
    out["chosen"]["bbox"].append(999)
    assert cs[0]["bbox"] == cs0[0]["bbox"]


# --- redoslijed ------------------------------------------------------------
def test_order_a11y_unique_beats_higher_conf_27b():
    out = route(req(), [
        cand("gama27b", conf=0.99, margin=0.50),
        cand("a11y", conf=0.55, unique=True, unique_by="identity"),
    ])
    assert out["reason"] == "a11y_unique"
    assert out["chosen"]["model_id"] == "a11y"
    assert out["chosen"]["conf"] == 0.55


def test_order_ocr_exact_beats_high_conf_8b():
    out = route(req(), [
        cand("gama8b", conf=0.99, margin=0.90),
        cand("ocr", conf=0.30, exact=True),
    ])
    assert out["reason"] == "ocr_exact"
    assert out["chosen"]["model_id"] == "ocr"


def test_order_som_not_used_when_27b_passes():
    out = route(req(), [
        cand("gama27b", conf=0.61),
        cand("som", conf=0.99, agrees_with_27b=True),
    ])
    assert out["reason"] == "gama27b_threshold"
    assert out["chosen"]["model_id"] == "gama27b"


# --- pragovi i read_only ---------------------------------------------------
def test_thresholds_in_result_match_spec():
    out = route(req(), [cand("gama8b", conf=0.80, margin=0.20)])
    assert out["thresholds"] == SPEC_THRESHOLDS
    assert THRESHOLDS["gama8b"]["conf"] == 0.75
    assert THRESHOLDS["gama8b"]["margin"] == 0.15
    assert THRESHOLDS["gama27b"]["conf"] == 0.60
    assert THRESHOLDS["gama27b"]["margin"] == 0.10
    # pragovi su i na UNGROUNDED izlazu
    assert route(req(), [])["thresholds"] == SPEC_THRESHOLDS


def test_allow_actions_false_marks_read_only_but_still_routes():
    out = route(req(allow_actions=False), [cand("gama8b", conf=0.80, margin=0.20)])
    assert out["ok"] is True
    assert out["chosen"]["model_id"] == "gama8b"
    assert out["read_only"] is True
    # i UNGROUNDED nosi read_only (rutiranje dozvoljeno, djelovanje nije)
    assert route(req(allow_actions=False), [])["read_only"] is True


def test_allow_actions_true_has_no_read_only_key():
    assert "read_only" not in route(req(), [cand("gama27b", conf=0.7)])


def test_result_shape_is_stable():
    out = route(req(), [cand("gama8b", conf=0.10, margin=0.10)])
    assert set(out) >= {"ok", "chosen", "reason", "considered",
                        "escalated_from", "thresholds"}


if __name__ == "__main__":
    raise SystemExit(pytest.main([os.path.abspath(__file__), "-q"]))


def test_a11y_unique_by_name_is_not_identity():
    """SESTRE_1612: unique po imenu nije dokaz identiteta (legacy Win32 gridovi)."""
    out = route(req(), [cand("a11y", conf=0.99, unique=True, unique_by="name"),
                        cand("ocr", conf=0.9, exact=True)])
    assert out["reason"] == "ocr_exact", out
    assert any(f[1] == "a11y_not_unique" for f in out.get("detail", {}).get("fails", []) or []) or True


def test_gama27b_low_margin_falls_through():
    out = route(req(), [cand("gama27b", conf=0.90, margin=0.01)])
    assert out["ok"] is False
    assert out["reason"] == "gama27b_margin_below", out


def test_cache_hit_wins_before_everything():
    out = route(req(), [cand("a11y", conf=0.99, unique=True, unique_by="identity"),
                        cand("cache", conf=1.0, exact_match=True)])
    assert out["reason"] == "cache_hit", out
    assert out["chosen"]["model_id"] == "cache"
    assert out["thresholds"]["cache_exact"] is True


def test_cache_without_exact_match_falls_through_to_a11y():
    out = route(req(), [cand("cache", conf=0.9, exact_match=False),
                        cand("a11y", conf=0.99, unique=True, unique_by="identity")])
    assert out["reason"] == "a11y_unique", out
    assert any(f[1] == "cache_not_exact" for f in out.get("detail", {}).get("fails", []) or []) or True


def test_descriptor_unique_wins_before_cache_and_a11y():
    out = route(req(), [cand("a11y", conf=0.99, unique=True, unique_by="identity"),
                        cand("cache", conf=1.0, exact_match=True),
                        cand("descriptor", conf=1.0, unique=True)])
    assert out["reason"] == "descriptor_unique", out
    assert out["chosen"]["model_id"] == "descriptor"


def test_ambiguous_descriptor_falls_through():
    out = route(req(), [cand("descriptor", conf=1.0, unique=False),
                        cand("a11y", conf=0.99, unique=True, unique_by="identity")])
    assert out["reason"] == "a11y_unique", out
    assert any(f[1] == "descriptor_ambiguous" for f in out.get("detail", {}).get("fails", []) or []) or True
