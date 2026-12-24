# GAMA Harness (GAMACODE) integration

GAMA Harness (`github.com/gamai-io/gama-harness`) is the host workbench: web UI/PWA, streaming chat,
61 local tools, approvals, MCP gateway and ACP bridge. It does **not** contain desktop tools itself;
it consumes `gama-cua` as a standard **stdio MCP server**.

## Register the MCP server

Through the harness tool `mcp_add` (or REST `POST /mcp/call {"name":"mcp_add","args":{...}}`):

```json
{
  "name": "gama-cua",
  "command": ["gamacua"],
  "env": {
    "GAMACUA_ALLOW_ACTIONS": "0",
    "GAMA_HC_TOKEN": "<hc-token>",
    "GAMACUA_FLEET": "http://127.0.0.1:7200/fleet"
  }
}
```

Or start the harness with the MCP gateway enabled:
`GAMA_EXTRA_MCP=1` and the server registered in the harness MCP registry
(`mcp_add` writes the registry; `/mcp/tools` then lists `cua_*` tools; `/mcp/call` invokes them;
`/mcp/batch` batches them). Without installation, use `"command": ["python3", "-m", "gamacua_mcp"]`
from a checkout (or `["python3", "/path/to/gamacua_mcp.py"]`).

Environment variables:

| var | meaning |
|---|---|
| `GAMACUA_ALLOW_ACTIONS` | `0` (default, read-only) or `1` to allow click/type/tap |
| `GAMA_HC_TOKEN` | HC token (fallback files: `/root/.gama_hc_token`, `~/.gama_hc_token`) |
| `GAMACUA_FLEET` | fleet bridge URL (default `http://127.0.0.1:7200/fleet`) |
| `GAMACUA_RECEIPTS` | receipt file (default `~/.gamacua/receipts.jsonl`) |
| `GAMACUA_PACKER` | optional `.gamab` packer path for `gamacua_eval.py --pack` |

## Tool map

| tool | read-only? | use in harness |
|---|---|---|
| `cua_observe` | yes | inspect screen sha, OCR text, window titles before planning |
| `cua_click_text`, `cua_click_label`, `cua_tap`, `cua_type` | no (needs opt-in) | single verified action + receipt |
| `cua_click_id` | no | set-of-marks click bound to a screenshot sha |
| `cua_verify` | yes | wait for expected text / idle |
| `cua_task` | no | multi-step task with guard policy, review/exact-call approvals, journal, receipts |
| `cua_workflow` | show = yes; replay = no | replay a saved workflow with effect comparison |
| `cua_receipts_tail`, `cua_receipts_verify` | yes | inspect and verify the hash chain offline |
| `cua_evidence` | yes | evidence-gate "done": every requirement must cite a recorded observation |

## Recommended flow for CUA+ in the harness

1. `cua_observe(node)` → keep `shot_sha`.
2. Planner (harness LLM) builds explicit steps; ground them with our grounding cascade
   (`tools/score.py` evidence; model profiles in `gamacua_profiles.py`) and attach `shot_sha` to each
   step so stale screens are refused.
3. `cua_task(node, steps, review=true, allow_apps=[...], deny_verbs=["shell","run"])` → returns
   `stopped.proposal` with `call_id` + `before_sha`; show it in the harness approval UI; re-run with
   `approved=[call_id]`.
4. On `stopped.reason == "reconcile_required"` do not replay: show the fresh screenshot and ask or
   re-plan.
5. On completion call `cua_evidence(requirements, observations, unresolved)` with observations taken
   from receipts (`receipt.hash`/`before_sha`/`after_sha` + screenshot sha). Only `complete:true` may be
   reported as done; `cua_receipts_verify` proves the chain is intact.

## What the harness README should say

The CUA/CUA+ section points to `https://github.com/gamai-io/gama-cua` (this repo) for the daemon,
MCP server, receipts, unified protocol and grounding evidence; `github.com/gamai-io/cua` stays the
DOI-archived benchmark evidence locker. No CUA+ benchmark is claimed.
