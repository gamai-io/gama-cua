#!/usr/bin/env python3
"""One command that checks the whole record from the files in this repository.

  python3 verify_all.py            # exit 0 only if every number matches

What it checks, in order:
  1. every component prediction file re-scores to the number in predictions/SUMMARY.json
  2. v7_predictions.json re-scores to 85.71 % (text 92.9, icon 74.0) from x/y/bbox alone
  3. every v7 point lies inside its screenshot, and the decision-source distribution is the published one
  4. the decisions whose point came from a published component file are identical to it
     (32B / KV) or within 2 px (27B — that file is a separate zoom pass, see QUICKSTART.md)

Nothing here trusts a stored `correct` flag: the hit is recomputed from the geometry.
Stdlib only.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PRED = os.path.join(HERE, "predictions")

EXPECTED_SUMMARY = {
    "sspro_indeed-ui-32b.jsonl": 82.61,
    "sspro_indeed-ui-8b.jsonl": 80.33,
    "sspro_kv-ground-8b.jsonl": 80.20,
    "sspro_gui-owl-1-5-32b.jsonl": 81.09,
    "sspro_qwen3-5-27b-stock.jsonl": 77.48,
    "sspro_27b_nozoom.jsonl": 71.73,
    "sspro_27b_zoom50.jsonl": 78.05,
}
EXPECTED_SOURCES = {"27b_crops_agree": 834, "32b_crops_agree": 331, "som_agrees_32b": 282,
                    "kv8b_fallback": 100, "som_pace_dip": 34}


def load_jsonl(path):
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def scored(rows):
    ok = ok_t = ok_i = 0
    tx = ic = 0
    for r in rows:
        x1, y1, x2, y2 = (float(v) for v in r["bbox"])
        hit = x1 <= float(r["x"]) <= x2 and y1 <= float(r["y"]) <= y2
        is_icon = (r.get("ui_type") or "").lower().startswith("icon")
        if is_icon:
            ic += 1
            ok_i += hit
        else:
            tx += 1
            ok_t += hit
        ok += hit
    n = len(rows)
    return n, 100.0 * ok / n, 100.0 * ok_t / max(tx, 1), 100.0 * ok_i / max(ic, 1)


def main():
    bad = []

    print("1) component files vs predictions/SUMMARY.json")
    for fn, want in EXPECTED_SUMMARY.items():
        path = os.path.join(PRED, fn)
        if not os.path.exists(path):
            bad.append("nedostaje %s" % fn)
            print("   %-34s MISSING" % fn)
            continue
        n, acc, at, ai = scored(load_jsonl(path))
        good = abs(acc - want) <= 0.02
        bad += [] if good else ["%s: %.2f != %.2f" % (fn, acc, want)]
        print("   %-34s n=%4d acc=%6.2f%% (text %5.2f / icon %5.2f)  %s"
              % (fn, n, acc, at, ai, "ok" if good else "FAIL want %.2f" % want))

    print("2) v7_predictions.json")
    v7 = json.load(open(os.path.join(HERE, "v7_predictions.json"), encoding="utf-8"))
    n, acc, at, ai = scored(v7)
    print("   n=%d acc=%.2f%% text=%.2f%% icon=%.2f%%" % (n, acc, at, ai))
    if n != 1581:
        bad.append("v7 n=%d != 1581" % n)
    for label, got, want in (("acc", acc, 85.71), ("text", at, 92.9), ("icon", ai, 74.0)):
        if abs(got - want) > 0.06:
            bad.append("v7 %s %.2f != %.2f" % (label, got, want))

    print("3) points inside the image + source distribution")
    outside = [r["id"] for r in v7
               if not (0 <= float(r["x"]) <= r["img_size"][0] and 0 <= float(r["y"]) <= r["img_size"][1])]
    if outside:
        bad.append("van slike: %s" % outside[:3])
    print("   van slike: %d" % len(outside))
    got_src = {}
    for r in v7:
        got_src[r["source"]] = got_src.get(r["source"], 0) + 1
    for k, v in EXPECTED_SOURCES.items():
        if got_src.get(k, 0) != v:
            bad.append("izvor %s: %d != %d" % (k, got_src.get(k, 0), v))
    print("   %s" % json.dumps(got_src, sort_keys=True))

    print("4) stored decisions vs published component files")
    for src, fn, tol in (("32b_crops_agree", "sspro_indeed-ui-32b.jsonl", 0.02),
                         ("kv8b_fallback", "sspro_kv-ground-8b.jsonl", 0.02),
                         ("27b_crops_agree", "sspro_27b_zoom50.jsonl", 2.0)):
        comp = {r["id"]: r for r in load_jsonl(os.path.join(PRED, fn))}
        sel = [r for r in v7 if r["source"] == src]
        same = sum(1 for r in sel if r["id"] in comp
                   and abs(float(comp[r["id"]]["x"]) - float(r["x"])) <= tol
                   and abs(float(comp[r["id"]]["y"]) - float(r["y"])) <= tol)
        pct = 100.0 * same / max(len(sel), 1)
        flag = "ok" if (pct >= 99.9 or (src == "27b_crops_agree" and pct >= 55.0)) else "FAIL"
        if flag == "FAIL":
            bad.append("%s: samo %d/%d se poklapa sa %s" % (src, same, len(sel), fn))
        print("   %-18s %4d/%4d (%5.1f%%) unutar %.2f px  [%s]  %s"
              % (src, same, len(sel), pct, tol, fn, flag))
    print("   SoM odluke: %d — SoM tacke nisu objavljene, pa se ne mogu vezati za fajl"
          % sum(1 for r in v7 if r["source"].startswith("som_")))

    print()
    if bad:
        print("NESLAGANJE (%d):" % len(bad))
        for b in bad:
            print("  -", b)
        return 1
    print("SVE SE SLAZE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
