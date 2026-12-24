#!/usr/bin/env python3
"""Run the GAMA Cascade decision layer on per-component predictions.

The cascade has no weights of its own. It is a rule that takes the points produced by
three public grounders (plus a SoM judge and two PACE confidences) and returns one point.
This script is the executable form of that rule; `cascade.py` holds the rule itself.

Input  (JSONL, one item per line, all points in pixels of the same screenshot):
  {"id": "...", "W": 3840, "H": 2160,
   "a_crops":  [[x,y],[x,y],[x,y],[x,y]],     # our 27B: crops 1.0 / 0.70 / 0.50 / 0.35
   "b_pair":   [[x,y],[x,y]],                 # Indeed-UI-32B: crops 0.50 / 0.70
   "c_point":  [x,y] | null,                  # KV-Ground-8B, zoom 50
   "som_point":[x,y] | null,                  # Set-of-Mark judge (32B)
   "pace_full": -0.5 | null,                  # PACE confidence, full image (log)
   "pace_zoom": -0.7 | null}                  # PACE confidence, zoom pass (log)

Output (JSONL):
  {"id": "...", "x": 1944.12, "y": 1516.0, "source": "32b_crops_agree"}

Usage:
  python3 run_cascade.py --selftest                     # checks every branch, needs no data
  python3 run_cascade.py --items items.jsonl --out preds.jsonl
  python3 run_cascade.py --from-predictions v7_predictions.json   # what can be replayed

  --from-predictions replays the shipped file item by item and reports, per decision
  source, whether the stored point can be tied back to a published component file.
  It is a consistency check on the released artefacts, not a re-run of the grounders.
"""
import argparse
import json
import sys

from cascade import select  # the published rule; this file only feeds it


def run(items_path, out_path):
    n = 0
    counts = {}
    with open(items_path, encoding="utf-8") as src, open(out_path, "w", encoding="utf-8") as dst:
        for line in src:
            if not line.strip():
                continue
            r = json.loads(line)
            W, H = r.get("W"), r.get("H")
            if not W or not H:
                sys.exit("item %s has no W/H; the rule needs the screenshot size" % r.get("id"))
            a = [tuple(p) for p in (r.get("a_crops") or [])]
            b = [tuple(p) for p in (r.get("b_pair") or [])]
            c = tuple(r["c_point"]) if r.get("c_point") else None
            som = tuple(r["som_point"]) if r.get("som_point") else None
            if not b:
                sys.exit("item %s has no b_pair; the rule needs at least one 32B point" % r.get("id"))
            p, src = select(a, b, c, som, r.get("pace_full"), r.get("pace_zoom"), W, H)
            counts[src] = counts.get(src, 0) + 1
            dst.write(json.dumps({"id": r["id"], "x": round(p[0], 2), "y": round(p[1], 2),
                                  "source": src}, ensure_ascii=False) + "\n")
            n += 1
    print("%d items -> %s" % (n, out_path))
    for k in sorted(counts):
        print("  %-18s %d" % (k, counts[k]))


def selftest():
    W, H = 3840, 2160          # 5/1000 = 19.2 px horizontally, 10.8 px vertically
    ok = True
    cases = []

    # 1) four 27B crops agree (spread 4.6/1000 < TAU_A=5) -> 27b_crops_agree, the z50 point (index 2)
    a = [(1920, 1080), (1915, 1085), (1925, 1075), (1918, 1082)]
    b = [(1000, 1000), (1010, 1010)]
    p, s = select(a, b, None, None, None, None, W, H)
    cases.append(("27b agree", s, "27b_crops_agree", p, (1925, 1075)))

    # 1b) four 27B crops that are 25 px apart (6.5/1000 > 5) do NOT count as agreeing
    a_bad = [(1900, 1090), (1925, 1075), (1910, 1085), (1920, 1080)]
    p, s = select(a_bad, [(1925, 1075), (1926, 1076)], None, None, None, None, W, H)
    cases.append(("27b spread>TAU", s, "32b_crops_agree", p, (1925, 1075)))

    # 2) 27B crops disagree, 32B pair agrees (1/1000 < TAU_B=10) -> 32b_crops_agree, b[0]
    a = [(100, 100), (2000, 1000), (50, 50), (1800, 1800)]
    b = [(1918, 1082), (1922, 1078)]
    p, s = select(a, b, (10, 10), None, None, None, W, H)
    cases.append(("32b agree", s, "32b_crops_agree", p, b[0]))

    # 3) neither agrees, KV point exists -> kv8b_fallback
    a = [(100, 100), (2000, 1000), (50, 50), (1800, 1800)]
    b = [(100, 100), (1900, 1900)]
    p, s = select(a, b, (700, 800), None, None, None, W, H)
    cases.append(("kv fallback", s, "kv8b_fallback", p, (700, 800)))

    # 4) no KV point -> 32b_fallback
    p, s = select(a, b, None, None, None, None, W, H)
    cases.append(("32b fallback", s, "32b_fallback", p, b[0]))

    # 5) SoM agrees with the 32B candidate -> som_agrees_32b
    p, s = select(a, [(1918, 1082), (1900, 1900)], None, (1921, 1080), None, None, W, H)
    cases.append(("som agrees", s, "som_agrees_32b", p, (1921, 1080)))

    # 6) SoM disagrees, but PACE dropped >0.15 log units on the zoom pass -> som_pace_dip
    p, s = select(a, [(1918, 1082), (1900, 1900)], None, (500, 500), -0.5, -0.9, W, H)
    cases.append(("som pace dip", s, "som_pace_dip", p, (500, 500)))

    # 7) SoM disagrees and PACE is flat -> the SoM point is ignored
    p, s = select(a, [(1918, 1082), (1900, 1900)], None, (500, 500), -0.5, -0.4, W, H)
    cases.append(("som ignored", s, "32b_fallback", p, (1918, 1082)))

    for name, got_src, want_src, got_p, want_p in cases:
        good = got_src == want_src and abs(got_p[0] - want_p[0]) < 1e-6 and abs(got_p[1] - want_p[1]) < 1e-6
        ok &= good
        print("%-16s %-18s %s" % (name, got_src, "ok" if good else "FAIL want %s %s" % (want_src, want_p)))
    print("SELFTEST", "OK" if ok else "FAILED")
    return 0 if ok else 1


def from_predictions(path, comp_dir):
    """Tie every stored decision back to the published component file, where one exists."""
    rows = json.load(open(path, encoding="utf-8"))
    src_map = {"27b_crops_agree": ("sspro_27b_zoom50.jsonl", 2.0),
               "32b_crops_agree": ("sspro_indeed-ui-32b.jsonl", 0.02),
               "kv8b_fallback": ("sspro_kv-ground-8b.jsonl", 0.02)}
    comp = {}
    for name, (fn, _) in src_map.items():
        try:
            comp[name] = {json.loads(l)["id"]: json.loads(l)
                          for l in open("%s/%s" % (comp_dir, fn), encoding="utf-8") if l.strip()}
        except FileNotFoundError:
            print("nema %s/%s — preskacem" % (comp_dir, fn))
    bad = 0
    for src, (fn, tol) in src_map.items():
        if src not in comp:
            continue
        n = exact = within = 0
        for r in rows:
            if r["source"] != src:
                continue
            n += 1
            c = comp[src].get(r["id"])
            if not c:
                bad += 1
                continue
            dx = abs(float(c["x"]) - float(r["x"]))
            dy = abs(float(c["y"]) - float(r["y"]))
            if dx < 0.02 and dy < 0.02:
                exact += 1
            if max(dx, dy) <= tol:
                within += 1
        print("%-18s n=%4d  identicno=%4d (%5.1f%%)  unutar %.0f px=%4d (%5.1f%%)  [%s]"
              % (src, n, exact, 100.0 * exact / max(n, 1), tol, within, 100.0 * within / max(n, 1), fn))
    n_som = sum(1 for r in rows if r["source"].startswith("som_"))
    print("SoM odluke: %d (SoM tacke nisu objavljene; vidi QUICKSTART.md)" % n_som)
    return 0 if bad == 0 else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--items")
    ap.add_argument("--out")
    ap.add_argument("--from-predictions")
    ap.add_argument("--comp-dir", default="predictions")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        sys.exit(selftest())
    if a.from_predictions:
        sys.exit(from_predictions(a.from_predictions, a.comp_dir))
    if not (a.items and a.out):
        ap.error("--items and --out are required (or use --selftest / --from-predictions)")
    run(a.items, a.out)
