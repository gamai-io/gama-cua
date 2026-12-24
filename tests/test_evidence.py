"""Evidence-gated completion: done only when every requirement cites a recorded observation."""
import gamacua_evidence as E


def _obs(i, sha="a" * 64, kind="screenshot"):
    return {"id": i, "sha": sha, "kind": kind}


def test_all_requirements_cited_and_resolved_is_complete():
    out = E.gate(
        requirements=[{"id": "r1", "description": "invoice saved", "cites": ["o1"]},
                      {"id": "r2", "description": "field has 4471", "cites": ["o2", "o1"]}],
        observations=[_obs("o1"), _obs("o2", "b" * 64, "ocr")],
    )
    assert out["ok"] is True and out["complete"] is True
    assert out["missing"] == [] and out["invalid_citations"] == []
    assert len(out["ledger_sha256"]) == 64


def test_missing_requirement_blocks_completion():
    out = E.gate(requirements=[{"id": "r1", "cites": ["o1"]}, {"id": "r2", "cites": []}],
                 observations=[_obs("o1")])
    assert out["complete"] is False
    assert out["missing"] == [{"id": "r2", "why": "no citations"}]


def test_unrecorded_citation_is_invalid():
    out = E.gate(requirements=[{"id": "r1", "cites": ["ghost"]}], observations=[_obs("o1")])
    assert out["complete"] is False
    assert out["invalid_citations"][0]["obs_id"] == "ghost"


def test_unresolved_action_blocks_completion_even_with_valid_citations():
    out = E.gate(requirements=[{"id": "r1", "cites": ["o1"]}], observations=[_obs("o1")], unresolved=1)
    assert out["complete"] is False
    assert out["unresolved"] == 1


def test_observation_without_sha_is_not_evidence():
    out = E.gate(requirements=[{"id": "r1", "cites": ["bad"]}],
                 observations=[{"id": "bad", "sha": "", "kind": "screenshot"}])
    assert out["complete"] is False
    assert out["dropped_observations"]
    assert out["invalid_citations"][0]["obs_id"] == "bad"


def test_duplicate_requirement_id_is_rejected():
    out = E.gate(requirements=[{"id": "r1", "cites": ["o1"]}, {"id": "r1", "cites": ["o1"]}],
                 observations=[_obs("o1")])
    assert out["complete"] is False
    assert any(x["why"] == "duplicate requirement id" for x in out["invalid_citations"])


def test_empty_or_malformed_input_fails_closed():
    assert E.gate([], [])["complete"] is False
    assert E.gate("nope", [])["complete"] is False
    assert E.gate([{"id": "r", "cites": ["o"]}], "nope")["complete"] is False
    assert E.gate([{"id": "r", "cites": ["o"]}], [_obs("o")], unresolved=-1)["complete"] is False


def test_ledger_hash_is_deterministic_and_order_independent_for_observations():
    reqs = [{"id": "r1", "cites": ["o1"]}]
    a = E.gate(reqs, [_obs("o1"), _obs("o2")])
    b = E.gate(reqs, [_obs("o2"), _obs("o1")])
    assert a["ledger_sha256"] == b["ledger_sha256"]
