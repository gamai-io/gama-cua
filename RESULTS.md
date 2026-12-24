# Results

**Official listing.** Submitted to the ScreenSpot-Pro team; the entry is `GAMA-Cascade` on the
[official leaderboard](https://gui-agent.github.io/grounding-leaderboard). Their results file
(`gui-agent/grounding-leaderboard/results/screenspot_pro.json`) records avg **0.85705**, text **0.92938**,
icon **0.74007** — the same three numbers this repository re-derives.

All values below are produced by `tools/score.py` from `predictions_v7.json` (1,581 rows), except where a row says
"card-reported". Re-run it before quoting anything.

## ScreenSpot-Pro, full set

| slice | n | hits | rate |
|---|---:|---:|---:|
| all | 1,581 | 1,355 | **85.71 %** |
| text | 977 | 908 | 92.94 % |
| icon | 604 | 447 | 74.01 % |

Per application (`--by application --min-n 30`): eveiws 100.00 % (50), powerpoint 95.12 % (82), photoshop 94.12 %
(51), matlab 92.47 % (93), excel 92.19 % (64), quartus 91.11 % (45), inventor 88.57 % (70), linux_common 88.00 %
(50), pycharm 84.62 % (78), blender 84.51 % (71), android_studio 83.75 % (80), premiere 82.69 % (52), davinci
79.55 % (44), oracle 70.97 % (62), illustrator 70.97 % (31), macos_common 70.77 % (65), autocad 73.53 % (34),
fruitloops 63.16 % (57).

## Router sources

| source | rows | share |
|---|---:|---:|
| `27b_crops_agree` | 834 | 52.8 % |
| `32b_crops_agree` | 331 | 20.9 % |
| `som_agrees_32b` | 282 | 17.8 % |
| `kv8b_fallback` | 100 | 6.3 % |
| `som_pace_dip` | 34 | 2.2 % |

## Real desktop (not ScreenSpot-Pro)

| metric | value | artefact |
|---|---|---|
| element hit | 36/40 = **90 %** | `cua-bench-2026-11/cua_40_contabo.json` (rows with gt/pred/ok) |
| JSON validity | **100 %** | same |
| latency | p50 **5.44 s**, p95 8.06 s | same, at **2 MP** (`LUMI_MAX_PIXELS=2097152`) |

## Baselines on the same 1,581 items (evidenced 2026-12-01)

Same harness, same protocol, same annotations. One per-item file per model in `predictions/`; each row has `x`, `y`,
`bbox`, `img_size` and `correct`, so `tools/score.py` reproduces the number without trusting us.

| model | element-hit | text | icon | file |
|---|---|---|---|---|
| `intelligence-indeed/Indeed-UI-32B` | **82.61 %** (1,306) | 90.48 % | 69.87 % | `predictions/sspro_indeed-ui-32b.jsonl` |
| `mPLUG/GUI-Owl-1.5-32B-Instruct` | **81.09 %** (1,282) | 89.56 % | 67.38 % | `predictions/sspro_gui-owl-1-5-32b.jsonl` |
| `intelligence-indeed/Indeed-UI-8B` | **80.33 %** (1,270) | 89.15 % | 66.06 % | `predictions/sspro_indeed-ui-8b.jsonl` |
| `vocaela/KV-Ground-8B-BaseGuiOwl1.5` | **80.20 %** (1,268) | 89.25 % | 65.56 % | `predictions/sspro_kv-ground-8b.jsonl` |
| `Qwen/Qwen3.5-27B` (stock) | **77.48 %** (1,225) | 86.49 % | 62.91 % | `predictions/sspro_qwen3-5-27b-stock.jsonl` |
| our 27B, no zoom / +50 % zoom | **71.73 %** / **78.05 %** | 83.01 / 87.10 | 53.48 / 63.41 | `predictions/sspro_27b_nozoom.jsonl`, `sspro_27b_zoom50.jsonl` |

GUI-Owl was **80.86 %** in the earlier aggregate; the per-item file says 81.09 %, so the old figure is withdrawn.
Its single parse failure is stored as `x=-1, y=-1` with `parse_ok: false` and counts as a miss.

## Withdrawn

- 27B "67.9 % / 74.5 %" — stale; the model card reports 71.73 % / 78.05 % on the full 1,581, now with per-item files.
- cascade "83.18 %" — no predictions file, no definition.
- "stock base 65.2 %" — a vendor figure, not a run of ours.
- baseline "GUI-Owl 80.86 %" — replaced by the re-scorable 81.09 % above.

## Provenance

`predictions_v7.json` is the file published with `BH-Language-AI/gama-cascade-sspro` (324,875 bytes). Each row
carries `id`, `ui_type`, `application`, `x`, `y`, `bbox`, `correct`, `source`, `img_size`. The `correct` flag is
not trusted: `tools/score.py` recomputes point-in-box and reports any disagreement (currently 0 of 1,581).
