# Migration to gama-cua 1.0.0

`gama-cua` is the canonical home of our HC/CUA stack. Three repositories were unified:

| previous repo | what moved | status after 1.0.0 |
|---|---|---|
| `gamai-io/hc2` | `hc2d.py`, `HC2_SPEC.md`, `conformance.py`, `hc2_selfcheck.py`, `QUICKSTART.md` → `HC2_QUICKSTART.md` | kept as legacy/tag `v0.1.0`; README points here |
| `gamai-io/gamacua` | `gamacua_mcp.py`, `gamacua_*.py`, `tests/`, `demo/`, `mcp_contract.json`, `server.json`, `DAEMON_*.md`, `WINDOWS_TESTS.md` (includes local 0.2.1 work: `cua_task`, `cua_workflow`, guard/loop/router/contracts/eval) | kept for PyPI `gamacua` 0.1.8 and MCP registry `io.github.gamai-io/gamacua`; README points here |
| `gamai-io/cua` | grounding evidence (`tools/`, `predictions*`, `cascade_repo/`, `RESULTS.md`, `CLAIMS.md`, `docs/MODELS.md`, `docs/RERUN.md`, `tests/test_claims.py`) | kept as DOI-archived evidence locker; README links here |

## Compatibility promises

- MCP tool names `cua_*` unchanged; 11 old names kept, `cua_evidence` added (12 total).
- MCP server name `io.github.gamai-io/gamacua`, stdio transport, `mcp_contract.json` structure and
  `protocolVersion 2025-06-18` unchanged; contract id is now `gamacua/1.0.0`.
- Console scripts: `gamacua` (unchanged) + `gama-cua` + `gama-cua-daemon`.
- Receipt file `~/.gamacua/receipts.jsonl` and its 32-hex hash chain unchanged; `cua_receipts_verify`
  still verifies old receipts. New task receipts use the structured 64-hex chain in `gamacua_contracts.py`.
- HC/2 wire `v:2` unchanged; v1 line adapter kept and extended (`ocr_fast`, `windows_json`, `wait_text`,
  `wait_idle`, `@<sha>` observation prefix).
- **Breaking change:** `hc2d.py` now refuses to start without a token (exit 2). Set `GAMA_HC_TOKEN`,
  `HC2_TOKEN_FILE` or `~/.gama_hc_token`; local tests may pass `--insecure-no-auth` or
  `HC2_INSECURE_NO_AUTH=1`. `CAPS` no longer advertises a handler-less `receipt` command.
- Removed: stale `mcpb/` bundle (0.1.4, 8 tools), `patch_*.py`/`fix_click_text.py`/`hc_hardening_patch.py`
  scratch scripts, `.bak_*` daemon backups.

## Next steps

- Grounding benchmark evidence remains citable via concept DOI `10.5281/zenodo.24732631`
  (record `10.5281/zenodo.24899989` for the cascade bundle).
- Publish `gama-cua` to PyPI with this repo's release workflow (tag == `VERSION`).
