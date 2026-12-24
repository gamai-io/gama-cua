#!/usr/bin/env python3
"""CUA router: a11y PRVO, vision kao fallback, verifier prije klika.

Dva sloja:

  A) DETERMINISTICKI RUTER (``route``) — čista funkcija, bez LLM-a, bez I/O.
     Ulaz: ``req`` (target_spec, shot_sha256, a11y_digest?, prior_attempts,
     allow_actions) + lista kandidata groundera (a11y, ocr, gama8b, gama27b, som).
     Izlaz: koji kandidat se vjeruje, kojim redom se eskaliralo i zašto.
     Bez print-a, bez fajlova, bez mreže, bez slučajnosti — isti ulaz = isti izlaz.
     Mjeri se eskalacija: ``escalated_from`` + ``reason`` + ``thresholds``.

  B) CLI sloj (``recon``/``match``/``main``) — stari a11y->vision put:
     1. recon   — pročitaj UI Automation / AT-SPI stablo sa mašine (imena, tipovi, rectovi)
     2. match   — nađi element po instrukciji (tačno ime -> fuzzy -> tip)
     3. plan    — ako je nađen: klik na tačan rect (100% precizno, bez modela)
                  ako nije: fallback na vision model (27B + zoom)
     4. verify  — prije klika provjeri da element postoji u novom recon-u

     python3 cua_router.py --node kuca --instr "klikni na Save" [--vision-cmd "python3 lumi_ground.py"]
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import sys

# PORTABLE_V1: no hardcoded host paths; optional host adapters are imported lazily.


# ---------------------------------------------------------------------------
# A) DETERMINISTICKI RUTER
# ---------------------------------------------------------------------------

ROUTE_VERSION = 1

#: Pragovi su dio ugovora: mijenjaju se samo ovdje, nikad inline u grananju.
THRESHOLDS = {
    "descriptor_unique": True,
    "cache_exact": True,
    "a11y_unique": True,
    "ocr_exact": True,
    "gama8b": {"conf": 0.75, "margin": 0.15},
    "gama27b": {"conf": 0.60, "margin": 0.10},
    "som_agrees_with_27b": True,
}

#: Redoslijed eskalacije. Ovo je jedini redoslijed; nema skrivenih heuristika.
LADDER = ("descriptor", "cache", "a11y", "ocr", "gama8b", "gama27b", "som")

#: reason kodovi pobjednika, po pravilu
WIN_REASON = {
    "descriptor": "descriptor_unique",
    "cache": "cache_hit",
    "a11y": "a11y_unique",
    "ocr": "ocr_exact",
    "gama8b": "gama8b_threshold",
    "gama27b": "gama27b_threshold",
    "som": "som_agrees",
}


def _num(v, default=0.0):
    """Siguran float za conf/margin (None/str -> default, bez izuzetka)."""
    try:
        if isinstance(v, bool):
            return default
        return float(v)
    except (TypeError, ValueError):
        return default


def _extra(c):
    e = (c or {}).get("extra")
    return e if isinstance(e, dict) else {}


def _copy_cand(c):
    """Plitka kopija kandidata sa kopiranim bbox/extra (ne diramo ulaz)."""
    out = {}
    for k, v in (c or {}).items():
        if isinstance(v, list):
            out[k] = list(v)
        elif isinstance(v, dict):
            out[k] = dict(v)
        else:
            out[k] = v
    return out


def _group(candidates):
    """model_id -> [(input_index, candidate)] za poznate modele."""
    grouped = {m: [] for m in LADDER}
    unknown = set()
    for i, c in enumerate(candidates or []):
        if not isinstance(c, dict):
            continue
        m = c.get("model_id")
        if m in grouped:
            grouped[m].append((i, c))
        elif isinstance(m, str):
            unknown.add(m)
    return grouped, sorted(unknown)


def _best(items):
    """Najveći conf; kod izjednačenja prvi po ulaznom indeksu (determinizam)."""
    best_i, best_c, best_conf = None, None, None
    for i, c in items:
        conf = _num(c.get("conf"))
        if best_c is None or conf > best_conf or (conf == best_conf and i < best_i):
            best_i, best_c, best_conf = i, c, conf
    return best_c


def _result(req, chosen, reason, considered, fails, detail=None):
    """Sastavi izlaz. ``fails`` = lista (model_id, code, detail) redom pada."""
    allow = bool((req or {}).get("allow_actions", True)) if isinstance(req, dict) else True
    out = {
        "ok": chosen is not None,
        "chosen": _copy_cand(chosen) if chosen is not None else None,
        "reason": reason,
        "considered": list(considered),
        "escalated_from": fails[0][0] if fails else None,
        "thresholds": {
            "descriptor_unique": THRESHOLDS["descriptor_unique"],
            "cache_exact": THRESHOLDS["cache_exact"],
            "a11y_unique": THRESHOLDS["a11y_unique"],
            "ocr_exact": THRESHOLDS["ocr_exact"],
            "gama8b": dict(THRESHOLDS["gama8b"]),
            "gama27b": dict(THRESHOLDS["gama27b"]),
            "som_agrees_with_27b": THRESHOLDS["som_agrees_with_27b"],
        },
    }
    if detail is not None:
        out["detail"] = detail
    if not allow:
        out["read_only"] = True
    return out


def route(req, candidates):
    """Odaberi kome vjerovati. Čista funkcija: bez LLM-a, I/O i slučajnosti.

    ``req``: {target_spec, shot_sha256, a11y_digest?, prior_attempts:int,
              allow_actions:bool}
      - target_spec / shot_sha256 / a11y_digest / prior_attempts se NE koriste
        za rutiranje (samo ih pozivalac bilježi radi mjerenja eskalacije);
        dokumentovano ovdje da ne bi izgledalo kao skriveni uticaj.
      - allow_actions=False: rutiranje se i dalje radi (nalaz je dozvoljen),
        a rezultat dobija ``read_only: True`` (djelovanje nije).

    ``candidates``: [{model_id, bbox, conf, margin, latency_ms, extra}]

    Pravila, tačno ovim redom:
      1. a11y sa extra.unique is True                  -> "a11y_unique"
      2. OCR sa extra.exact is True                     -> "ocr_exact"
      3. gama8b  conf>=0.75 i margin>=0.15              -> "gama8b_threshold"
      4. gama27b conf>=0.60                             -> "gama27b_threshold"
      5. som     extra.agrees_with_27b is True          -> "som_agrees"
      6. inače UNGROUNDED, reason = kod PRVOG pravila koje je palo
         (npr. "gama8b_conf_below"), uz vrijednosti u ``detail``.

    Vraća: {ok, chosen, reason, considered, escalated_from, thresholds}
           (+ ``detail``; + ``read_only`` kad allow_actions nije True)

    ``escalated_from`` = model_id prvog pravila koje je palo (početak eskalacije),
    None ako je pobijedilo prvo pravilo (ili nije bilo kandidata).
    """
    req = req if isinstance(req, dict) else {}
    grouped, unknown = _group(candidates)
    considered = [m for m in LADDER if grouped[m]] + unknown
    t = THRESHOLDS
    fails = []  # (model_id, code, detail) — redom kako pravila padaju

    # 0a. deterministički opis (boja+oblik+veličina iz piksela): 16/16 i 8/8 odbijanje, bez modela
    desc_hits = [(i, c) for i, c in grouped["descriptor"] if _extra(c).get("unique") is True]
    if desc_hits:
        return _result(req, _best(desc_hits), WIN_REASON["descriptor"], considered, fails)
    if grouped["descriptor"]:
        fails.append(("descriptor", "descriptor_ambiguous", {
            "candidates": len(grouped["descriptor"]),
            "unique_true": 0,
        }))

    # 0b. keš: egzaktan potpis već potvrđenog widgeta (najbrže, najviša preciznost)
    cache_hits = [(i, c) for i, c in grouped["cache"] if _extra(c).get("exact_match") is True]
    if cache_hits:
        return _result(req, _best(cache_hits), WIN_REASON["cache"], considered, fails)
    if grouped["cache"]:
        fails.append(("cache", "cache_not_exact", {
            "candidates": len(grouped["cache"]),
            "exact_match_true": 0,
        }))

    # 1. a11y sa jedinstvenim pogotkom
    # SESTRE_1612: "unique" po imenu nije dokaz identiteta — legacy Win32 gridovi daju jedan
    # generički role sa istim imenom za više elemenata. Prihvatamo samo unique_by=="identity".
    a11y_hits = [(i, c) for i, c in grouped["a11y"]
                 if _extra(c).get("unique") is True
                 and str(_extra(c).get("unique_by", "")).lower() == "identity"]
    if a11y_hits:
        return _result(req, _best(a11y_hits), WIN_REASON["a11y"], considered, fails)
    if grouped["a11y"]:
        fails.append(("a11y", "a11y_not_unique", {
            "candidates": len(grouped["a11y"]),
            "unique_true": 0,
            "required": "unique is True and unique_by == 'identity'",
        }))

    # 2. OCR sa tačnim pogotkom
    ocr_hits = [(i, c) for i, c in grouped["ocr"] if _extra(c).get("exact") is True]
    if ocr_hits:
        return _result(req, _best(ocr_hits), WIN_REASON["ocr"], considered, fails)
    if grouped["ocr"]:
        ocr_best = _best(grouped["ocr"])
        fails.append(("ocr", "ocr_not_exact", {
            "conf": _num(ocr_best.get("conf")),
            "exact": _extra(ocr_best).get("exact"),
            "required": t["ocr_exact"],
        }))

    # 3. gama8b: conf >= 0.75 i margin >= 0.15
    if grouped["gama8b"]:
        c8 = _best(grouped["gama8b"])
        conf8, marg8 = _num(c8.get("conf")), _num(c8.get("margin"))
        min_conf8, min_marg8 = t["gama8b"]["conf"], t["gama8b"]["margin"]
        if conf8 >= min_conf8 and marg8 >= min_marg8:
            return _result(req, c8, WIN_REASON["gama8b"], considered, fails)
        d8 = {"conf": conf8, "min_conf": min_conf8,
              "margin": marg8, "min_margin": min_marg8}
        if conf8 < min_conf8 and marg8 < min_marg8:
            code8 = "gama8b_conf_and_margin_below"
        elif conf8 < min_conf8:
            code8 = "gama8b_conf_below"
        else:
            code8 = "gama8b_margin_below"
        fails.append(("gama8b", code8, d8))

    # 4. gama27b: conf >= 0.60 I margin >= 0.10 (SESTRE_1612: ista logika kao 8B, ne samo conf)
    if grouped["gama27b"]:
        c27 = _best(grouped["gama27b"])
        conf27, marg27 = _num(c27.get("conf")), _num(c27.get("margin"))
        min_conf27, min_marg27 = t["gama27b"]["conf"], t["gama27b"].get("margin", 0.10)
        if conf27 >= min_conf27 and marg27 >= min_marg27:
            return _result(req, c27, WIN_REASON["gama27b"], considered, fails)
        code27 = ("gama27b_conf_and_margin_below"
                  if conf27 < min_conf27 and marg27 < min_marg27
                  else ("gama27b_conf_below" if conf27 < min_conf27 else "gama27b_margin_below"))
        fails.append(("gama27b", code27, {
            "conf": conf27, "min_conf": min_conf27,
            "margin": marg27, "min_margin": min_marg27,
        }))

    # 5. som, ako se slaže sa 27b
    som_hits = [(i, c) for i, c in grouped["som"]
                if _extra(c).get("agrees_with_27b") is True]
    if som_hits:
        return _result(req, _best(som_hits), WIN_REASON["som"], considered, fails)
    if grouped["som"]:
        som_best = _best(grouped["som"])
        fails.append(("som", "som_disagrees", {
            "conf": _num(som_best.get("conf")),
            "agrees_with_27b": _extra(som_best).get("agrees_with_27b"),
            "required": t["som_agrees_with_27b"],
        }))

    # 6. UNGROUNDED — reason nosi prvo pravilo koje je palo
    if fails:
        code, detail = fails[0][1], fails[0][2]
    else:
        code, detail = "no_candidates", {
            "models": [m for m in LADDER],
            "required": "a11y_unique|ocr_exact|gama8b|gama27b|som",
        }
    return _result(req, None, code, considered, fails, detail=detail)


# ---------------------------------------------------------------------------
# B) CLI: a11y recon + match (fallback vision)
# ---------------------------------------------------------------------------

def recon(node, timeout=60):
    """Vrati listu elemenata sa imenom, tipom i rectom (a11y)."""
    els = []
    try:
        import gama_psuia as P2
        raw, why = P2.ps_uia(node, timeout=timeout)
        if raw:
            for e in raw:
                els.append({"name": (e.get("name") or "").strip(),
                            "type": (e.get("type") or "").replace("ControlType.", ""),
                            "x": e.get("x"), "y": e.get("y"), "w": e.get("w"), "h": e.get("h")})
    except Exception as e:
        print("ps_uia failed:", repr(e)[:80], file=sys.stderr)
    if not els:
        try:
            import gama_a11y as A
            for e in (A.list_windows(node) or []):
                if isinstance(e, dict):
                    els.append({"name": (e.get("name") or "").strip(),
                                "type": (e.get("type") or ""), "x": e.get("x"),
                                "y": e.get("y"), "w": e.get("w"), "h": e.get("h")})
        except Exception as e:
            print("a11y failed:", repr(e)[:80], file=sys.stderr)
    return [e for e in els if e["name"] and e.get("x") is not None and e.get("w")]


def normalize(s):
    return " ".join((s or "").lower().replace("ić", "ic").split())


def match(instruction, elements, min_ratio=0.6):
    """Vrati najbolji element po imenu iz instrukcije."""
    ins = normalize(instruction)
    for stop in ("klikni na", "klikni", "otvori", "idi na", "pritisni", "click on", "click", "open"):
        ins = ins.replace(stop, " ")
    ins = " ".join(ins.split())
    best, score = None, 0.0
    for e in elements:
        n = normalize(e["name"])
        if not n:
            continue
        if n == ins:
            return e, 1.0
        if ins and n in ins:
            s = 0.95 if len(n) >= 3 else 0.7
        else:
            s = difflib.SequenceMatcher(None, ins, n).ratio()
            # djelimično poklapanje riječi
            words = [w for w in ins.split() if len(w) > 2]
            if words and any(w in n for w in words):
                s = max(s, 0.75)
        if s > score:
            best, score = e, s
    if best and score >= min_ratio:
        return best, score
    return None, score


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--node", required=True)
    ap.add_argument("--instr", required=True)
    ap.add_argument("--min-ratio", type=float, default=0.6)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    els = recon(a.node)
    el, score = match(a.instr, els, a.min_ratio)
    out = {"node": a.node, "instruction": a.instr, "elements": len(els),
           "route": "a11y" if el else "vision", "score": round(score, 3)}
    if el:
        cx = el["x"] + (el["w"] or 0) / 2
        cy = el["y"] + (el["h"] or 0) / 2
        out.update({"element": el, "click_px": [round(cx), round(cy)]})
    print(json.dumps(out, ensure_ascii=False, indent=1 if not a.json else None))


if __name__ == "__main__":
    main()
