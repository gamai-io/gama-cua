#!/usr/bin/env python3
"""Score a CUA predictions file: element-hit rate, per UI type, per app, and the stored-flag check.

    python3 tools/score.py v7_predictions.json
    python3 tools/score.py v7_predictions.json --by app --json out.json

Input is one JSON object per line or a JSON array; each record needs:

    {"id": "...", "ui_type": "text|icon", "application": "...",
     "x": 1944.1, "y": 1516.0, "bbox": [x1, y1, x2, y2], "correct": false}

`correct` is optional. When present it is compared against the point-in-bbox result, and any disagreement is
reported — a stored flag that does not match the geometry is the cheapest bug to hide and the easiest to catch.

Stdlib only. No ground truth is computed from anything but the record itself, so a reader can re-run this on the
shipped predictions and get the same table.
"""
from __future__ import annotations

import argparse
import json
import sys


def load(path: str) -> list[dict]:
    with open(path, encoding="utf-8") as fh:
        text = fh.read().lstrip()
    if text.startswith("["):
        return json.loads(text)
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def hit(record: dict, pad: float = 0.0) -> bool:
    box = record.get("bbox") or []
    if len(box) != 4:
        raise ValueError("%s: bbox must have four numbers" % record.get("id"))
    x1, y1, x2, y2 = (float(v) for v in box)
    if pad:
        dx, dy = (x2 - x1) * pad, (y2 - y1) * pad
        x1, y1, x2, y2 = x1 - dx, y1 - dy, x2 + dx, y2 + dy
    x, y = float(record["x"]), float(record["y"])
    return x1 <= x <= x2 and y1 <= y <= y2


def rate(rows: list[dict], pad: float) -> dict:
    if not rows:
        return {"n": 0, "hits": 0, "acc": None}
    hits = sum(1 for r in rows if hit(r, pad))
    return {"n": len(rows), "hits": hits, "acc": round(hits / len(rows), 4)}


def summarise(rows: list[dict], pad: float) -> dict:
    mismatch = [r.get("id") for r in rows
                if "correct" in r and bool(r["correct"]) != hit(r, pad)]
    out = {"overall": rate(rows, pad),
           "stored_flag_mismatches": len(mismatch),
           "mismatch_ids": mismatch[:10]}
    for field in ("ui_type", "application"):
        groups: dict[str, list[dict]] = {}
        for row in rows:
            groups.setdefault(str(row.get(field) or "?"), []).append(row)
        out["by_" + field] = {k: rate(v, pad) for k, v in sorted(groups.items())}
    if any("source" in r for r in rows):
        groups = {}
        for row in rows:
            groups.setdefault(str(row.get("source") or "?"), []).append(row)
        out["by_source"] = {k: rate(v, pad) for k, v in sorted(groups.items())}
    if all("img_size" in r for r in rows):
        out["screens"] = sorted({tuple(r["img_size"]) for r in rows})
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("predictions")
    parser.add_argument("--pad", type=float, default=0.0,
                        help="expand the ground-truth box by this fraction of its size")
    parser.add_argument("--by", choices=("ui_type", "application", "source"), default=None)
    parser.add_argument("--min-n", type=int, default=20,
                        help="print 'n too small' below this, instead of a rate")
    parser.add_argument("--json", default=None)
    args = parser.parse_args()

    rows = load(args.predictions)
    report = summarise(rows, args.pad)
    overall = report["overall"]
    print("predictions: %s" % args.predictions)
    print("n=%d  element-hit %d/%d = %.2f%%" % (overall["n"], overall["hits"], overall["n"],
                                                (overall["acc"] or 0) * 100))
    if report["stored_flag_mismatches"]:
        print("WARNING: %d stored `correct` flags disagree with the geometry: %s"
              % (report["stored_flag_mismatches"], ", ".join(report["mismatch_ids"])))
    group = args.by or "ui_type"
    print("\n%-28s %6s %8s %8s" % (group, "n", "hits", "rate"))
    for key, row in report["by_" + group].items():
        if row["n"] < args.min_n:
            print("%-28s %6d %8d %8s" % (key, row["n"], row["hits"], "n too small"))
        else:
            print("%-28s %6d %8d %7.2f%%" % (key, row["n"], row["hits"], row["acc"] * 100))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=1, sort_keys=True)
        print("\njson: %s" % args.json)
    return 0 if not report["stored_flag_mismatches"] else 1


if __name__ == "__main__":
    sys.exit(main())
