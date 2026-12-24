# gama-cua — one protocol, one repo: Human Compute + verified desktop actions + GUI grounding

[![license: MIT + Apache-2.0](https://img.shields.io/badge/license-MIT%20%2B%20Apache--2.0-blue.svg)](LICENSES.md)
[![protocol: gama-cua/1](https://img.shields.io/badge/protocol-gama--cua%2F1-informational)](PROTOCOL.md)
[![MCP stdio](https://img.shields.io/badge/MCP-stdio%202025--06--18-purple)](mcp_contract.json)

**gama-cua** unifies our computer-use stack into a single public repository and a single protocol
(`gama-cua/1`):

| layer | what | where |
|---|---|---|
| **Hands** — HC/2 daemon | one JSON-lines daemon (`hc2d.py`, Linux X11 + Windows Win32/UIA), token fail-closed, per-command timeout, screenshot-before/after `changed` proof, DPI scaling owned by the daemon | `hc2d.py`, `HC2_SPEC.md`, `conformance.py`, `hc2_selfcheck.py` |
| **Actions + proof** — MCP server (formerly `gamacua`) | 12 MCP tools over stdio, hash-chained receipt per action, read-only by default (`GAMACUA_ALLOW_ACTIONS=1`), guard policy (verbs/apps/loop), task runner, workflow replay with effect comparison, deterministic router and loop, offline chain verification | `gamacua_mcp.py` + `gamacua_*.py`, `mcp_contract.json` |
| **Eyes** — GUI grounding evidence | GAMA-Cascade: **1,355 of 1,581** ScreenSpot-Pro items, **85.71 % element-hit**, text 92.94 %, icon 74.01 %, zero parse errors — shipped predictions, 108-line stdlib scorer, seven component files and `verify_all.py` | `tools/score.py`, `predictions_v7.json`, `cascade_repo/`, `RESULTS.md`, `CLAIMS.md` |
| **Protocol** — one spec | HC/2 wire messages, MCP tool contract, receipt chain, observation-bound actions, reconciliation instead of replay, exact-call approvals, evidence-gated completion, per-model profiles | `PROTOCOL.md` |
| **Docs site** | static landing/protocol/quickstart (no CDN, no JS framework) | `docs/index.html`, `docs/HARNESS.md` |

The host workbench **GAMA Harness (GAMACODE)** consumes this repo as an MCP server
(`GAMA_EXTRA_MCP` / `mcp_add`); the **cua** repository remains the DOI-archived evidence locker for the
grounding benchmark. Migration notes: [MIGRATION.md](MIGRATION.md).

---

## The five controls (NVIDIA-NOCA-inspired, implemented here)

NVIDIA's NOCA (arXiv:2612.29645, Apache-2.0) separates *proposal* from *authority*: a model proposes,
deterministic code outside the model decides. gama-cua implements the five controls at the HC daemon
and MCP layers; every one is testable offline:

| control | rule | where / test |
|---|---|---|
| 1. **Separation of authority** | daemon refuses to start without a token (`--insecure-no-auth` is explicit, local-tests only); actions are read-only unless `GAMACUA_ALLOW_ACTIONS=1`; `Policy` defaults deny `shell`/`run`, allow-lists apps/verbs, loop guard; token files stay on the controller | `hc2d.py` (`main`, `handle`), `gamacua_guard.py`, `tests/test_guard.py` |
| 2. **Observation-bound actions** | every observation has a `sha`; when the daemon advertises `expect_sha`, the client prefixes `@<shot_sha> <cmd>`; `hc2d._act()` re-screenshots and refuses with `why:"stale_observation"` if the screen changed since the model looked (`changed:null`, nothing sent) | `hc2d.py:_act`, `gamacua_mcp.py:_bind`, `tests/test_hc2_binding.py` |
| 3. **Reconciliation, not replay** | the task runner writes an in-flight journal entry *before* dispatch; on `timeout` it never blindly retries — it takes a fresh screenshot, reports `timeout_not_applied` / `timeout_uncertain` and stops with `reconcile_required` | `gamacua_task.py:run_task`, `tests/test_task.py::test_timeout_is_reconciled_not_replayed` |
| 4. **Exact-call approvals** | review proposals carry `call_id` (hash of verb+args+before_sha) and `before_sha`; `approved=[call_id]` (or legacy step index) is required before any destructive step is sent; stale `shot_sha` steps stop with `stale_observation` | `gamacua_task.py:run_task`, `tests/test_task.py` |
| 5. **Evidence-gated completion** | `cua_evidence` (offline tool): a task is complete only if every requirement cites a recorded observation with a valid digest, there are no unresolved/uncertain actions, and no duplicate requirement ids; returns a deterministic `ledger_sha256` | `gamacua_evidence.py`, `tests/test_evidence.py` |

**Model profiles** (`gamacua_profiles.py`) add per-model compatibility data: coordinate space
(`image_px` vs `normalized_1000`), output parser/format, licence, evidence status. `to_image_px()`
converts a model point to screenshot pixels; the daemon owns the screenshot→physical DPI scaling
(the client does not scale again for `coord_space:"screenshot"` nodes — fixed double-scaling risk).
Unknown models are returned explicitly with `known:false`.

---

## MCP tools (12)

```
cua_observe(node)                      → screenshot sha, size, OCR text, window titles
cua_click_text(node, text)             → click + receipt (changed: true/false/null)
cua_click_id(node, element_id, sha)    → click a set-of-marks id (refuses on a stale sha where supported)
cua_click_label(node, text)            → click a text label found with OCR (DPI-scaled)
cua_tap(node, x, y)                    → click at screenshot coordinates
cua_type(node, text)                   → type + receipt
cua_verify(node, expect_text, wait_s)  → wait for the expected state
cua_task(node, steps, …)               → multi-step task: receipt per executed step, effect gate,
                                         guard policy, review / exact-call approval, in-flight journal
cua_workflow(node, path, action)       → show or replay a saved workflow; replay fails on divergence
cua_receipts_tail(n)                   → last n receipts (hash chain)
cua_receipts_verify()                  → verify the local receipt hash chain offline
cua_evidence(requirements, observations, unresolved) → offline evidence gate for "done"
```

The machine-readable promise is `mcp_contract.json` (generated from the same code the server serves):
`gamacua --contract`, `gamacua --write-contract`, `gamacua --selftest` (no daemon, no token, no network).
`--selftest` prints `{"ok": true, "tools": 12, "contract": "gamacua/1.0.0#…"}`.
Server name `io.github.gamai-io/gamacua` and the `gamacua` console script are kept for backward
compatibility with the PyPI/MCP registry entry.

---

## GUI grounding evidence (ScreenSpot-Pro)

Our best measured result in this portfolio, and the only one a stranger can recompute in one command
from shipped data: **1,355 of 1,581** ScreenSpot-Pro items, **85.71 % element-hit**, zero parse errors,
text **92.9 %**, icons **74.0 %**. The full claim ledger is [CLAIMS.md](CLAIMS.md); numbers are
[RESULTS.md](RESULTS.md).

```bash
git clone https://github.com/gamai-io/gama-cua && cd gama-cua
python3 tools/score.py predictions_v7.json          # → n=1581  element-hit 1355/1581 = 85.71%
python3 cascade_repo/verify_all.py                  # → SVE SE SLAZE (7 components + 1,581 rows)
(cd cascade_repo && python3 run_cascade.py --selftest)
python3 -m unittest discover -s tests -v            # claim-chain tests
```

State honestly what this is and is not:

- The 85.71 % is **not a held-out number**: cascade thresholds were tuned on ScreenSpot-Pro
  (split-half minimum 84.83 %); treat it as the best-case configuration of a grounding router.
- The cascade includes a **CC-BY-NC-SA** component (KV-Ground-8B): the composition is a report, not a
  commercially redistributable product. Model weights keep their own licences (see `docs/MODELS.md`).
- Grounding predicts **one point** on one screenshot; it is **not** an agent. No multi-monitor or
  fractional-DPI support. Real-desktop sanity run: 36/40 (n=40, pseudo-ground-truth).
- Prediction bundle DOI: [10.5281/zenodo.24728505](https://doi.org/10.5281/zenodo.24728505); cascade
  record DOI: [10.5281/zenodo.24899989](https://doi.org/10.5281/zenodo.24899989); concept DOI
  [10.5281/zenodo.24732631](https://doi.org/10.5281/zenodo.24732631).
- Per-model profiles (single models, components, licences) are in `gamacua_profiles.py` and
  `docs/MODELS.md`.

No end-to-end "CUA+ benchmark" is claimed.

---

## Install and run

```bash
pip install -e .                       # package gama-cua; console scripts: gamacua, gama-cua, gama-cua-daemon

# 1) start the HC/2 daemon on a target (Linux X11 or Windows) with a token
export GAMA_HC_TOKEN="$(cat ~/.gama_hc_token)"    # or HC2_TOKEN_FILE=/path/to/token
python3 hc2d.py --port 7100 --bind 127.0.0.1

# 2) self-checks (read-only, no desktop disturbance)
python3 hc2_selfcheck.py --json        # starts a temp daemon on a free port
python3 gamacua_mcp.py --selftest      # 12 tools, contract hash, no daemon/network
python3 gamacua_mcp.py --version        # gamacua 1.0.0

# 3) MCP client config (Claude Desktop / Cursor / GAMA Harness)
#    {"mcpServers":{"gamacua":{"command":"gamacua","env":{"GAMACUA_ALLOW_ACTIONS":"0"}}}}
#    read-only by default; set GAMACUA_ALLOW_ACTIONS=1 to allow clicks/typing
```

Transports: HC/2 daemon is JSON-lines over TCP (`{v:2, cmd, args, id, tok}` → `{id, ok, data, meta}`);
the MCP server is stdio and reaches nodes through the fleet bridge (`GAMACUA_FLEET`, default
`http://127.0.0.1:7200/fleet`) or a direct `host:port` in `gamacua_eval.py --direct`.
A legacy v1 line adapter (`shot_meta`, `ocr_fast`, `windows_json`, `size`, `tap x y`, `type_into "…"`,
`click_text "…"`, `wait_text "…"`, `wait_idle`, `shell …`) is kept for old daemons; new clients
should use HC/2 `v:2`.

### GAMA Harness integration

GAMACODE (gama-harness) consumes stdio MCP servers via `GAMA_EXTRA_MCP` and exposes `mcp_add` /
REST `/mcp/call`. Register gama-cua once:

```json
{"name": "gama-cua", "command": ["gamacua"],
 "env": {"GAMACUA_ALLOW_ACTIONS": "0", "GAMA_HC_TOKEN": "<token>"}}
```

See [docs/HARNESS.md](docs/HARNESS.md) for the full tool map, read-only vs action mode and the
`cua_evidence` verification flow. Static site: `docs/index.html` (GitHub Pages workflow included).

---

## Verify everything

| command | what it proves |
|---|---|
| `python3 -m pytest -q` | MCP/guard/task/workflow/router/eval/evidence/profiles + grounding claim tests |
| `python3 gamacua_mcp.py --selftest` | stdio MCP server lists 12 tools, schemas valid, contract hash matches |
| `python3 hc2_selfcheck.py --json` | 9 read-only checks against a temp daemon (auth refusal, caps, observe, timeout, unknown cmd) |
| `xvfb-run -a python3 -m pytest -q tests/test_hc2_binding.py` | observation-bound action (`stale_observation`), v1 aliases, token fail-closed |
| `python3 tools/score.py predictions_v7.json` | 1,355/1,581 = 85.71 % recomputed from per-item predictions |
| `python3 cascade_repo/verify_all.py` | component files and cascade decisions re-derived |
| `(cd cascade_repo && python3 run_cascade.py --selftest)` | six cascade branches |

---

## Layout

```
hc2d.py conformance.py hc2_selfcheck.py HC2_SPEC.md HC2_QUICKSTART.md   # HC/2 daemon + wire spec
gamacua_mcp.py gamacua_*.py mcp_contract.json server.json tests/         # MCP server + receipts + controls
tools/score.py predictions_v7.json predictions/ cascade_repo/ RESULTS.md CLAIMS.md docs/MODELS.md
                                                                         # GUI grounding evidence (ScreenSpot-Pro)
PROTOCOL.md docs/index.html docs/HARNESS.md                              # unified spec + site
.github/workflows/ci.yml .github/workflows/pages.yml                     # tests + GitHub Pages
```

## Licence

- **MIT** for the HC/2 daemon, MCP server, receipts and protocol/spec code (`LICENSE`).
- **Apache-2.0** for the grounding evidence bundle imported from `gamai-io/cua` (`LICENSE-APACHE-2.0`:
  `tools/`, `predictions*`, `cascade_repo/`, `RESULTS.md`, `CLAIMS.md`, `assets/`, `recorded/`,
  `docs/MODELS.md`, `docs/RERUN.md`, `tests/test_claims.py`).
- Model weights are not in this repo and keep their own licences; KV-Ground-8B is CC-BY-NC-SA
  (non-commercial). See `LICENSES.md` and `NOTICE`.

## Citation

Cite the concept DOI [10.5281/zenodo.24732631](https://doi.org/10.5281/zenodo.24732631) for the
grounding evidence, and this repository for the unified protocol/runtime (`CITATION.cff`).
