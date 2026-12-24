# The models behind the cascade

One line per model, with the number that belongs to it and what backs it. Status words follow `CLAIMS.md`:
**evidenced** (rescored in this repo), **card-reported** (model card only), **as-recorded** (file exists, not
rescorable).

| model | base | what it does | the number | status |
|---|---|---|---|---|
| [`gama-cascade-sspro`](https://huggingface.co/BH-Language-AI/gama-cascade-sspro) | composition | the cascade report: 27B + 32B UI + KV-Ground 8B, with the chosen point and its source per item | **1,355/1,581 = 85.71 %** (text 92.9 %, icon 74.0 %) | **evidenced** |
| [`lumi-vl-27b-cua`](https://huggingface.co/BH-Language-AI/lumi-vl-27b-cua) | Qwen3.5-27B + LoRA | single model, zoom pass optional | 71.73 % no zoom / **78.05 %** +50 % zoom (text 87.1 %, icon 63.4 %) | card-reported |
| [`lumi-vl-8b-cua`](https://huggingface.co/BH-Language-AI/lumi-vl-8b-cua) | Qwen3.5-9B + LoRA (the "8b" is historical) | single model; cascade zoom | 65.8 % single-shot (593-item dev shard), 70.8 % with cascade zoom | card-reported |
| [`bh-vision-1-8b`](https://huggingface.co/BH-Language-AI/bh-vision-1-8b) | Qwen2.5-VL-7B + LoRA | Bosnian documents, OCR and doc-QA | 58.6 % on 87 held-out real documents | card-reported |
| [`bh-speech-1-2b`](https://huggingface.co/BH-Language-AI/bh-speech-1-2b) | Whisper-large-v3 | Bosnian ASR | WER 14.83 % / CER 5.31 % on 925 frozen FLEURS clips | card-reported |

## Why the cascade is the one in the headline

It is the only artefact in this line where the per-item decision, the branch that produced it, and the scorer that
checks it all ship together. A single model's card number cannot be recomputed by a reader; the cascade's can.

## Naming

`lumi-vl-*` is the line name; `bh-vision-*` and `bh-agentmujo-*` are the Bosnian product names. They are not
interchangeable, and the "8b" in `lumi-vl-8b-cua` refers to the adapter size at the time, not the base model
(`Qwen3.5-9B`). Renaming is a nice-to-have; changing a model id breaks every link, so it waits for a major bump.
