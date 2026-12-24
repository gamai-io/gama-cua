# GAMA-CUA/1 — unified protocol (HC/2 daemon + MCP actions + grounding evidence)

Status: **normative for repo `gamai-io/gama-cua` v1.0.0**. It supersedes `HC2_SPEC.md` (wire reference,
kept for history), `gamacua/DAEMON_CONTRACT.md` (v1 daemon contract, kept as legacy appendix) and the
implicit semantics of `mcp_contract.json` (which remains the machine-readable tool contract).

## 1. Scope and non-goals

- **In scope:** one desktop target per daemon; observe → propose/ground → act (bound to the observation)
  → receipt → verify; approvals; reconciliation; evidence-gated completion; model coordinate profiles.
- **Not in scope:** grounding model training/benchmarks (evidence lives in `tools/`, `predictions_v7.json`,
  `CLAIMS.md`), sandbox isolation of the model process, remote video streaming, task planning.
- **Threat model in one line:** the model may be misled by what it reads; controls outside the model
  (daemon, guard, task runner, evidence gate) must keep effects within the authorized task scope.

## 2. Roles and authority separation (control 1)

| role | may do | never holds |
|---|---|---|
| **client / model proxy** (MCP host, planner) | observe, propose steps, request approvals | daemon token, target credentials |
| **HC/2 daemon** (`hc2d.py`) | execute one command, measure before/after sha, own DPI scaling, audit | model keys |
| **MCP server** (`gamacua_mcp.py`) | validate args, apply guard policy, write receipts, bind actions to observations | target credentials beyond the HC token env |
| **task runner** (`gamacua_task.py`) | in-flight journal, approvals, reconciliation stop | — |
| **evidence gate** (`gamacua_evidence.py`) | decide `complete` from recorded observations | — |

Rules:
- Daemon **fails closed on auth**: if no token is found (`GAMA_HC_TOKEN`, `HC2_TOKEN_FILE`,
  `~/.gama_hc_token`, `/root/.gama_hc_token`) it refuses to start (exit 2) unless
  `--insecure-no-auth` / `HC2_INSECURE_NO_AUTH=1` is passed explicitly for local tests. Only
  `hello`, `ping`, `caps` are open. Token compare is constant-time.
- MCP server is **read-only by default**: actions are refused unless `GAMACUA_ALLOW_ACTIONS=1`.
- `Policy` defaults: `deny_verbs=["shell","run"]`; optional `allow_verbs`, `allow_apps` (fail-closed:
  empty/unknown app does not bypass an allow-list), `deny_apps`; loop guard (`max_repeat`).
- Audit line per command (HC/2 daemon): `{ts, peer, cmd, ok, ms}` (Linux `/var/log/gama/hc2_audit.jsonl`,
  Windows `%LOCALAPPDATA%\gama\hc2_audit.jsonl`). Receipts are the append-only evidence chain (§6).

## 3. Transports and versioning

- **HC/2 wire:** TCP JSON-lines. Request `{"v":2,"cmd":"observe","args":{...},"id":"r1","tok":"…"}`;
  response `{"id":"r1","ok":true,"data":{...},"meta":{"ms":42,"changed":true,"why":null,"backend":"x11"}}`.
  `meta.changed` is mandatory for visual actions (`null` allowed for non-visual commands with
  `meta.why:"non_visual"`). Legacy clients without `v`/`args` are accepted through the v1 line adapter
  (`shot_meta`, `ocr_fast`, `windows_json`, `size`, `tap x y`, `type_into "<text>"`, `click_text "<text>"`,
  `wait_text "<text>"`, `wait_idle`, `shell <cmd>`, `file_*`).
- **Fleet bridge:** HTTP POST `{"cmd": <line>, "tok": <token>, "to": <node>}` → node result
  (`GAMACUA_FLEET`, default `http://127.0.0.1:7200/fleet`). A `gamacua_eval.py --direct host:port`
  client speaks HC/2 directly.
- **MCP:** stdio, MCP protocol `2025-06-18`, server name `io.github.gamai-io/gamacua`, contract id
  `gamacua/<version>` with `tools_sha256` over the canonical tool list (`mcp_contract.json`).
  `gamacua --selftest` validates the contract without daemon/token/network.
- **Version negotiation:** `hello`/`caps` return `coord_space`, `expect_sha`, `caps[]`, `backend`, `v:2`.
  Clients MUST NOT assume an unadvertised feature (e.g. prefix `@sha` only when `expect_sha` is true).

## 4. Observation and coordinate contract

```
Observation: {
  sha: <hex sha256 of the screenshot used as the action baseline>,
  size: {w, h} | [w, h], dpi: {captured, physical, scale}, windows: [...], ocr: [...]
}
```
- Coordinates sent to HC/2 actions are **screenshot pixels**; the daemon scales to physical pixels using
  `dpi.scale` (guarantee G4). Clients MUST NOT pre-scale for nodes with `coord_space:"screenshot"`
  (MCP `scale_of()` returns 1,1 there). Legacy nodes without that field keep the old client-side scaling.
- **Grounding output:** a point + `coord_space` (`image_px` or `normalized_1000`) + `image_size` +
  `shot_sha` + `model_id` profile (`gamacua_profiles.py`). Never a bare `(x,y)`.
  `to_image_px(model_id, x, y, w, h)` converts normalized 0–1000 to screenshot pixels.
- Every action that changes state uses the sha of the observation it was chosen from (next section).

## 5. Controls on actions

### 5.1 Observation-bound actions (control 2)
- Client sends `@<shot_sha> <v1 cmd>` (MCP does this automatically when the node advertises
  `expect_sha`), or HC/2 `args.expect_sha = "<sha>"`.
- Daemon `_act()` takes a fresh screenshot `h0`, compares it with `expect_sha` (full or 16-hex prefix).
  Mismatch → `{"ok":false,"err":"stale observation","meta":{"changed":null,"why":"stale_observation"},
  "expected":"…","actual":"…"}` and **no action is executed**.
- `cua_task` also refuses a step whose `shot_sha` field differs from the runner's pre-step screenshot
  (`stopped.reason = "stale_observation"`), before any send.
- `cua_click_id(node, element_id, sha)` passes the sha to the daemon and locally records `before_sha = sha`.

### 5.2 Reconciliation instead of replay (control 3)
- Before dispatch `run_task` appends an in-flight record to `journal`:
  `{step, verb, call_id, pre_sha, status:"inflight"}`; on success `status:"done"`, on refusal `"refused"`.
- On `err:"timeout"` the runner MUST NOT resend. It takes a fresh screenshot and reports
  `stopped = {"reason":"reconcile_required","step":i,"detail":{"outcome": …, "pre_sha":…, "fresh_sha":…}}`
  where outcome is `timeout_not_applied` (fresh == pre), `timeout_uncertain` (fresh != pre) or
  `timeout_unknown` (no screenshot). `step.retry` applies only to non-timeout unverified effects.
- Retrying uncertain effects is left to an explicit human/agent decision after re-observation.

### 5.3 Exact-call approvals (control 4)
- Review (`cua_task(review=true)`) stops before the first destructive verb and returns
  `stopped.proposal = {verb, args, text, call_id, before_sha}` where
  `call_id = sha256(canonical({verb, args, before_sha}))[:16]`.
- To execute, call again with `approved=[call_id]` (bound API) or the legacy `approved=[step_index]`.
  `review_cb` may also allow/cancel. Anything else leaves `stopped.reason = "review_required"` and
  sends nothing.
- Approvals are single-call and invalidated by a screen change (the same call_id cannot match a new
  before_sha).

### 5.4 Evidence-gated completion (control 5)
```
cua_evidence(requirements=[{id, description?, cites:[obs_id,...]}],
             observations=[{id, sha, kind?, detail?}], unresolved=0)
→ {ok, complete, missing[], invalid_citations[], dropped_observations[], unresolved,
   requirements, observations, ledger_sha256}
```
`complete` is true only if: `requirements` non-empty; every requirement id is unique and non-empty; each
cites ≥1 observation recorded in `observations` with a digest-like `sha` (≥8 hex chars); no duplicate
requirement id; `unresolved == 0`. Malformed input → `ok:false, complete:false` (fail closed). The
ledger hash is deterministic and independent of observation order.

## 6. Receipts and verification

There are two shipped receipt shapes; both are kept for compatibility and both are verifiable offline.

1. **MCP file chain** (`~/.gamacua/receipts.jsonl`, `GAMACUA_RECEIPTS`): one JSON line per action:
   `{ts, node, tool, args_sha, before_sha, after_sha, changed, proof, verdict, prev_hash, hash}` where
   `hash = sha256_32(ts, node, tool, args_sha, before_sha, after_sha, changed, proof, verdict, prev_hash)`
   (`\0` separators, first `prev_hash=""`). `cua_receipts_tail` / `cua_receipts_verify` read and verify it
   offline (tamper a byte → `broken_at` points at the broken line).
2. **Structured task chain** (`gamacua_contracts.py`): `Receipt{seq, prev_hash, payload_hash, hash}` with
   64-hex hash `sha256(prev_hash || 0x00 || payload_hash || 0x00 || seq)`, genesis `"0"*64`, payload is
   canonical JSON of `Action/Observation/Verdict` (+ optional normalized `effect`, schema
   `gama-cua-receipt/v2`). Returned by `cua_task` (`receipts`, `chain`) and checked by `verify_chain`.

Truthfulness rules: `changed` is `true/false` only when both before/after hashes are known, else `null`;
`verdict` is `ok` only when a change was observed (or explicitly non-visual), `no_state` when state is
unknown, `fail` otherwise — a mutating action with `changed:false` stops `type` steps with
`unverified_effect`; high-risk clicks without `verified` stop the same way.

## 7. MCP tool surface (12 tools, input schemas in `mcp_contract.json`)

`cua_observe`, `cua_click_text`, `cua_click_id`, `cua_type`, `cua_click_label`, `cua_tap`, `cua_verify`,
`cua_task`, `cua_workflow`, `cua_receipts_tail`, `cua_receipts_verify`, `cua_evidence`.
All declare the four MCP hints (`readOnlyHint`, `destructiveHint`, `idempotentHint`, `openWorldHint`);
mutating tools are never marked read-only. Tool names are frozen (backward compatible with gamacua 0.1.x).

## 8. Error codes (stable strings)

| code / `why` | meaning |
|---|---|
| `token` (`why:"auth"`) | missing/wrong token on a non-open command |
| `stale_observation` | screen changed since the observation the action was bound to; nothing executed |
| `no_visual_change` | action executed (or accepted) but screenshot sha did not change → `ok:false` |
| `no_visible_effect` | same class from older daemons (`effect` field) |
| `timeout` | per-command timeout (daemon stays alive; 20 s normal, 120 s heavy) |
| `reconcile_required` | task runner stopped after timeout; outcome reported in `detail.outcome` |
| `review_required` / `review_cancelled` | exact-call approval missing or denied |
| `denied` (`why: verb_denied/verb_not_allowed/app_denied/app_not_allowed/repeated_action`) | guard policy |
| `stale_observation` (task) | step `shot_sha` != current screenshot before send |
| `unknown command` | command not implemented by daemon/version |
| `not found` | `find`/OCR text not present |

## 9. Compatibility matrix

| component | Linux X11 | Windows Win32/UIA | notes |
|---|---|---|---|
| observe/screenshot/ocr/windows/find | yes | yes | OCR in-process (RapidOCR) |
| click/type/key with changed proof | yes | yes | coordinates in screenshot space |
| `expect_sha` preflight | yes | yes | advertised via `hello`/`caps` |
| `shell` / `run` | yes (token + `HC2_SHELL_ALLOW` optional) | Windows `run`; shell Linux-only | guard denies both by default |
| `click_id` (set-of-marks) | not in reference hc2d | via legacy daemons | keep sha binding when supported |
| fences/AT-SPI tree | legacy daemon | PowerShell UIA via legacy daemon | out of `hc2d` v1 scope |

## 10. Conformance

```bash
python3 hc2_selfcheck.py --json              # 9 read-only checks, temp daemon
python3 conformance.py --host 127.0.0.1 --port 7100 --token ~/.gama_hc_token
python3 gamacua_mcp.py --selftest            # contract/tool/schema check
python3 -m pytest -q                         # unit + protocol tests (see tests/)
python3 tools/score.py predictions_v7.json   # grounding claim
python3 cascade_repo/verify_all.py           # cascade components
```

## 11. Limits (honest boundary)

The daemon acts with the permissions of the account it runs under; restricting one interface does not
restrict the same effect through another (terminal vs browser vs clipboard). `shell`/`run` must be
disabled by policy on production targets. Grounding is a single-point ScreenSpot-Pro result with tuned
thresholds and a non-commercial component (KV-Ground-8B); it is not a held-out benchmark and not an
end-to-end agent. No CUA+ benchmark is claimed.
