# QUICKSTART — download it, run it, check it

This repository is **not a model**: it has no weights (`0 B`). It is the measurement report,
the decision rule, and the per-item predictions of the GAMA Cascade on ScreenSpot-Pro.
`from_pretrained()` will never work on it. What you download here is the evidence;
the models you run are three public grounders, listed below.

Three things you can do, in increasing effort:

| # | what | time | needs GPU |
|---|---|---|---|
| 1 | check every number we publish | 1 min | no |
| 2 | run the decision rule on your own component points | seconds | no |
| 3 | re-run the grounders from scratch on 1.581 screenshots | hours | yes |

---

## 1. Check every number (no GPU, no data)

```bash
git clone https://huggingface.co/BH-Language-AI/gama-cascade-sspro
cd gama-cascade-sspro
python3 verify_all.py      # exit 0 only if everything matches
```

It recomputes, from the geometry alone (no stored `correct` flag is trusted):

- all seven component files against `predictions/SUMMARY.json`
  (27B 71.73 / 78.05, Indeed-32B 82.61, Indeed-8B 80.33, KV-Ground-8B 80.20,
  GUI-Owl-32B 81.09, Qwen3.5-27B stock 77.48),
- the cascade itself: **85.71 %** (1.355/1.581), text 92.94 %, icon 74.01 %,
- every point inside its screenshot, and the published decision-source distribution
  (834 / 331 / 282 / 100 / 34),
- that the decisions taken from a component file are the same point as in that file:
  **331/331 and 100/100 identical**, 27B within 2 px for 58.3 % of its 834 items
  (the shipped `sspro_27b_zoom50.jsonl` is a separate pass, not the exact crop vector).

The decision rule itself has a branch test that needs no data:

```bash
python3 run_cascade.py --selftest     # 8 cases, every branch, SELFTEST OK
```

## 2. Run the rule on your own points

Input is JSONL, one object per line, all points in **pixels** of the same screenshot:

```json
{"id": "screen_0", "W": 3840, "H": 2160,
 "a_crops":  [[1920,1080],[1915,1085],[1925,1075],[1918,1082]],
 "b_pair":   [[1918,1082],[1922,1078]],
 "c_point":  [1900,1100],
 "som_point": null, "pace_full": -0.5, "pace_zoom": -0.7}
```

```bash
python3 run_cascade.py --items items.jsonl --out preds.jsonl
python3 verify.py --predictions preds.jsonl      # only for the shipped file
```

`a_crops` = our 27B on crops 1.00 / 0.70 / 0.50 / 0.35 (index 2 is the reference point),
`b_pair` = Indeed-UI-32B on crops 0.50 / 0.70, `c_point` = KV-Ground-8B at zoom 50,
`som_point` = the Set-of-Mark choice of the 32B judge, `pace_full` / `pace_zoom` = PACE
confidence (log scale) of the coordinate digits on the full image and on the zoom pass.
Fields may be `null`; the rule degrades in the documented order
(27B agree → 32B agree → KV → 32B fallback, then the SoM layer).

The zoom that makes the crops worth it (mandatory resize back to the original size):

```python
crop = img.crop((x0, y0, x0 + int(W * 0.5), y0 + int(H * 0.5)))
crop = crop.resize((W, H), Image.BICUBIC)
p2 = ground(crop, instruction)
point = (x0 + p2.x * W * 0.5, y0 + p2.y * H * 0.5)
```

## 3. Re-run the grounders from scratch

Downloads (weights live in their own repos, not here):

| role | repo | size | license |
|---|---|---|---|
| A — our 27B LoRA | [`BH-Language-AI/lumi-vl-27b-cua`](https://huggingface.co/BH-Language-AI/lumi-vl-27b-cua) (adapter r64, 1.28 GB) on [`Qwen/Qwen3.5-27B`](https://huggingface.co/Qwen/Qwen3.5-27B) | ~55 GB + 1.3 GB | Apache-2.0 |
| B — Indeed-UI-32B | [`intelligence-indeed/Indeed-UI-32B`](https://huggingface.co/intelligence-indeed/Indeed-UI-32B) | ~64 GB | Apache-2.0 |
| C — KV-Ground-8B | [`vocaela/KV-Ground-8B-BaseGuiOwl1.5-0315`](https://huggingface.co/vocaela/KV-Ground-8B-BaseGuiOwl1.5-0315) | ~17 GB | **CC-BY-NC-SA — not for commercial use** |

The single-model harness we used is shipped inside the LoRA repo as `eval_official.py`
(smart_resize factor 32, greedy, `enable_thinking=False`, writes `coord_space` and `img_size`
into every row); `zoom_cascade.py` next to it is the one-image demo of the zoom.

```bash
# A) our 27B LoRA, no zoom and zoom 50 — should reproduce 71.73 % and 78.05 %
python3 eval_official.py --base Qwen/Qwen3.5-27B \
    --adapter BH-Language-AI/lumi-vl-27b-cua --manifest sspro_manifest.json \
    --images-dir sspro/images --zoom none  --out preds/27b_nozoom.jsonl
python3 eval_official.py --base Qwen/Qwen3.5-27B \
    --adapter BH-Language-AI/lumi-vl-27b-cua --manifest sspro_manifest.json \
    --images-dir sspro/images --zoom pred  --out preds/27b_zoom50.jsonl

# B) Indeed-UI-32B with zoom 50 — should reproduce 82.61 %
python3 eval_official.py --base intelligence-indeed/Indeed-UI-32B \
    --manifest sspro_manifest.json --images-dir sspro/images --zoom pred \
    --out preds/indeed32b_zoom50.jsonl

# score anything
python3 score.py preds/indeed32b_zoom50.jsonl
```

## What is reproducible, and what is not — read this before citing us

Reproducible from the files in this repository:

- **85.71 % and every sub-number** of the cascade, from `v7_predictions.json`
  (geometry, 1.581 rows, `verify_all.py`).
- **All seven component numbers**, each from its own 1.581-row file.
- **The decision rule**, branch by branch (`--selftest`), and its output on new inputs.

Not reproducible from this repository:

- **The exact selection inputs of the release run.** The 4-crop vectors, the SoM points and
  the PACE confidences were not stored; `v7_predictions.json` keeps only the chosen point and
  the name of the branch that produced it. Re-deriving the selection therefore needs the three
  grounders re-run (A/B/C above) plus the SoM judge and PACE scores, which are **not published
  as code** here. 431 of the 1.581 points (32B and KV branches) are bit-identical to the
  published component files, so the selection is checkable end to end on 27.3 % of the items;
  the other 72.7 % rest on the shipped per-item file alone.
- **The split-half table** (mean 86.00 %, min 84.83 %) — it was computed over the same
  1.581 items with re-drawn thresholds and is not re-derivable from a single prediction file.

We would rather say this plainly than let a reader discover it. If you need a full re-run
with the selection inputs stored, open an issue and we will publish the crop/SoM/PACE table
for the next run.
