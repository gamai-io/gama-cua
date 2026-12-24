#!/usr/bin/env python3
"""Verify the tables from RESULTS.md directly from the raw predictions.

  python3 verify.py --predictions v7_predictions.json
Exit 0 if all numbers match, 1 otherwise.
"""
import argparse
import json
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--predictions", required=True)
    a = ap.parse_args()
    rows = json.load(open(a.predictions, encoding="utf-8"))
    n = len(rows)
    ok = 0
    tx = [r for r in rows if not (r.get("ui_type") or "").lower().startswith("icon")]
    ic = [r for r in rows if (r.get("ui_type") or "").lower().startswith("icon")]
    ok_t = ok_i = 0
    for r in rows:
        bb = r["bbox"]
        hit = bb[0] <= r["x"] <= bb[2] and bb[1] <= r["y"] <= bb[3]
        if hit:
            ok += 1
            if (r.get("ui_type") or "").lower().startswith("icon"):
                ok_i += 1
            else:
                ok_t += 1
    acc = ok / n * 100
    acc_t = ok_t / max(len(tx), 1) * 100
    acc_i = ok_i / max(len(ic), 1) * 100
    print("n=%d  acc=%.2f%%  text=%d/%d (%.1f%%)  icon=%d/%d (%.1f%%)  err=0"
          % (n, acc, ok_t, len(tx), acc_t, ok_i, len(ic), acc_i))
    expected = {"n": 1581, "acc": 85.71, "text": 92.9, "icon": 74.0}
    bad = []
    if n != expected["n"]:
        bad.append("n %d != %d" % (n, expected["n"]))
    if abs(acc - expected["acc"]) > 0.02:
        bad.append("acc %.2f != %.2f" % (acc, expected["acc"]))
    if abs(acc_t - expected["text"]) > 0.06:
        bad.append("text %.2f != %.2f" % (acc_t, expected["text"]))
    if abs(acc_i - expected["icon"]) > 0.06:
        bad.append("icon %.2f != %.2f" % (acc_i, expected["icon"]))
# check that every point is inside the image
    for r in rows:
        W, H = r["img_size"]
        if not (0 <= r["x"] <= W and 0 <= r["y"] <= H):
            bad.append("tacka van slike: %s" % r["id"])
            break
# check the sources
    from collections import Counter
    src = Counter(r["source"] for r in rows)
    exp_src = {"27b_crops_agree": 834, "32b_crops_agree": 331, "som_agrees_32b": 282,
               "kv8b_fallback": 100, "som_pace_dip": 34}
    for k, v in exp_src.items():
        if src.get(k, 0) != v:
            bad.append("izvor %s: %d != %d" % (k, src.get(k, 0), v))
    print("izvori:", dict(src))
    if bad:
        print("NESLAGANJE:", "; ".join(bad))
        sys.exit(1)
    print("SVE SE SLAZE")
    sys.exit(0)


if __name__ == "__main__":
    main()
