# -*- coding: utf-8 -*-
"""Drives the real app end-to-end through Streamlit's own test runner.

Hermetic: the two Scryfall fetches are patched to serve fixtures, so this
never touches the network and never waits on a rate limit.

Two things to know before adding to this:

* Assert on `at.markdown`, not `at.metric`. The read-only surfaces are
  hand-written HTML, so `at.metric` / `at.title` are empty by design.
* The fixtures are frozen, so the newest set is always MSH, which has no
  booster-marked cards. That is why the test searches for a shipped set
  instead of trusting the default selection.
"""

from __future__ import annotations

import re
import unittest
from unittest import mock

from streamlit.testing.v1 import AppTest

from tests import support

APP = str(support.ROOT / "app.py")


def _fake_fetch_set_cards(set_code: str):
    """Only the fixture set has cards; anything else is legitimately empty."""
    if set_code.lower().strip() == support.FIXTURE_SET_CODE:
        return support.load_raw_cards()
    return []


class AppFlow(unittest.TestCase):
    """One walk through the three steps, asserted along the way."""

    @classmethod
    def setUpClass(cls):
        # Patch where each name is *used*: app.py re-executes on every run so it
        # picks up mvc.scryfall, but mvc.ui.pages is imported once and binds
        # fetch_set_cards into its own namespace.
        import mvc.scryfall
        import mvc.ui.pages  # noqa: F401  (import so the patch target exists)

        cls._patches = [
            mock.patch("mvc.scryfall.fetch_all_sets", side_effect=support.load_sets),
            mock.patch("mvc.ui.pages.fetch_set_cards", side_effect=_fake_fetch_set_cards),
        ]
        for patch in cls._patches:
            patch.start()

        cls.at = AppTest.from_file(APP, default_timeout=120)
        cls.at.run()
        assert not cls.at.exception, [e.value for e in cls.at.exception]

    @classmethod
    def tearDownClass(cls):
        for patch in cls._patches:
            patch.stop()

    @property
    def page(self) -> str:
        return " ".join(m.value for m in self.at.markdown if m.value)

    # -- chrome ------------------------------------------------------------
    def test_renders_without_exception(self):
        self.assertEqual(list(self.at.exception), [])

    def test_three_tabs(self):
        self.assertEqual(len(self.at.tabs), 3)

    def test_fonts_are_imported(self):
        self.assertIn("fonts.googleapis.com", self.page)
        self.assertIn("Space+Grotesk", self.page)

    def test_top_bar_and_hero(self):
        self.assertIn('class="mvc-topbar"', self.page)
        self.assertIn("Questa bustina vale il prezzo?", self.page)
        self.assertIn("MAGIC: THE GATHERING · EXPECTED VALUE", self.page)

    def test_step_flow_replaces_bare_subheaders(self):
        self.assertIn('class="mvc-steps"', self.page)

    def test_no_html_block_can_be_code_blocked(self):
        """CommonMark ends a <div> block at a blank line and code-blocks a
        4-space indent. <style> is exempt: it ends only at </style>."""
        for element in self.at.markdown:
            value = element.value or ""
            if "<style>" in value or "mvc-" not in value:
                continue
            with self.subTest(block=value[:60]):
                for line in value.splitlines():
                    self.assertTrue(line.strip(), "blank line ends the HTML block")
                    self.assertFalse(line.startswith("    "), "indent becomes a code block")


class VerdictFlow(unittest.TestCase):
    """Search a real set, pick a product, submit, and read the verdict."""

    @classmethod
    def setUpClass(cls):
        import mvc.scryfall
        import mvc.ui.pages  # noqa: F401

        cls._patches = [
            mock.patch("mvc.scryfall.fetch_all_sets", side_effect=support.load_sets),
            mock.patch("mvc.ui.pages.fetch_set_cards", side_effect=_fake_fetch_set_cards),
        ]
        for patch in cls._patches:
            patch.start()

        at = AppTest.from_file(APP, default_timeout=120)
        at.run()
        at.text_input[0].set_value(support.FIXTURE_SET_CODE).run()
        at.selectbox[1].set_value("play").run()
        at.button[0].click().run()
        cls.at = at
        assert not at.exception, [e.value for e in at.exception]

    @classmethod
    def tearDownClass(cls):
        for patch in cls._patches:
            patch.stop()

    @property
    def page(self) -> str:
        return " ".join(m.value for m in self.at.markdown if m.value)

    def test_the_fixture_set_is_findable(self):
        self.assertTrue(any("BLB" in option for option in self.at.selectbox[0].options))

    def test_set_preview_uses_scryfall_assets(self):
        self.assertIn('class="mvc-setcard"', self.page)
        self.assertIn("Bloomburrow", self.page)
        self.assertIn("mask-image", self.page)

    def test_play_booster_is_offered_for_a_play_era_set(self):
        self.assertIn("Play Booster", self.at.selectbox[1].options)

    def test_verdict_banner_renders(self):
        self.assertIn('class="mvc-verdict"', self.page)
        self.assertIn('class="mvc-chip"', self.page)
        self.assertIn("Affidabilità:", self.page)

    def test_four_metrics_with_hierarchy(self):
        self.assertIn('class="mvc-metrics"', self.page)
        for label in ("Prezzo pagato", "Valore di mercato", "Valore pratico atteso", "Probabilità di rientro"):
            self.assertIn(label, self.page)
        self.assertGreaterEqual(self.page.count("mvc-metric-primary"), 2)

    def test_histogram_is_an_embedded_png(self):
        self.assertIn("data:image/png;base64,", self.page)
        self.assertIn('class="mvc-legend"', self.page)

    def test_percentages_are_italian(self):
        self.assertIsNotNone(re.search(r"\d+,\d+%", self.page))


class DisclosuresSurvive(VerdictFlow):
    """The app's stated purpose is separating sourced data from assumptions.

    These are load-bearing: a redesign may make them more readable, never
    quieter. Each one is a claim the user relies on to judge the number.
    """

    def test_profile_note_is_kept_in_full(self):
        self.assertIn("Profilo Play generico da 14 carte", self.page)
        self.assertIn("Bonus sheet e percentuali speciali possono cambiare da set a set.", self.page)

    def test_price_coverage_is_disclosed(self):
        self.assertIn("Copertura prezzi non foil", self.page)

    def test_imputation_is_disclosed(self):
        self.assertIn("imputati con la mediana dello stesso pool", self.page)

    def test_pack_art_caveat_is_kept(self):
        self.assertIn("non fornisce l’immagine ufficiale della confezione", self.page)

    def test_expander_defaults_match_the_design(self):
        states = {e.label: e.proto.expanded for e in self.at.expander}
        self.assertTrue(next(v for k, v in states.items() if "Carte più preziose" in k))
        self.assertFalse(next(v for k, v in states.items() if "Assunzioni" in k))

    def test_methodology_tab_is_intact(self):
        self.assertIn("Limiti inevitabili", " ".join(s.value for s in self.at.subheader))


class RefusesToInventAProfile(unittest.TestCase):
    """A set with no booster-marked cards must collapse to 'fixed', and a
    fixed product with nothing selected must warn instead of guessing."""

    @classmethod
    def setUpClass(cls):
        import mvc.scryfall
        import mvc.ui.pages  # noqa: F401

        cls._patches = [
            mock.patch("mvc.scryfall.fetch_all_sets", side_effect=support.load_sets),
            mock.patch("mvc.ui.pages.fetch_set_cards", side_effect=_fake_fetch_set_cards),
        ]
        for patch in cls._patches:
            patch.start()
        cls.at = AppTest.from_file(APP, default_timeout=120)
        cls.at.run()

    @classmethod
    def tearDownClass(cls):
        for patch in cls._patches:
            patch.stop()

    def test_boosterless_set_offers_only_fixed(self):
        # The default selection is the newest set, which the fixture serves
        # with no cards at all.
        self.assertEqual(self.at.selectbox[1].options, ["Contenuto fisso / Secret Lair"])

    def test_submitting_an_empty_fixed_product_warns_rather_than_valuing(self):
        self.at.button[0].click().run()
        self.assertTrue(any("Seleziona almeno una carta" in w.value for w in self.at.warning))
        self.assertNotIn('class="mvc-verdict"', " ".join(m.value for m in self.at.markdown if m.value))


if __name__ == "__main__":
    unittest.main()
