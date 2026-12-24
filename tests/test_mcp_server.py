"""MCP protocol tests for gamacua.

Svaki test diže pravi stdio server (`python -c "import gamacua_mcp as m; m.serve()"`)
i priča JSON-RPC sa njim, bez HC daemona i bez tokena.
"""
import hashlib
import json
import os
import pathlib
import subprocess
import sys

import pytest

import gamacua_mcp as g

ROOT = pathlib.Path(__file__).resolve().parents[1]


@pytest.fixture()
def client():
    c = g.MCPClient()
    try:
        yield c
    finally:
        c.close()


def _tool_names(tools):
    return [t["name"] for t in tools]


def test_initialize(client):
    r = client.initialize()
    assert "error" not in r, r
    result = r["result"]
    assert result["serverInfo"]["name"] == "gamacua"
    assert result["serverInfo"]["version"] == g.__version__
    assert result["protocolVersion"]
    assert "tools" in result["capabilities"]


def test_tools_list(client):
    client.initialize()
    r = client.list_tools()
    assert "error" not in r, r
    tools = r["result"]["tools"]
    names = _tool_names(tools)
    assert names == [s["name"] for s in g.TOOL_SPECS]
    assert "cua_receipts_verify" in names
    for t in tools:
        assert t["description"], f"{t['name']} has no description"
        assert g.validate_schema(t["inputSchema"]) == [], (t["name"], t["inputSchema"])


def test_unknown_tool(client):
    client.initialize()
    r = client.call_tool("definitely_not_a_tool")
    assert "error" not in r, r
    res = r["result"]
    assert res.get("isError") is True
    assert "Unknown tool" in res["content"][0]["text"]


def test_invalid_json(client):
    client.initialize()
    client.list_tools()
    client.send_raw("{this is not json\n")
    # server mora ostati živ i odgovoriti na sljedeći validan zahtjev
    r = client.list_tools()
    assert "error" not in r, r
    assert len(r["result"]["tools"]) == len(g.TOOL_SPECS)


def test_selftest_cli(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != "GAMA_HC_TOKEN"}
    env["HOME"] = str(tmp_path)  # bez ~/.gama_hc_token: token nije potreban
    p = subprocess.run([sys.executable, str(ROOT / "gamacua_mcp.py"), "--selftest"],
                       capture_output=True, text=True, timeout=120, env=env, cwd=str(tmp_path))
    assert p.returncode == 0, (p.stdout, p.stderr)
    out = json.loads(p.stdout.strip().splitlines()[-1])
    assert out["ok"] is True, out
    assert out["tools"] == len(g.TOOL_SPECS)
    assert out["contract"].startswith(f"gamacua/{g.__version__}#")

    v = subprocess.run([sys.executable, str(ROOT / "gamacua_mcp.py"), "--version"],
                       capture_output=True, text=True, timeout=60, env=env)
    assert v.returncode == 0
    assert v.stdout.strip() == f"gamacua {g.__version__}"


def test_contract_schema():
    contract = json.loads((ROOT / "mcp_contract.json").read_text(encoding="utf-8"))
    assert contract["version"] == g.__version__
    assert contract["contract"] == f"gamacua/{g.__version__}"
    assert contract["transport"] == "stdio"
    assert [t["name"] for t in contract["tools"]] == [s["name"] for s in g.TOOL_SPECS]
    for t in contract["tools"]:
        assert g.validate_schema(t["inputSchema"]) == [], t["name"]
    canon = json.dumps(contract["tools"], sort_keys=True, separators=(",", ":")).encode()
    assert hashlib.sha256(canon).hexdigest() == contract["tools_sha256"]
    # ugovor ne smije driftovati od koda
    assert g.build_contract() == contract
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert f'version = "{g.__version__}"' in pyproject

ALL_TOOLS = [
    "cua_observe", "cua_click_text", "cua_click_id", "cua_type", "cua_click_label",
    "cua_tap", "cua_verify", "cua_task", "cua_workflow", "cua_receipts_tail", "cua_receipts_verify",
    "cua_evidence",
]


def test_contract_lists_every_tool():
    """Every advertised tool is named here, so a rename cannot slip past the contract."""
    import gamacua_mcp as m
    contract = m.build_contract()
    names = [t["name"] for t in contract["tools"]]
    assert names == ALL_TOOLS


def test_every_tool_declares_all_four_hints():
    """OpenAI's directory rejects a tool with a missing hint; hosts need them to warn."""
    import gamacua_mcp as m
    contract = m.build_contract()
    for tool in contract["tools"]:
        hints = tool.get("annotations") or {}
        for key in ("readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint"):
            assert isinstance(hints.get(key), bool), (tool["name"], key)


def test_mutating_tools_are_not_marked_read_only():
    """cua_click_label clicks; the description and the hints must both say so."""
    import gamacua_mcp as m
    contract = {t["name"]: t for t in m.build_contract()["tools"]}
    for name in ("cua_click_text", "cua_click_id", "cua_click_label", "cua_tap", "cua_type"):
        assert contract[name]["annotations"]["readOnlyHint"] is False, name
        assert "click" in contract[name]["description"].lower() or "type" in contract[name]["description"].lower(), name


def test_read_only_default_blocks_task_and_workflow_replay(monkeypatch, tmp_path):
    """READ_ONLY_DEFAULT_V1: bez GAMACUA_ALLOW_ACTIONS=1 ni cua_task ni workflow replay ne salju akcije."""
    monkeypatch.setattr(g, "ALLOW", False)
    out = g.tool_cua_task("local", [{"verb": "type", "text": "x"}])
    assert out["ok"] is False and "GAMACUA_ALLOW_ACTIONS" in out["err"]
    wf = tmp_path / "wf.json"
    wf.write_text('{"name":"x","steps":[],"effects":[],"sha256":"0"}')
    out2 = g.tool_cua_workflow("local", str(wf), "replay")
    assert out2["ok"] is False and "GAMACUA_ALLOW_ACTIONS" in out2["err"]
