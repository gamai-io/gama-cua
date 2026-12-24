# Changelog

## 1.0.0 — 2026-12-24 (unified `gama-cua`)

First release of the monorepo merging `gamai-io/hc2`, `gamai-io/gamacua` (local 0.2.1 work) and the
grounding evidence from `gamai-io/cua` v1.2.0 under one protocol (`gama-cua/1`, `PROTOCOL.md`).

### Added
- **NOCA-inspired controls** implemented and tested:
  - observation-bound actions: `expect_sha` / `@<shot_sha>` prefix; daemon refuses stale screens with
    `why:"stale_observation"` before acting (`hc2d._act`, `gamacua_mcp._bind`, `gamacua_task` step `shot_sha`);
  - reconciliation instead of replay: in-flight `journal`, `reconcile_required` with
    `timeout_not_applied` / `timeout_uncertain` / `timeout_unknown`; no blind resend on timeout;
  - exact-call approvals: review proposals carry `call_id` + `before_sha`; `approved=[call_id]`;
  - evidence-gated completion: new offline MCP tool `cua_evidence` + `gamacua_evidence.py`;
  - separation of authority hardening: HC/2 daemon fails closed without a token (exit 2 unless
    `--insecure-no-auth`), constant-time token compare, `GAMA_HC_TOKEN` fallback, `fs_ls` deny-list;
    guard `allow_apps` fail-closed when the app is unknown; `cua_task` always builds a `Policy`.
- `gamacua_profiles.py`: per-model compatibility registry (coord space `image_px` / `normalized_1000`,
  parser/format, licence, evidence, non-commercial flag) with `to_image_px` / `to_normalized_1000`.
- `PROTOCOL.md` (gama-cua/1) superseding HC2_SPEC + DAEMON_CONTRACT for normative semantics;
  `docs/index.html` static site; `docs/HARNESS.md` (GAMA Harness MCP integration).
- CI workflow (pytest + selftest + hc2 selfcheck/conformance + grounding scorer) and GitHub Pages workflow.
- 12th MCP tool `cua_evidence`; contract regenerated as `gamacua/1.0.0` (`tools_sha256` updated).

### Fixed
- `gamacua_loop.py` imports the bundled `gamacua_router` (was hardcoded `/root/gamaos`); `gamacua_router.py`
  and `gamacua_eval.py` no longer require host paths.
- Packaging: all modules listed in `pyproject.toml` (`py-modules`), console scripts `gamacua`,
  `gama-cua`, `gama-cua-daemon`.
- HC/2 protocol drift with the MCP client: v1 aliases `ocr_fast`, `windows_json`, `wait_text`,
  `wait_idle`, JSON-string unquoting for `type_into` / `click_text` / `wait_text`, flat `scale`/`physical`
  in v1 `size`, `coord_space:"screenshot"` + `expect_sha:true` advertised via `hello`/`caps`.
- Double DPI scaling: MCP client does not pre-scale coordinates for `coord_space:"screenshot"` nodes.
- Removed stale `mcpb/` duplicate (0.1.4, 8 tools) and host-only scratch/backup files.
- `CITATION.cff` licence corrected (grounding bundle is Apache-2.0; unified repo is MIT + Apache-2.0).

## Legacy history

See `git log` of `gamai-io/gamacua` 0.1.0–0.1.8 and local 0.2.1 work (now included here), and
`gamai-io/hc2` v0.1.0–v0.1.1, and `gamai-io/cua` v1.0.0–v1.2.0.
