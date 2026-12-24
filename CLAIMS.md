# Claims, and what backs each one

Archived bundle: DOI [10.5281/zenodo.24728505](https://doi.org/10.5281/zenodo.24728505) (concept 10.5281/zenodo.24728504) — the files below, plus `SHA256SUMS.json`.

Every number that appears in the README, on the website or in a model card is listed here with its status. The
status is not a judgement of the model; it is a statement about what a stranger can do with the artefact.

| # | claim | value | artefact | status |
|---|---|---|---|---|
| C1 | element-hit, ScreenSpot-Pro, full set | **85.71 %** (1,355/1,581) | `predictions_v7.json` + `tools/score.py`; listed as `GAMA-Cascade` on the [official leaderboard](https://gui-agent.github.io/grounding-leaderboard) (their file: avg 0.85705) | **evidenced** — rescored here, and independently recorded by the benchmark's own team |
| C2 | text targets | **92.9 %** (908/977) | same | **evidenced** |
| C3 | icon targets | **74.0 %** (447/604) | same | **evidenced** |
| C4 | real desktop, 40 tasks | **36/40 = 90.0 %** | `predictions_realscreen_40.json` + `tools/score.py` (rows converted from `cua_40_contabo.json` on HF) | **evidenced** — pixel-space points and boxes, rescored here |
| C5 | JSON validity on those 40 | 100 % (40/40) | `cua-bench-2026-11/cua_40_contabo.json` (`json_rate`) | **reckoned from the file**, not rescored by this repo |
| C6 | latency p50 5.44 s / p95 8.06 s | — | same file (`p50_ms`, `p95_ms`) | **as-recorded**, 2 MP service, single host |
| C7 | 8B single-shot, 400-item subset | 64.5 % (258/400) | `recorded/predictions_8b_400.as-recorded.json` (per-sample pred/gt/ok) | **as-recorded, not re-scorable here** — the points are in a normalised coordinate space and the file stores no image dimensions, so point-in-box cannot be recomputed without the original screenshots. Fix forward: every new prediction record carries `coord_space` and `image_size`. |
| C8 | 27B, full set | 71.73 % / 78.05 % (+50 % zoom), text 83.01/87.10, icon 53.48/63.41 | `predictions/sspro_27b_nozoom.jsonl`, `predictions/sspro_27b_zoom50.jsonl` + `tools/score.py` | **evidenced** — 1,581 rows each with `x`,`y`,`bbox` in image pixels (`coord_space: image_px`) and `image_size`; rescored here, values match the card |
| C9 | baselines, full set | Indeed-32B **82.61 %**, GUI-Owl-1.5-32B **81.09 %**, Indeed-8B **80.33 %**, KV-Ground-8B **80.20 %**, Qwen3.5-27B **77.48 %** | `predictions/sspro_indeed-ui-32b.jsonl`, `sspro_gui-owl-1-5-32b.jsonl`, `sspro_indeed-ui-8b.jsonl`, `sspro_kv-ground-8b.jsonl`, `sspro_qwen3-5-27b-stock.jsonl` + `tools/score.py` | **evidenced** — one file per model, 1,581 rows each, re-scored here. Correction: GUI-Owl was 80.86 % in the old table with no file behind it; the file says **81.09 %** (1,282/1,581), so 80.86 % is withdrawn |

## Rules this table enforces

1. A number in the README must appear here with a status.
2. `evidenced` means: the artefact is in this repository and `tools/score.py` reproduces the value.
3. `as-recorded` means the file exists but cannot be recomputed from it; the README must say so next to the number.
4. `card-reported` means it is on a model card and nothing else; the README may quote it only with that word.
5. `withdrawn` means it must not appear in any surface until an artefact exists.

## What would move C7 to evidenced

- C7: the OCI images or their dimensions for the 400-item subset, so the normalised points can be mapped back; or a
  re-run that writes `{"point": [x,y], "coord_space": "image_px", "image_size": [w,h]}` per row.

That is a GPU job (`docs/RERUN.md`), not documentation work. C8 used to be in this list and is now evidenced and in
`predictions/`; C9 came back from *withdrawn* the same way, by publishing the per-item rows instead of the aggregate.
