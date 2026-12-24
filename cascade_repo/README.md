---
base_model: [Qwen/Qwen3.5-27B, intelligence-indeed/Indeed-UI-32B, vocaela/KV-Ground-8B-BaseGuiOwl1.5-0315]
library_name: transformers
license: apache-2.0
language: [bs, hr, sr, en]
tags: [cua, gui-grounding, computer-use, screen-spot-pro, cascade, model-composition, benchmark]
pipeline_tag: image-text-to-text
---
> **Ogledala / mirrors:** GitCode (AtomGit), CSDN i slični sajtovi automatski miroruju ovaj repo.
> Zvanična i jedina ažurirana verzija je ovdje na Hugging Face-u; kartice na ogledalima se ne ažuriraju
> (pa ispravke, npr. tokenizer od 2026-12-05, tamo mogu izostati).


# ScreenSpot-Pro — our results, everything measured

This is the measurement report of the **GAMA Cascade** system on the ScreenSpot-Pro benchmark,
together with the decision rule and the per-item predictions.
The goal of the document: that everyone can **verify every number** from the attached files,
without having to trust our word.

> **This repository has no weights — 0 B of model.** It is evidence, not a checkpoint:
> `from_pretrained()` will not work on it. The system is three public grounders plus a rule;
> the weights you download are
> [`BH-Language-AI/lumi-vl-27b-cua`](https://huggingface.co/BH-Language-AI/lumi-vl-27b-cua) (our 27B LoRA, Apache-2.0),
> [`intelligence-indeed/Indeed-UI-32B`](https://huggingface.co/intelligence-indeed/Indeed-UI-32B) (Apache-2.0) and
> [`vocaela/KV-Ground-8B-BaseGuiOwl1.5-0315`](https://huggingface.co/vocaela/KV-Ground-8B-BaseGuiOwl1.5-0315)
> (**CC-BY-NC-SA — no commercial use**).
> Run-and-check instructions, with the commands and the honest limits: **[`QUICKSTART.md`](QUICKSTART.md)**.

> **On the official leaderboard.** The submission was sent to the ScreenSpot-Pro team and the entry
> **`GAMA-Cascade`** is on the [official leaderboard](https://gui-agent.github.io/grounding-leaderboard). Their file
> `results/screenspot_pro.json` records avg **0,85705**, text **0,92938**, icon **0,74007** — the same three numbers that
> are recalculated here from the attached predictions. This is the first time our number stands in someone else's dataset.

> **What we claim, and what we do not.** We claim: *on our run of the official ScreenSpot-Pro
> evaluator, the system achieved 85,71 % (1.355/1.581), with the configuration described below.*
> We do not claim that we are "#1" nor that it is a world record — the difference to the publicly published
> numbers (85,1 / 85,33) is within the confidence interval, and our split-half minimum
> (84,83 %) is below them.

## 1. Protocol

- **Evaluator**: `likaixin2000/ScreenSpot-Pro-GUI-Grounding` (official harness, Qwen-VL path)
- **Annotations**: 1.581 (977 text, 604 icon), `img_size` from the manifest
- **Preprocessing**: native `max_pixels=1e8`, `smart_resize(factor=32)`, `min_pixels=32×32`
- **Decoding**: greedy (`do_sample=False`), `enable_thinking=False`
- **Metric**: inclusive `point-in-bbox` **without tolerance**
- **Parse fail**: **0** (err=0 on all 1.581)
- **Hardware**: LUMI-G, 8× AMD MI250X (64 GB/GCD), bf16

## 2. Reproductions of public models (same harness, same 1.581)

| model | published | **our measurement** | Δ |
|---|---|---|---|
| Indeed-UI-32B + zoom 50 % | 82,7 % | **82,61 %** | −0,09 |
| Indeed-UI-8B + zoom 50 % | 81,0 % | **80,33 %** | −0,67 |
| KV-Ground-8B + zoom 50 % | 80,5 % | **80,20 %** | −0,30 |
| GUI-Owl-1.5-32B + zoom 50 % | 80,3 % | **80,86 %** | +0,56 |
| Qwen3.5-27B (stock) + zoom 50 % | — | **77,48 %** | — |

Δ ≤ 0,67 pp in both directions → the harness measures the same as the authors.

> **The baseline table was returned as evidence (2026-12-01).** For all five models an individual file (1.581 rows) was published in [`gamai-io/cua/predictions`](https://github.com/gamai-io/cua/tree/main/predictions); `python3 tools/score.py` on them gives the same numbers. Correction: GUI-Owl is **81,09 %**, not 80,86 % — the old number had no file and has been withdrawn. Status: `CLAIMS.md` C9 = evidenced.

## 3. Our model

| | avg | text | icon |
|---|---|---|---|
| Qwen3.5-27B stock + zoom 50 % (evidenced) | 77,48 % | 86,49 % | 62,91 % |
| **+ our LoRA (r64, 320 steps)** — evidenced | **78,05 %** | 87,10 % | 63,41 % |
| Qwen3.5-27B stock, **without** zoom | **71,73 %** (evidenced) | 83,01 % | 53,48 % |

**Zoom recipe** (gives +6,3 pp over the zoom without resize):

```python
crop = img.crop((x0, y0, x0 + int(W*0.5), y0 + int(H*0.5)))
crop = crop.resize((W, H), Image.BICUBIC)      # OBAVEZNO: resize_to_origin
p2 = ground(crop, instruction)
point = (x0 + p2.x * W * 0.5, y0 + p2.y * H * 0.5)
```

Without `resize` the model gets 4× fewer pixels → the zoom "narrows the frame" instead of increasing
the effective resolution (+2,5 pp instead of +6,3 pp).

## 4. GAMA Cascade — results

| version | avg | text | icon | addition |
|---|---|---|---|---|
| v5 | 84,63 % | 91,4 % | 73,7 % | gate on self-disagreement |
| v6 | 85,58 % | 92,7 % | 74,0 % | + SoM (32B judge) |
| **v7** | **85,71 %** | **92,9 %** | **74,0 %** | + PACE (logprob of the digits) |

**Split-half ×20** (thresholds chosen on one half, measured on the other):
**v7: mean 86,00 %, min 84,83 %** · v6: mean 85,85 %, min 84,70 %.
v7 ≥ v6 in **20/20** splits.

**Distribution of the decision source** (v7, 1.581 items):

| source | items |
|---|---|
| our 27B — the 4 crops agree | 834 |
| Indeed-32B — the 2 crops agree | 331 |
| SoM (32B judge) agrees with 32B | 282 |
| KV-Ground-8B fallback | 100 |
| SoM because PACE dropped | 34 |

## 5. How the gate works

```
1. our 27B on 4 crops (1,0 / 0,70 / 0,50 / 0,35):
   all 4 agree within ≤ 5/1000            -> our point
2. otherwise Indeed-32B on 2 crops (0,50 / 0,70):
   they agree within ≤ 10/1000                 -> 32B point
3. otherwise                                -> KV-Ground-8B
4. SoM: in the crop around the candidate we mark points (a dot on the target + a numbered badge
   with a leader line), we ask the 32B which number is the target.
   - if the SoM choice agrees with the 32B (≤5/1000)          -> SoM point
   - ako PACE (konfidencija koordinatnih cifara) padne
     for >0,15 log units from the full image at zoom       -> SoM point
```

**PACE** = weighted average of the logprob of the coordinate digits (the weight grows with the place
value: hundreds > tens > ones). AUROC for accuracy: **0,777** on 400
(correct −0,50 vs incorrect −0,74).

## 6. Verification — one command, no GPU

```bash
git clone https://huggingface.co/BH-Language-AI/gama-cascade-sspro && cd gama-cascade-sspro
python3 verify_all.py      # exit 0 only if every number below matches
python3 run_cascade.py --selftest   # the decision rule, branch by branch
```

`verify_all.py` recomputes, from the geometry alone (no stored `correct` flag is trusted):

| check | expected |
|---|---|
| seven component files vs `predictions/SUMMARY.json` | 71.73 · 78.05 · 82.61 · 80.33 · 80.20 · 81.09 · 77.48 |
| the cascade from `v7_predictions.json` | **85.71 %** (1.355/1.581), text 92.94 %, icon 74.01 % |
| points inside the screenshot | 0 outside |
| decision sources | 834 / 331 / 282 / 100 / 34 |
| 32B and KV decisions vs their component files | 331/331 and 100/100 **identical** |

### What is reproducible here, and what is not

Reproducible: the final number and its sub-numbers, all seven component numbers,
and the rule itself. Not reproducible from this repository: the *exact selection inputs*
of the release run — the 4-crop vectors, the SoM points and the PACE confidences were not
stored, so `v7_predictions.json` keeps only the chosen point and the branch that produced it.
431 of 1.581 decisions (32B + KV branches, 27.3 %) are bit-identical to the published
component files; the rest rest on the per-item file alone. The 27B zoom file matches the
27B decisions within 2 px for 58.3 % of their 834 items because it is a separate pass.
A full re-derivation from screenshots needs the three grounders re-run plus the SoM/PACE
layer, which is not published as code. Details and exact commands: **[`QUICKSTART.md`](QUICKSTART.md)**.

## 6b. Files in this repository

| file | what it is |
|---|---|
| `v7_predictions.json` | 1.581 rows: chosen point, bbox, `img_size`, decision source |
| `cascade.py` | the decision rule (~70 lines), no dependencies |
| `run_cascade.py` | applies the rule to your points; `--selftest` covers every branch |
| `verify.py` | old single-file check (kept: it is what the Zenodo record describes) |
| `verify_all.py` | the full check: components + cascade + consistency |
| `score.py` | the point-in-bbox scorer used for every number |
| `predictions/*.jsonl` | seven 1.581-row component files + `SUMMARY.json` |
| `QUICKSTART.md` | download, run, and what cannot be reproduced |

## 7. Limitations

- **Point-in-bbox ≠ usability.** A point inside the box does not guarantee that the click would do
  the right thing in the application.
- **Icons are weak**: 74,0 % against 92,9 % on text. The entire gap is here.
- **Component licenses**: Indeed-UI (Apache-2.0), KV-Ground (**CC-BY-NC-SA**),
  GUI-Owl (Apache-2.0), Qwen3.5 (Apache-2.0). The full cascade with KV-Ground should **not**
  be used commercially; the Apache-only variant is in the making.
- **Thresholds** (5, 10, 0,15) are chosen on this benchmark. The split-half shows that
  they are stable (v7 ≥ v6 in 20/20), but that is not an independent evaluation on a new test.
- **No contamination**: the ScreenSpot-Pro images were used neither for training nor for
  training the judge. The training is on GroundCUA (public dataset) + our Windows a11y
  data.

## 8. What did not make it in

Everything we tried and measured to **not help** stays internal. Here is only
what works and what you can reproduce from the attached files.

## Evaluation and citation

The GUI-grounding benchmark behind our computer-use line is published with per-item predictions and a scorer:
`cua` — ScreenSpot-Pro **1,355/1,581 = 85.71 %**, DOI [10.5281/zenodo.24732632](https://doi.org/10.5281/zenodo.24732632)
(repository: https://github.com/gamai-io/cua).

Signed-action evidence for agents: `gama-mandate` 1.0.58, DOI
[10.5281/zenodo.24732646](https://doi.org/10.5281/zenodo.24732646).

Every benchmark number we publish carries a command, a file or the word *card-reported*; numbers we could not
reproduce are listed as withdrawn in `cua/CLAIMS.md`.
