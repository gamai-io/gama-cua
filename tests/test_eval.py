"""Eval kit: broji samo ono sto prodje provjeru naslova/stopa, sa lazni HC-em."""
import hashlib

import gamacua_eval as ev


class FakeNode:
    def __init__(self, replies, titles):
        self.replies = list(replies)
        self.title_list = list(titles)
        self._n = 0

    def __call__(self, cmd):
        if cmd == "screenshot":
            self._n += 1
            return {"ok": True, "sha256": hashlib.sha256(("s%d" % self._n).encode()).hexdigest()}
        if cmd == "windows":
            return {"ok": True, "windows": [{"title": t} for t in self.title_list]}
        if not self.replies:
            return {"ok": True, "changed": True, "verified": True, "cells": 30}
        r = self.replies.pop(0)
        t = r.pop("_title", None)
        if t is not None:
            self.title_list = [t]
        return r


def factory(node):
    return lambda cmd: node(cmd)


def test_task_passes_when_title_matches():
    node = FakeNode([{"ok": True, "changed": True, "verified": True, "cells": 40, "_title": "Faktura 4471"}],
                    ["Faktura 4471"])
    spec = {"tasks": [{"id": "t1", "steps": [{"verb": "type", "text": "4471"}], "expect_title": "4471"}]}
    out = ev.run_eval(spec, lambda n: node)
    assert out["passed"] == 1 and out["pct"] == 100.0


def test_task_fails_when_title_does_not_match():
    node = FakeNode([{"ok": True, "changed": True, "verified": True, "cells": 40, "_title": "Drugo"}], ["Drugo"])
    spec = {"tasks": [{"id": "t1", "steps": [{"verb": "type", "text": "4471"}], "expect_title": "4471"}]}
    out = ev.run_eval(spec, lambda n: node)
    assert out["passed"] == 0
    assert "naslov ne sadrzi" in out["results"][0]["detail"][0]


def test_expected_stop_is_counted_as_pass():
    node = FakeNode([{"ok": False, "changed": False, "why": "no_visual_change"}], ["X"])
    spec = {"tasks": [{"id": "ro", "steps": [{"verb": "type", "text": "x"}],
                       "expect_stop": "unverified_effect"}]}
    out = ev.run_eval(spec, lambda n: node)
    assert out["passed"] == 1


def test_unexpected_stop_fails():
    node = FakeNode([{"ok": False, "changed": False, "why": "no_visual_change"}], ["X"])
    spec = {"tasks": [{"id": "ro", "steps": [{"verb": "type", "text": "x"}]}]}
    out = ev.run_eval(spec, lambda n: node)
    assert out["passed"] == 0 and "neocekivan stop" in out["results"][0]["detail"][0]


def test_policy_from_spec_is_applied():
    node = FakeNode([], ["X"])
    spec = {"policy": {"deny_apps": ["notepad.exe"]},
            "tasks": [{"id": "t", "steps": [{"verb": "type", "text": "x"}],
                       "context": {"app": "notepad.exe"}, "expect_stop": "denied"}]}
    out = ev.run_eval(spec, lambda n: node)
    assert out["passed"] == 1


def test_expect_uia_checks_the_accessibility_tree():
    class Node(FakeNode):
        def __call__(self, cmd):
            if cmd == "uiatree":
                return {"ok": True, "nodes": [{"name": "Seven"}, {"name": "Plus"}]}
            return super().__call__(cmd)
    node = Node([{"ok": True, "changed": True, "verified": True, "cells": 20}], ["Kalkulator"])
    spec = {"tasks": [{"id": "calc", "steps": [{"verb": "uiact", "name": "Seven"}], "expect_uia": "Seven"}]}
    out = ev.run_eval(spec, lambda n: node)
    assert out["passed"] == 1


def test_missing_uia_name_fails():
    node = FakeNode([{"ok": True, "changed": True, "verified": True, "cells": 20}], ["Kalkulator"])
    spec = {"tasks": [{"id": "calc", "steps": [{"verb": "uiact", "name": "Seven"}], "expect_uia": "Seven"}]}
    out = ev.run_eval(spec, lambda n: node)
    assert out["passed"] == 0 and "UIA ne sadrzi" in out["results"][0]["detail"][0]


def test_expect_ocr_reads_the_screenshot():
    class Node(FakeNode):
        def __call__(self, cmd):
            if cmd == "ocr_win":
                return {"ok": True, "boxes": [{"text": "30"}, {"text": "Book1"}]}
            return super().__call__(cmd)
    node = Node([{"ok": True, "changed": True, "verified": True, "cells": 20}], ["Book1 - Excel"])
    spec = {"tasks": [{"id": "x", "steps": [{"verb": "type", "text": "=SUM(A1:A2)"}], "expect_ocr": "30"}]}
    assert ev.run_eval(spec, lambda n: node)["passed"] == 1


def test_expect_ocr_missing_fails():
    node = FakeNode([{"ok": True, "changed": True, "verified": True, "cells": 20}], ["Book1 - Excel"])
    spec = {"tasks": [{"id": "x", "steps": [{"verb": "type", "text": "=SUM(A1:A2)"}], "expect_ocr": "30"}]}
    out = ev.run_eval(spec, lambda n: node)
    assert out["passed"] == 0 and "OCR ne sadrzi" in out["results"][0]["detail"][0]


def test_review_without_approval_stops_before_input():
    node = FakeNode([], ["Kalkulator"])
    spec = {"review": True, "tasks": [{"id": "t", "steps": [{"verb": "type", "text": "x"}],
                                       "expect_stop": "review_required"}]}
    out = ev.run_eval(spec, lambda n: node)
    assert out["passed"] == 1


def test_auto_approve_executes_all_steps():
    node = FakeNode([{"ok": True, "changed": True, "verified": True, "cells": 30}], ["X"])
    spec = {"review": True, "auto_approve": True,
            "tasks": [{"id": "t", "steps": [{"verb": "type", "text": "x"}]}]}
    out = ev.run_eval(spec, lambda n: node)
    assert out["passed"] == 1 and len(out["results"][0]["receipts"]) == 1


def test_workflow_first_run_saves_and_second_replays(tmp_path):
    spec = {"tasks": [{"id": "t1", "steps": [{"verb": "type", "text": "X"}]}]}
    node = FakeNode([{"ok": True, "changed": True, "verified": True, "cells": 20}], ["X"])
    first = ev.run_eval(spec, lambda n: node, workflow_base=str(tmp_path / "wf"))
    assert first["passed"] == 1
    assert first["results"][0]["workflow"] == "saved"
    assert (tmp_path / "wf_t1.json").exists()

    node2 = FakeNode([{"ok": True, "changed": True, "verified": True, "cells": 20}], ["X"])
    second = ev.run_eval(spec, lambda n: node2, workflow_base=str(tmp_path / "wf"))
    assert second["passed"] == 1
    assert second["results"][0]["workflow"] == "replayed"


def test_workflow_replay_fails_on_divergence(tmp_path):
    spec = {"tasks": [{"id": "t1", "steps": [{"verb": "type", "text": "X"}]}]}
    ev.run_eval(spec, lambda n: FakeNode([{"ok": True, "changed": True, "verified": True}], ["X"]),
                workflow_base=str(tmp_path / "wf"))
    node = FakeNode([{"ok": False, "changed": False, "why": "no_visual_change"}], ["X"])
    out = ev.run_eval(spec, lambda n: node, workflow_base=str(tmp_path / "wf"))
    assert out["passed"] == 0
    assert any("workflow diverged" in d for d in out["results"][0]["detail"]), out["results"][0]["detail"]
