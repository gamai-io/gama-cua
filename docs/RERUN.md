# Re-running what is not yet evidenced

Two numbers are `as-recorded` or `card-reported` (see `CLAIMS.md`): the 8B 400-item run and the 27B full-set run.
This is the runbook that turns them into `evidenced`.

## Preconditions

- A GPU host with the adapter: `BH-Language-AI/lumi-vl-8b-cua` (base `Qwen3.5-9B`) or `BH-Language-AI/lumi-vl-27b-cua`
  (base `Qwen3.5-27B`), and the ScreenSpot-Pro images.
- The official harness `likaixin2000/ScreenSpot-Pro-GUI-Grounding` — the same one the cascade used.
- Disk: images ~1.5 GB; predictions ~1 MB per 1,600 rows.

## What the run must write

One JSONL row per item, and **no aggregate-only files**, because an aggregate cannot be rescored:

```json
{"id": "photoshop_macos_12", "point": [1203, 840], "coord_space": "image_px",
 "image_size": [3840, 2160], "bbox": [1180, 812, 1240, 868],
 "ui_type": "icon", "application": "photoshop", "raw": "{\"x\":1203,\"y\":840}",
 "latency_ms": 812}
```

`coord_space` and `image_size` are mandatory: their absence is exactly why the 8B file cannot be checked today.

## Then

```bash
python3 tools/score.py predictions_8b_400.json --json out.json
```

The number must match the card, or the card is wrong. Paste the result into `CLAIMS.md` with status `evidenced`, and
only then keep the number in the README.

## Do not

- Do not re-run the test split more than once and quote the better run; `results/README.md` keeps the counter.
- Do not rescale predictions silently. If the model ran on a resized image, record the resize.
