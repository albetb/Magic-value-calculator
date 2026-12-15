# -*- coding: utf-8 -*-
"""Drives the real app end-to-end through Streamlit's own test runner.

Hermetic: the two Scryfall fetches are patched to serve fixtures, so this
never touches the network and never waits on a rate limit.

Things to know before adding to this:

* Assert on `at.markdown`, not `at.metric`. The read-only surfaces are
  hand-written HTML, so `at.metric` / `at.title` are empty by design.
* Find widgets by `key` (`b_*` boosters, `sl_*` Secret Lair), not by
  position: both tabs render on every run, so indices shift.
* The fake fetch serves the BLB fixture for `blb` and for `sld`, and the BLB
  fixture *with every booster flag stripped* for `trk` — the newest set and
  so the default selection — which is how the inference path is exercised.
"""

from __future__ import annotations

import re
import unittest
from dataclasses import dataclass
from unittest import mock

from streamlit.testing.v1 import AppTest

from mvc.models import INFERRED_BOOSTER_NOTE
from tests import support

APP = str(support.ROOT / "app.py")
INFERRED_SET_CODE = "trk"


def _stripped_cards() -> list[dict]:
    return [{**card, "booster": False} for card in support.load_raw_cards()]


def _fake_fetch_set_cards(set_code: str):
    code = set_code.lower().strip()
    if code in {support.FIXTURE_SET_CODE, "sld"}:
        return support.load_raw_cards()
    if code == INFERRED_SET_CODE:
        return _stripped_cards()
    return []


def _start(fetch=_fake_fetch_set_cards):
    import mvc.scryfall
    import mvc.ui.pages  # noqa: F401  (import so the patch target exists)

    # Patch where each name is *used*: app.py re-executes on every run so it
    # picks up mvc.scryfall, but mvc.ui.pages is imported once and binds
    # fetch_set_cards into its own namespace.
    patches = [
        mock.patch("mvc.scryfall.fetch_all_sets", side_effect=support.load_sets),
        mock.patch("mvc.ui.pages.fetch_set_cards", side_effect=fetch),
    ]
    for patch in patches:
        patch.start()
    at = AppTest.from_file(APP, default_timeout=120)
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at, patches


def _select_set(at, key: str, code: str):
    box = at.selectbox(key=key)
    index = next(i for i, option in enumerate(box.options) if f"· {code.upper()} ·" in option)
    box.select_index(index).run()


def _page(at) -> str:
    return " ".join(m.value for m in at.markdown if m.value)


@dataclass
class _Run:
    at: AppTest
    patches: list


class _AppCase(unittest.TestCase):
    run_: _Run

    @classmethod
    def tearDownClass(cls):
        for patch in cls.run_.patches:
            patch.stop()

    @property
    def at(self) -> AppTest:
        return self.run_.at

    @property
    def page(self) -> str:
        return _page(self.at)


class AppFlow(_AppCase):
    @classmethod
    def setUpClass(cls):
        cls.run_ = _Run(*_start())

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

    def test_secret_lair_is_not_offered_among_boosters(self):
        self.assertNotIn("Contenuto fisso / Secret Lair", self.at.selectbox(key="b_product").options)

    def test_secret_lair_tab_fetches_nothing_until_a_set_is_chosen(self):
        self.assertIsNone(self.at.selectbox(key="sl_set").value)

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


class VerdictFlow(_AppCase):
    """Pick a real set, pick a product, submit, and read the verdict."""

    @classmethod
    def setUpClass(cls):
        at, patches = _start()
        _select_set(at, "b_set", support.FIXTURE_SET_CODE)
        at.selectbox(key="b_product").set_value("play").run()
        at.button(key="b_submit").click().run()
        assert not at.exception, [e.value for e in at.exception]
        cls.run_ = _Run(at, patches)

    def test_set_line_uses_scryfall_assets(self):
        self.assertIn('class="mvc-setline"', self.page)
        self.assertIn("Bloomburrow", self.page)
        self.assertIn("mask-image", self.page)

    def test_flagged_set_is_not_marked_as_inferred(self):
        self.assertNotIn("ricavate dalla numerazione", self.page)

    def test_play_booster_is_offered_for_a_play_era_set(self):
        self.assertIn("Play Booster", self.at.selectbox(key="b_product").options)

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

    def test_editing_an_input_hides_the_stale_verdict(self):
        at, patches = _start()
        try:
            _select_set(at, "b_set", support.FIXTURE_SET_CODE)
            at.button(key="b_submit").click().run()
            self.assertIn('class="mvc-verdict"', _page(at))
            at.number_input(key="b_price").set_value(9.0).run()
            self.assertNotIn('class="mvc-verdict"', _page(at))
        finally:
            for patch in patches:
                patch.stop()


class DisclosuresSurvive(VerdictFlow):
    """The app's stated purpose is separating sourced data from assumptions.

    These are load-bearing: a redesign may make them more readable, never
    quieter. Each one is a claim the user relies on to judge the number.
    """

    def test_assumptions_open_from_the_reading_panel(self):
        self.assertIn('class="mvc-help"', self.page)
        self.assertIn("Su cosa si basa la stima", self.page)
        reading = self.page[self.page.index('class="mvc-panel mvc-reading"'):]
        self.assertIn('class="mvc-help"', reading[: reading.index("Rapporto valore/prezzo")])

    def test_profile_note_is_kept_in_full(self):
        self.assertIn("Profilo Play generico da 14 carte", self.page)
        self.assertIn("Bonus sheet e percentuali speciali possono cambiare da set a set.", self.page)

    def test_price_coverage_is_disclosed(self):
        self.assertIn("Copertura prezzi non foil", self.page)

    def test_imputation_is_disclosed(self):
        self.assertIn("imputati con la mediana dello stesso pool", self.page)

    def test_methodology_tab_is_intact(self):
        self.assertIn("Limiti inevitabili", " ".join(s.value for s in self.at.subheader))


class InfersBoosterPrints(_AppCase):
    """A standalone set Scryfall has not flagged yet still gets boosters,
    and says so before and after the calculation."""

    @classmethod
    def setUpClass(cls):
        at, patches = _start()
        # The default selection is the newest set, served with no flags.
        assert f"· {INFERRED_SET_CODE.upper()} ·" in at.selectbox(key="b_set").options[0]
        at.selectbox(key="b_product").set_value("play").run()
        at.button(key="b_submit").click().run()
        cls.run_ = _Run(at, patches)

    def test_boosters_are_offered(self):
        self.assertIn("Play Booster", self.at.selectbox(key="b_product").options)

    def test_set_line_flags_the_inference(self):
        self.assertIn("carte da busta ricavate dalla numerazione", self.page)
        self.assertIn("281 stampe da busta", self.page)

    def test_result_discloses_the_inference(self):
        self.assertIn('class="mvc-verdict"', self.page)
        self.assertIn(INFERRED_BOOSTER_NOTE[:60], self.page)


class RefusesToInventAProfile(_AppCase):
    """A set with no usable cards warns instead of offering a product."""

    @classmethod
    def setUpClass(cls):
        cls.run_ = _Run(*_start(fetch=lambda set_code: []))

    def test_no_product_and_no_button(self):
        self.assertTrue(any("non permette ancora di ricostruire" in w.value for w in self.at.warning))
        self.assertFalse(any(box.key == "b_product" for box in self.at.selectbox))
        self.assertFalse(any(button.key == "b_submit" for button in self.at.button))


class SecretLairFlow(_AppCase):
    @classmethod
    def setUpClass(cls):
        at, patches = _start()
        _select_set(at, "sl_set", "sld")
        cls.run_ = _Run(at, patches)

    def test_empty_selection_warns_rather_than_valuing(self):
        self.at.button(key="sl_submit").click().run()
        self.assertTrue(any("Seleziona almeno una carta" in w.value for w in self.at.warning))

    def test_selected_cards_get_a_verdict(self):
        picker = self.at.multiselect(key="sl_cards")
        picker.set_value(picker.options[:3]).run()
        self.at.button(key="sl_submit").click().run()
        self.assertIn('class="mvc-verdict"', self.page)
        self.assertIn("Carte selezionate con un prezzo Scryfall", self.page)
        self.assertIn('class="mvc-help"', self.page)
        # A single deterministic value has no distribution to draw.
        self.assertNotIn("data:image/png;base64,", self.page)


if __name__ == "__main__":
    unittest.main()
