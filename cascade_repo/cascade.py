#!/usr/bin/env python3
"""GAMA Cascade — training-free selection between three public grounders.

Recipe (without weights): you need
  A) 27B  : Qwen3.5-27B + our LoRA (BH-Language-AI/lumi-vl-27b-cua)
  B) 32B  : intelligence-indeed/Indeed-UI-32B (Apache-2.0)
  C) KV8B : vocaela/KV-Ground-8B-BaseGuiOwl1.5-0315 (CC-BY-NC-SA! not for commercial use)

Thresholds: TAU_A=5/1000 (4 crops 27B), TAU_B=10/1000 (2 crops 32B),
         TAU_SOM=5/1000, PACE_DIP=0.15 log units.

The `select()` function takes prediction vectors (full image + crops) and returns a point.
The grounders are called from outside; only the decision logic lives here, so that it can be checked.

Reference number: 85.71% on 1,581 (text 92.9 / icon 74.0), err=0.
"""
import math

TAU_A = 5.0
TAU_B = 10.0
TAU_SOM = 5.0
PACE_DIP = 0.15


def _d(p, q, W, H):
    """L-inf distance on the 0-1000 scale."""
    return max(abs(p[0] - q[0]) / W, abs(p[1] - q[1]) / H) * 1000.0


def _spread(pts, W, H):
    if len(pts) < 2:
        return 0.0
    m = 0.0
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            m = max(m, _d(pts[i], pts[j], W, H))
    return m


def select(a_crops, b_pair, c_point, som_point, pace_full, pace_zoom, W, H):
    """Return (point, source).

    a_crops   : 4 points from our 27B (1.0/0.70/0.50/0.35), in pixels
    b_pair    : 2 points from Indeed-32B (0.50/0.70), in pixels
    c_point   : point from KV-Ground-8B (z50), in pixels (may be None)
    som_point : point chosen by the SoM judge (32B), in pixels (may be None)
    pace_full : PACE confidence on the full image (log scale, may be None)
    pace_zoom : PACE confidence on the zoom pass
    """
# 1) our 27B if the 4 crops agree
    if len(a_crops) == 4 and _spread(a_crops, W, H) <= TAU_A:
        p, src = a_crops[2], "27b_crops_agree"  # z50 is the reference point
# 2) 32B if the 2 crops agree
    elif len(b_pair) >= 2 and _d(b_pair[0], b_pair[1], W, H) <= TAU_B:
        p, src = b_pair[0], "32b_crops_agree"
    # 3) fallback
    elif c_point is not None:
        p, src = c_point, "kv8b_fallback"
    else:
        p, src = b_pair[0], "32b_fallback"

# 4) SoM layer
    if som_point is not None:
        if _d(som_point, b_pair[0], W, H) <= TAU_SOM:
            p, src = som_point, "som_agrees_32b"
        elif (pace_full is not None and pace_zoom is not None
              and (pace_zoom - pace_full) < -PACE_DIP):
            p, src = som_point, "som_pace_dip"
    return p, src


if __name__ == "__main__":
# mini demo: point from 0-1000 space -> pixels, a single item
    W, H = 3840, 2160
    a = [(1920, 1080), (1900, 1090), (1925, 1075), (1910, 1085)]
    b = [(1918, 1082), (1922, 1078)]
    print(select(a, b, (1900, 1100), (1921, 1080), -0.5, -0.7, W, H))
