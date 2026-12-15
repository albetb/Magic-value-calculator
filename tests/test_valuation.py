# -*- coding: utf-8 -*-
"""The valuation model: a golden snapshot plus the rules that must not drift.

The golden snapshot is the important one. Results are deterministic — the RNG
is seeded from stable inputs — so every evaluation path over a frozen set
fixture must reproduce byte for byte. That makes an accidental change to the
maths impossible to merge silently, which matters because a changed number
here is a changed answer to "should I buy this?".

If this fails and you meant it, run `python tests/tools/refresh_golden.py` and
read the diff before committing.
"""

from __future__ import annotations

import json
import unittest
from dataclasses import replace

from mvc.evaluation import (
    assess_confidence,
    default_components,
    evaluate_simulation,
    make_verdict,
    product_era,
    product_options,
)
from mvc.models import INFERRED_BOOSTER_NOTE, SetInfo
from mvc.pools import booster_prints_for, build_price_pools, infer_booster_prints, price_coverage
from mvc.simulation import practical_card_value, quantile
from mvc.ui.formatting import format_eur, format_pct, format_ratio
from tests import support


class GoldenSnapshot(unittest.TestCase):
    def test_every_evaluation_path_is_unchanged(self):
        expected = json.loads((support.FIXTURES / "valuation_golden.json").read_text(encoding="utf-8"))
        actual = json.loads(support.dumps(support.build_snapshot()))

        # Compare per key so a failure names the path that moved.
        self.assertEqual(set(expected["evaluations"]), set(actual["evaluations"]))
        for key in expected["evaluations"]:
            with self.subTest(product=key):
                self.assertEqual(
                    expected["evaluations"][key], actual["evaluations"][key],
                    f"the {key} valuation changed — run tests/tools/refresh_golden.py "
                    "only if you meant to change the model",
                )
        self.assertEqual(expected, actual)


class Confidence(unittest.TestCase):
    def test_coverage_below_half_is_always_insufficient(self):
        for product, components in (("play", {"play": 1}), ("fixed", {}), ("bundle", {"collector": 1})):
            with self.subTest(product=product):
                self.assertEqual(assess_confidence(product, components, 0.49), "Insufficiente")

    def test_collector_is_capped_at_bassa_however_good_the_coverage(self):
        self.assertEqual(assess_confidence("bundle", {"play": 9, "collector": 1}, 1.0), "Bassa")

    def test_thin_coverage_drops_to_bassa(self):
        self.assertEqual(assess_confidence("play", {"play": 1}, 0.84), "Bassa")
        self.assertEqual(assess_confidence("play", {"play": 1}, 0.85), "Media")

    def test_fixed_product_can_reach_alta(self):
        self.assertEqual(assess_confidence("fixed", {}, 0.95), "Alta")
        self.assertEqual(assess_confidence("fixed", {}, 0.94), "Media")


class Verdict(unittest.TestCase):
    def test_low_confidence_short_circuits_before_the_ratio(self):
        """The strongest possible numbers must still not produce a buy signal."""
        for confidence, expected in (("Bassa", "STIMA SPERIMENTALE"), ("Insufficiente", "DATI INSUFFICIENTI")):
            with self.subTest(confidence=confidence):
                verdict, _, style = make_verdict(1000.0, 5.0, 1.0, confidence)
                self.assertEqual(verdict, expected)
                self.assertEqual(style, "info", "low confidence must never render as good")

    def test_confident_paths(self):
        cases = (
            # ratio, break-even, expected style
            (1.15, 0.45, "good"),   # both thresholds exactly met
            (1.15, 0.44, "warn"),   # positive EV but too rarely
            (0.90, 0.30, "warn"),   # grey zone lower bound
            (0.89, 0.30, "bad"),
        )
        for ratio, chance, expected in cases:
            with self.subTest(ratio=ratio, chance=chance):
                _, _, style = make_verdict(5.0 * ratio, 5.0, chance, "Media")
                self.assertEqual(style, expected)

    def test_free_product_does_not_divide_by_zero(self):
        _, _, style = make_verdict(10.0, 0.0, 1.0, "Media")
        self.assertEqual(style, "good")


class PracticalValue(unittest.TestCase):
    def test_bulk_below_the_floor_is_worth_nothing(self):
        self.assertEqual(practical_card_value(0.99, 0.75, 1.0), 0.0)

    def test_at_the_floor_it_counts(self):
        self.assertAlmostEqual(practical_card_value(1.0, 0.75, 1.0), 0.75)

    def test_realization_rate_is_applied(self):
        self.assertAlmostEqual(practical_card_value(10.0, 0.6, 1.0), 6.0)


class Era(unittest.TestCase):
    @staticmethod
    def _set(released_at, set_type="expansion", parent=None):
        return SetInfo(
            code="xxx", name="X", set_type=set_type, released_at=released_at, card_count=1,
            digital=False, foil_only=False, nonfoil_only=False, icon_svg_uri=None,
            scryfall_uri=None, parent_set_code=parent,
        )

    def test_era_boundaries(self):
        self.assertEqual(product_era(self._set("2024-02-09")), "play")
        self.assertEqual(product_era(self._set("2024-02-08")), "set")
        self.assertEqual(product_era(self._set("2020-09-25")), "set")
        self.assertEqual(product_era(self._set("2020-09-24")), "draft")
        self.assertEqual(product_era(self._set(None)), "draft")

    def test_options_refuse_to_invent_a_profile(self):
        """Collapsing to 'fixed' is the honest fallback, not a bug."""
        self.assertEqual(product_options(self._set("2024-08-02"), has_booster_cards=False), ["fixed"])
        self.assertEqual(product_options(self._set("2024-08-02", parent="blb"), True), ["fixed"])
        self.assertEqual(product_options(self._set("2024-08-02", set_type="commander"), True), ["fixed"])

    def test_options_for_a_standalone_play_era_set(self):
        options = product_options(self._set("2024-08-02"), has_booster_cards=True)
        self.assertIn("play", options)
        self.assertNotIn("draft", options)

    def test_prerelease_kits_track_the_era(self):
        self.assertEqual(default_components("prerelease", "play"), {"play": 6})
        self.assertEqual(default_components("prerelease", "set"), {"draft": 6})


class BoosterInference(unittest.TestCase):
    """When Scryfall has not flagged a set yet, membership comes from numbering."""

    @classmethod
    def setUpClass(cls):
        cls.cards = support.load_cards()
        cls.stripped = [replace(card, booster=False) for card in cls.cards]

    def test_reproduces_scryfall_flags_on_the_fixture(self):
        inferred = infer_booster_prints(self.stripped)
        self.assertEqual({c.id for c in inferred}, {c.id for c in self.cards if c.booster})
        self.assertTrue(all(card.booster for card in inferred))

    def test_scryfall_flags_win_when_present(self):
        prints, inferred = booster_prints_for("expansion", None, self.cards)
        self.assertFalse(inferred)
        self.assertEqual(len(prints), sum(card.booster for card in self.cards))

    def test_only_standalone_booster_sets_are_inferred(self):
        self.assertEqual(booster_prints_for("commander", None, self.stripped), ([], False))
        self.assertEqual(booster_prints_for("expansion", "blb", self.stripped), ([], False))

    def test_harmless_promo_tags_on_main_cards_do_not_end_the_run(self):
        """Regression: TMT had 0 inferred prints because a tag on card #1-ish
        was read as the start of the variants."""
        tagged = [
            replace(card, promo_types=("franchisetag",)) if card.collector_number in {"1", "2", "40"} else card
            for card in self.stripped
        ]
        inferred = infer_booster_prints(tagged)
        self.assertEqual({c.id for c in inferred}, {c.id for c in self.cards if c.booster})

    def test_the_run_stops_at_the_first_variant(self):
        variant = [
            replace(card, border_color="borderless") if card.collector_number == "150" else card
            for card in self.stripped
        ]
        self.assertEqual(max(int(c.collector_number) for c in infer_booster_prints(variant)), 149)

    def test_a_large_gap_in_numbering_ends_the_run(self):
        holed = [c for c in self.stripped if not c.collector_number.isdigit() or not 100 <= int(c.collector_number) <= 110]
        self.assertEqual(max(int(c.collector_number) for c in infer_booster_prints(holed)), 99)

    def test_a_small_gap_is_tolerated(self):
        holed = [c for c in self.stripped if c.collector_number != "100"]
        self.assertEqual(len(infer_booster_prints(holed)), sum(c.booster for c in self.cards) - 1)

    def test_too_few_prints_is_a_refusal_not_a_guess(self):
        self.assertEqual(infer_booster_prints(self.stripped[:20]), [])

    def test_inference_is_disclosed_in_the_result(self):
        set_info = support.load_set_info()
        pools = build_price_pools(infer_booster_prints(self.stripped))
        result = evaluate_simulation(
            set_info=set_info, product_key="play", components={"play": 1}, pools=pools,
            booster_inferred=True, **support.SNAPSHOT_PARAMS,
        )
        self.assertIn(INFERRED_BOOSTER_NOTE, result.profile_notes)


class Pools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cards = support.load_cards()
        cls.booster = [card for card in cls.cards if card.booster]
        cls.pools = build_price_pools(cls.booster)

    def test_basic_lands_are_not_in_the_rarity_pools(self):
        for rarity_values in self.pools["regular"]["nonfoil"].values():
            self.assertTrue(rarity_values)
        basics = [card for card in self.booster if card.is_basic_land]
        self.assertTrue(basics, "fixture should contain basic lands")
        commons = self.pools["regular"]["nonfoil"]["common"]
        deduped_commons = [
            card for card in self.pools["regular_cards"]
            if card.rarity == "common" and not card.is_basic_land and "nonfoil" in card.finishes
        ]
        self.assertEqual(len(commons), len(deduped_commons))

    def test_land_pool_is_basics_plus_common_lands(self):
        self.assertTrue(self.pools["land"]["nonfoil"])

    def test_missing_prices_are_imputed_not_dropped(self):
        """Every card keeps a value; coverage is what reports the gap."""
        unpriced = [c for c in self.booster if c.nonfoil_price is None and "nonfoil" in c.finishes]
        coverage = price_coverage(self.booster, "nonfoil")
        if unpriced:
            self.assertLess(coverage, 1.0)
        self.assertGreater(coverage, 0.0)
        self.assertLessEqual(coverage, 1.0)

    def test_coverage_is_a_fraction(self):
        for finish in ("nonfoil", "foil"):
            self.assertTrue(0.0 <= price_coverage(self.booster, finish) <= 1.0)


class Quantile(unittest.TestCase):
    def test_interpolates(self):
        self.assertEqual(quantile([1, 2, 3, 4, 5], 0.0), 1)
        self.assertEqual(quantile([1, 2, 3, 4, 5], 0.5), 3)
        self.assertEqual(quantile([1, 2, 3, 4, 5], 1.0), 5)
        self.assertAlmostEqual(quantile([0, 10], 0.1), 1.0)

    def test_degenerate_inputs(self):
        self.assertEqual(quantile([], 0.5), 0.0)
        self.assertEqual(quantile([7], 0.9), 7)

    def test_probability_is_clamped(self):
        self.assertEqual(quantile([1, 2, 3], 5.0), 3)
        self.assertEqual(quantile([1, 2, 3], -1.0), 1)


class ItalianFormatting(unittest.TestCase):
    def test_euro_uses_italian_separators(self):
        self.assertEqual(format_eur(1234.5), "1.234,50 €")
        self.assertEqual(format_eur(0), "0,00 €")

    def test_percent_uses_a_comma(self):
        self.assertEqual(format_pct(0.524), "52,4%")

    def test_ratio_uses_a_comma(self):
        self.assertEqual(format_ratio(1.22), "1,22×")

    def test_infinite_ratio_is_not_rendered_as_inf(self):
        self.assertEqual(format_ratio(float("inf")), "∞")


if __name__ == "__main__":
    unittest.main()
