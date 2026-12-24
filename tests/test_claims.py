#!/usr/bin/env python3
"""The claim chain, as a test: README number <-> predictions file <-> score.py.

CLAIMS.md rule 2 says an *evidenced* number must be reproducible from the
artefact in this repository.  Everything here is exactly that check, run on
the shipped files with `tools/score.py`, plus one assertion that the text of
RESULTS.md still carries the numbers the scoring produces.  Change a
prediction, a box or a README number and one of these fails.

Stdlib only; no network; no screenshots.
"""
from __future__ import annotations

import importlib.util
import json
import pathlib
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent


def _load_scorer():
    spec = importlib.util.spec_from_file_location("cua_score", ROOT / "tools" / "score.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


scorer = _load_scorer()

# file -> (hits, n) as printed in RESULTS.md / CLAIMS.md
EVIDENCED = {
    "predictions_v7.json": (1355, 1581),
    "predictions_realscreen_40.json": (36, 40),
    "predictions/sspro_27b_nozoom.jsonl": (1134, 1581),
    "predictions/sspro_27b_zoom50.jsonl": (1234, 1581),
    "predictions/sspro_indeed-ui-32b.jsonl": (1306, 1581),
    "predictions/sspro_gui-owl-1-5-32b.jsonl": (1282, 1581),
    "predictions/sspro_indeed-ui-8b.jsonl": (1270, 1581),
    "predictions/sspro_kv-ground-8b.jsonl": (1268, 1581),
    "predictions/sspro_qwen3-5-27b-stock.jsonl": (1225, 1581),
}


class ShippedFiles(unittest.TestCase):
    def test_every_file_is_present(self):
        for name in EVIDENCED:
            self.assertTrue((ROOT / name).is_file(), "%s is missing — a reader cannot re-score it" % name)

    def test_element_hits_match_the_published_numbers(self):
        for name, (hits, n) in EVIDENCED.items():
            with self.subTest(file=name):
                rows = scorer.load(str(ROOT / name))
                summary = scorer.summarise(rows, 0.0)
                self.assertEqual(summary["overall"]["n"], n)
                self.assertEqual(summary["overall"]["hits"], hits)

    def test_no_stored_flag_disagrees_with_the_geometry(self):
        # RESULTS.md: "currently 0 of 1,581".  A flag that does not match the
        # box is the cheapest number to fake, so it is checked on every file.
        for name in EVIDENCED:
            with self.subTest(file=name):
                rows = scorer.load(str(ROOT / name))
                summary = scorer.summarise(rows, 0.0)
                self.assertEqual(summary["stored_flag_mismatches"], 0,
                                 "%s: %s" % (name, summary["mismatch_ids"]))

    def test_every_row_carries_a_numeric_point(self):
        # README: "0 parse errors — every row has numeric x, y".
        for name in EVIDENCED:
            with self.subTest(file=name):
                for row in scorer.load(str(ROOT / name)):
                    float(row["x"]), float(row["y"])
                    self.assertEqual(len(row["bbox"]), 4, row.get("id"))


class Headline(unittest.TestCase):
    def test_text_and_icon_slices(self):
        summary = scorer.summarise(scorer.load(str(ROOT / "predictions_v7.json")), 0.0)
        text, icon = summary["by_ui_type"]["text"], summary["by_ui_type"]["icon"]
        self.assertEqual((text["hits"], text["n"]), (908, 977))
        self.assertEqual((icon["hits"], icon["n"]), (447, 604))
        self.assertAlmostEqual(text["acc"], 0.9294, places=4)
        self.assertAlmostEqual(icon["acc"], 0.7401, places=4)

    def test_cascade_branches_in_the_readme_table(self):
        # README "What the cascade is" table: branch -> rows.
        expected = {"27b_crops_agree": 834, "32b_crops_agree": 331, "som_agrees_32b": 282,
                    "kv8b_fallback": 100, "som_pace_dip": 34}
        summary = scorer.summarise(scorer.load(str(ROOT / "predictions_v7.json")), 0.0)
        self.assertEqual({k: v["n"] for k, v in summary["by_source"].items()}, expected)

    def test_per_application_table_can_be_reproduced(self):
        summary = scorer.summarise(scorer.load(str(ROOT / "predictions_v7.json")), 0.0)
        apps = summary["by_application"]
        for name, hits, n in (("eviews", 50, 50), ("powerpoint", 78, 82),
                              ("photoshop", 48, 51), ("macos_common", 46, 65),
                              ("fruitloops", 36, 57)):
            with self.subTest(app=name):
                self.assertEqual((apps[name]["hits"], apps[name]["n"]), (hits, n))


class DocsAgreeWithArtefacts(unittest.TestCase):
    """The published text must still say what the artefacts produce."""

    def setUp(self):
        self.readme = (ROOT / "README.md").read_text(encoding="utf-8")
        self.results = (ROOT / "RESULTS.md").read_text(encoding="utf-8")
        self.claims = (ROOT / "CLAIMS.md").read_text(encoding="utf-8")

    def test_headline_is_the_scored_value(self):
        summary = summarise_v7()
        hits, n, acc = summary["overall"]["hits"], summary["overall"]["n"], summary["overall"]["acc"]
        self.assertIn("1,355 of 1,581", self.readme)
        self.assertIn("%.2f %%" % (acc * 100), self.readme)
        self.assertIn("**%.2f %%** (%s/%s)" % (acc * 100, format(hits, ","), format(n, ",")),
                      self.claims)

    def test_no_withdrawn_number_is_still_quoted_as_current(self):
        # CLAIMS.md "Withdrawn": these must not come back as a claim.
        for bad in ("83.18 %", "0/10,000"):
            self.assertNotIn("**%s**" % bad, self.readme)

    def test_result_tables_match(self):
        self.assertIn("| all | 1,581 | 1,355 | **85.71 %** |", self.results)
        self.assertIn("| text | 977 | 908 | 92.94 % |", self.results)
        self.assertIn("| icon | 604 | 447 | 74.01 % |", self.results)
        self.assertIn("| `27b_crops_agree` | 834 | 52.8 % |", self.results)
        self.assertIn("| element hit | 36/40 = **90 %** |", self.results)

    def test_provenance_byte_size(self):
        # RESULTS.md "Provenance": predictions_v7.json is 324,875 bytes.
        size = (ROOT / "predictions_v7.json").stat().st_size
        self.assertIn("(%s bytes)" % format(size, ","), self.results)

    def test_baseline_rates_match_their_files(self):
        table = {"sspro_indeed-ui-32b.jsonl": "82.61", "sspro_gui-owl-1-5-32b.jsonl": "81.09",
                 "sspro_indeed-ui-8b.jsonl": "80.33", "sspro_kv-ground-8b.jsonl": "80.20",
                 "sspro_qwen3-5-27b-stock.jsonl": "77.48"}
        for name, rate in table.items():
            with self.subTest(file=name):
                rows = scorer.load(str(ROOT / "predictions" / name))
                got = "%.2f" % (scorer.summarise(rows, 0.0)["overall"]["acc"] * 100)
                self.assertEqual(got, rate)
                self.assertIn("**%s %%**" % rate, self.results)


def summarise_v7():
    return scorer.summarise(scorer.load(str(ROOT / "predictions_v7.json")), 0.0)


if __name__ == "__main__":
    unittest.main()
