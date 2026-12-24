"""Testovi runner-a sa lazni HC-om: nema ekrana, nema mreze.

Provjerava ono sto se u praksi pokvarilo: korak koji kaze "ok" a nista nije uradio,
visokorizican klik bez vida, i da svaki izvrseni korak ima receipt u lancu.
"""
import hashlib

import pytest

import gamacua_task as task


class FakeHC:
    """Lazni daemon: daje sha256 snimka i skriptovane odgovore na akcije."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.cmds = []
        self._n = 0

    def __call__(self, cmd, **kw):
        self.cmds.append(cmd)
        if cmd == "screenshot":
            self._n += 1
            return {"ok": True, "sha256": hashlib.sha256(("shot-%d" % self._n).encode()).hexdigest()}
        if not self.replies:
            return {"ok": True, "changed": True, "verified": True, "cells": 30}
        return self.replies.pop(0)


def test_type_that_leaves_no_trace_stops_with_receipt():
    hc = FakeHC([{"ok": False, "changed": False, "verified": False, "cells": 0, "why": "no_visual_change"}])
    out = task.run_task([{"verb": "type", "text": "4471"}], hc)
    assert out["stopped"]["reason"] == task.STOP_UNVERIFIED
    assert len(out["receipts"]) == 1, "unos je poslan: receipt mora postojati"
    assert out["chain"]["ok"] is True
    assert out["steps"][0]["effect"]["changed"] is False


def test_type_that_lands_passes():
    hc = FakeHC([{"ok": True, "changed": True, "verified": True, "cells": 61}])
    out = task.run_task([{"verb": "type", "text": "4471"}], hc)
    assert out["stopped"] is None and out["ok"] is True
    assert out["steps"][0]["effect"]["cells"] == 61


def test_high_risk_click_without_visible_effect_stops():
    hc = FakeHC([{"ok": True, "changed": False, "verified": False, "cells": 4, "why": "no_visible_effect"}])
    out = task.run_task([{"verb": "click_text", "text": "Obrisi", "risk": "high"}], hc)
    assert out["stopped"]["reason"] == task.STOP_UNVERIFIED
    assert len(out["receipts"]) == 1


def test_low_risk_click_without_effect_continues():
    hc = FakeHC([{"ok": True, "changed": False, "verified": False, "cells": 4, "why": "no_visible_effect"},
                 {"ok": True, "changed": True, "verified": True, "cells": 40}])
    out = task.run_task([{"verb": "click_text", "text": "Polje"},
                        {"verb": "type", "text": "x"}], hc)
    assert out["stopped"] is None
    assert len(out["receipts"]) == 2


def test_refused_action_leaves_no_receipt():
    hc = FakeHC([{"ok": False, "err": "element nije nadjen"}])
    out = task.run_task([{"verb": "click_text", "text": "Nema"}], hc)
    assert out["stopped"]["reason"] == "act_refused"
    assert out["receipts"] == []


def test_budget_stops_before_extra_steps():
    hc = FakeHC([{"ok": True, "changed": True, "verified": True, "cells": 30}] * 5)
    out = task.run_task([{"verb": "type", "text": str(i)} for i in range(5)], hc, max_steps=2)
    assert out["stopped"]["reason"] == task.STOP_BUDGET
    assert len(out["receipts"]) == 2


def test_unknown_verb_is_an_error_not_a_skip():
    hc = FakeHC([])
    with pytest.raises(ValueError):
        task.run_task([{"verb": "teleport"}], hc)


def test_missing_screenshot_hash_fails_closed():
    class NoSha:
        def __call__(self, cmd, **kw):
            return {"ok": True}
    with pytest.raises(RuntimeError):
        task.run_task([{"verb": "type", "text": "x"}], NoSha())


def test_retry_recovers_when_second_attempt_lands():
    hc = FakeHC([{"ok": False, "changed": False, "why": "no_visual_change"},
                 {"ok": True, "changed": True, "verified": True, "cells": 44}])
    out = task.run_task([{"verb": "type", "text": "4471", "retry": 1}], hc)
    assert out["stopped"] is None and out["ok"] is True
    assert len(out["receipts"]) == 1, "retry je isti korak, ne novi receipt"


def test_wait_condition_that_fails_stops_the_task():
    hc = FakeHC([{"ok": True, "changed": True, "verified": True, "cells": 30},
                 {"ok": False, "err": "nema teksta"}])
    out = task.run_task([{"verb": "type", "text": "x", "until": {"text": "Faktura"}}], hc)
    assert out["stopped"]["reason"] == "condition_not_met"
    assert len(out["receipts"]) == 1


def test_checkpoint_says_where_to_continue():
    hc = FakeHC([{"ok": True, "changed": True, "verified": True, "cells": 30},
                 {"ok": True, "changed": True, "verified": True, "cells": 30}])
    out = task.run_task([{"verb": "type", "text": "a"}, {"verb": "type", "text": "b"}], hc, max_steps=1)
    assert out["stopped"]["reason"] == task.STOP_BUDGET
    assert out["checkpoint"]["next_step"] == 1 and out["checkpoint"]["done"] is False


def test_resume_from_checkpoint_continues_without_redoing():
    hc = FakeHC([{"ok": True, "changed": True, "verified": True, "cells": 30}])
    out = task.run_task([{"verb": "type", "text": "a"}, {"verb": "type", "text": "b"}], hc, start_at=1)
    assert out["stopped"] is None
    assert out["steps"][0]["step"] == 1, "preskace se vec uradjen korak 0"


def test_candidates_are_routed_before_tapping():
    """Kad korak nosi kandidate, ruter odlučuje — i to piše u koraku."""
    hc = FakeHC([{"ok": True, "changed": True, "verified": True, "cells": 20}])
    cand = [{"model_id": "a11y", "bbox": [10, 10, 50, 30], "point": [30, 20], "conf": 1.0,
             "margin": 1.0, "extra": {"unique": True, "unique_by": "identity"}}]
    out = task.run_task([{"verb": "click_text", "text": "Upiši", "candidates": cand}], hc)
    assert out["stopped"] is None
    assert out["steps"][0]["route"]["reason"] == "a11y_unique"
    assert any(c.startswith("tap 30 20") for c in hc.cmds), hc.cmds


def test_ungrounded_candidates_stop_before_input():
    hc = FakeHC([])
    out = task.run_task([{"verb": "click_text", "text": "Nema", "candidates": [
        {"model_id": "gama8b", "bbox": [0, 0, 5, 5], "point": [2, 2], "conf": 0.3, "margin": 0.0}]}], hc)
    assert out["stopped"]["reason"] == "ungrounded"
    assert out["receipts"] == [], "bez izbora nema unosa, pa nema ni receipta"


def test_policy_denial_stops_before_input_and_leaves_no_receipt():
    import gamacua_guard as guard
    hc = FakeHC([])
    out = task.run_task([{"verb": "type", "text": "x"}], hc,
                        policy=guard.Policy(deny_apps=["notepad.exe"]),
                        context={"app": "notepad.exe"})
    assert out["stopped"]["reason"] == "denied"
    assert out["stopped"]["why"] == "app_denied"
    assert out["receipts"] == [] and not any(c.startswith("type") for c in hc.cmds)


def test_key_combo_is_sent_as_combo():
    hc = FakeHC([{"ok": True, "changed": True, "verified": True, "cells": 30}])
    out = task.run_task([{"verb": "key_combo", "combo": "ctrl+g"}], hc)
    assert out["stopped"] is None
    assert any(c == "key_combo ctrl+g" for c in hc.cmds), hc.cmds


def test_review_stops_before_destructive_step_without_approval():
    hc = FakeHC([])
    out = task.run_task([{"verb": "type", "text": "4471"}], hc, review=True)
    assert out["stopped"]["reason"] == "review_required"
    assert out["stopped"]["proposal"]["text"] == "4471"
    assert out["receipts"] == [] and not any(c.startswith("type") for c in hc.cmds)


def test_review_approved_step_executes():
    hc = FakeHC([{"ok": True, "changed": True, "verified": True, "cells": 30}])
    out = task.run_task([{"verb": "type", "text": "4471"}], hc, review=True, approved=[0])
    assert out["stopped"] is None and len(out["receipts"]) == 1


def test_review_callback_can_cancel():
    hc = FakeHC([])
    out = task.run_task([{"verb": "tap", "x": 1, "y": 2}], hc, review=True,
                        review_cb=lambda step, i: "cancel")
    assert out["stopped"]["reason"] == "review_cancelled"
    assert out["receipts"] == []


def test_review_ignores_read_only_verbs():
    hc = FakeHC([])
    out = task.run_task([{"verb": "wait", "seconds": 0}], hc, review=True)
    assert out["stopped"] is None


def test_focus_is_sent_as_title():
    hc = FakeHC([])
    out = task.run_task([{"verb": "focus", "title": "gama_l3_test"}], hc)
    assert out["stopped"] is None
    assert "focus gama_l3_test" in hc.cmds


def test_review_proposal_is_bound_to_call_id_and_before_sha():
    hc = FakeHC([{"ok": True, "changed": True, "verified": True, "cells": 10}])
    out = task.run_task([{"verb": "type", "text": "4471"}], hc, review=True)
    assert out["stopped"]["reason"] == "review_required"
    prop = out["stopped"]["proposal"]
    assert len(prop["call_id"]) == 16 and len(prop["before_sha"]) == 64
    assert hc.cmds.count("type 4471") == 0, "bez odobrenja se ne salje nista"


def test_exact_call_approval_accepts_call_id_and_rejects_wrong_token():
    hc = FakeHC([{"ok": True, "changed": True, "verified": True, "cells": 10}])
    first = task.run_task([{"verb": "type", "text": "4471"}], hc, review=True)
    cid = first["stopped"]["proposal"]["call_id"]
    bad = task.run_task([{"verb": "type", "text": "4471"}], FakeHC([]), review=True, approved=["deadbeef"])
    assert bad["stopped"]["reason"] == "review_required"
    # fresh hc has the same screenshot sequence -> same call_id
    ok = task.run_task([{"verb": "type", "text": "4471"}], FakeHC([{"ok": True, "changed": True, "verified": True}]), review=True, approved=[cid])
    assert ok["stopped"] is None and ok["ok"] is True


def test_stale_observation_refuses_step_before_sending():
    hc = FakeHC([])
    out = task.run_task([{"verb": "type", "text": "x", "shot_sha": "f" * 64}], hc)
    assert out["stopped"]["reason"] == "stale_observation"
    assert not any(c.startswith("type ") for c in hc.cmds)
    assert out["receipts"] == []


def test_timeout_is_reconciled_not_replayed():
    class TimeoutHC(FakeHC):
        def __call__(self, cmd, **kw):
            if cmd.startswith("type "):
                self.cmds.append(cmd)
                return {"ok": False, "err": "timeout"}
            return super().__call__(cmd, **kw)

    hc = TimeoutHC([])
    out = task.run_task([{"verb": "type", "text": "4471", "retry": 3}], hc)
    assert out["stopped"]["reason"] == "reconcile_required"
    assert hc.cmds.count("type 4471") == 1, "timeout se NE ponavlja slijepo"
    assert out["stopped"]["detail"]["outcome"] in ("timeout_applied", "timeout_uncertain", "timeout_not_applied", "timeout_uncertain")
    assert out["journal"][0]["status"].startswith("timeout_")
