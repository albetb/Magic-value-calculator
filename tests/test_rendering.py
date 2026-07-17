# -*- coding: utf-8 -*-
"""The rendering layer's safety rules.

Two things here are load-bearing rather than cosmetic:

* A low-confidence estimate must never look like a confident buy signal.
* Everything rendered as raw HTML comes from Scryfall and must be escaped or
  refused.

The rest guards the CommonMark hazard that once rendered whole panels as
visible source.
"""

from __future__ import annotations

import unittest

from mvc.evaluation import make_verdict
from mvc.models import EvaluationResult
from mvc.ui import theme
from mvc.ui.components import _cards_grid_html, _metric_row_html, _rarity_table_html, _verdict_banner_html
from mvc.ui.markup import compact, esc, safe_url
from tests import support


def result(*, verdict="TITOLO", detail="dettaglio", style="good", confidence="Media",
           edge=12.34, ratio=1.22) -> EvaluationResult:
    return EvaluationResult(
        set_code="blb", set_name="Bloomburrow", product_key="play", product_label="Play Booster",
        components={"play": 1}, units=1, purchase_price=5.0, gross_mean=7.84, gross_median=7.0,
        practical_mean=5.0 + edge, practical_median=5.9, p10_practical=3.1, p90_practical=10.4,
        chance_break_even=0.524, chance_half_back=0.896, edge=edge, ratio=ratio,
        coverage_nonfoil=0.942, coverage_foil=0.887, confidence=confidence,
        verdict=verdict, verdict_detail=detail, verdict_style=style,
        profile_notes=(), gross_samples=(1.0, 2.0), practical_samples=(1.0, 2.0),
    )


class LowConfidenceIsNeverASellingSignal(unittest.TestCase):
    """The rule the whole app's honesty rests on."""

    def test_make_verdict_returns_info_for_low_confidence(self):
        for confidence in ("Bassa", "Insufficiente"):
            with self.subTest(confidence=confidence):
                _, _, style = make_verdict(1000.0, 5.0, 1.0, confidence)
                self.assertEqual(style, "info")

    def test_banner_shows_no_green_and_no_triumphant_glyph(self):
        for confidence in ("Bassa", "Insufficiente"):
            with self.subTest(confidence=confidence):
                verdict, detail, style = make_verdict(1000.0, 5.0, 1.0, confidence)
                html = _verdict_banner_html(result(verdict=verdict, detail=detail, style=style,
                                                   confidence=confidence))
                self.assertNotIn(theme.GOOD, html)
                self.assertNotIn(theme.GOOD_BRIGHT, html)
                self.assertNotIn("▲", html)

    def test_metric_row_goes_neutral_however_large_the_edge(self):
        for confidence in ("Bassa", "Insufficiente"):
            with self.subTest(confidence=confidence):
                html = _metric_row_html(result(style="info", confidence=confidence, edge=+38.0))
                self.assertNotIn(theme.GOOD, html)
                self.assertNotIn(theme.GOOD_BRIGHT, html)


class ConfidentRenderingStillSignals(unittest.TestCase):
    def test_positive_edge_is_green_and_up(self):
        html = _metric_row_html(result(confidence="Alta", edge=+12.0))
        self.assertIn(theme.GOOD, html)
        self.assertIn("▲", html)

    def test_negative_edge_is_red_and_down(self):
        html = _metric_row_html(result(style="bad", confidence="Alta", edge=-3.5))
        self.assertIn(theme.BAD, html)
        self.assertIn("▼", html)
        self.assertIn("−", html)

    def test_probability_bar_is_clamped_to_the_track(self):
        html = _metric_row_html(result(confidence="Alta"))
        self.assertIn("width:52.4%", html)


class BannerStates(unittest.TestCase):
    def test_each_state_uses_its_colour_and_glyph(self):
        for style, color in theme.VERDICT_COLORS.items():
            with self.subTest(style=style):
                html = _verdict_banner_html(result(style=style))
                self.assertIn(color, html)
                self.assertIn(theme.VERDICT_GLYPHS[style], html)

    def test_unknown_style_falls_back_to_info_rather_than_crashing(self):
        html = _verdict_banner_html(result(style="nonsense"))
        self.assertIn(theme.INFO, html)

    def test_every_confidence_level_has_a_chip(self):
        for confidence, color in theme.CONFIDENCE_COLORS.items():
            with self.subTest(confidence=confidence):
                html = _verdict_banner_html(result(style="info", confidence=confidence))
                self.assertIn(color, html)
                self.assertIn(f"Affidabilità: {confidence}", html)


class Escaping(unittest.TestCase):
    def test_verdict_strings_are_escaped(self):
        html = _verdict_banner_html(result(
            verdict='<img src=x onerror=alert(1)>',
            detail='"><script>alert(2)</script>',
        ))
        self.assertNotIn("<img", html)
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;img", html)
        self.assertIn("&lt;script&gt;", html)

    def test_card_names_are_escaped(self):
        cards = support.load_cards()[:1]
        hostile = cards[0].__class__(**{**cards[0].__dict__, "name": '<b>x</b>"'})
        html = _cards_grid_html([hostile])
        self.assertNotIn("<b>", html)
        self.assertIn("&lt;b&gt;", html)

    def test_esc_quotes_too(self):
        self.assertEqual(esc('a"b'), "a&quot;b")


class SafeUrl(unittest.TestCase):
    def test_accepts_scryfall_https(self):
        self.assertEqual(safe_url("https://cards.scryfall.io/normal/a.jpg"),
                         "https://cards.scryfall.io/normal/a.jpg")
        self.assertEqual(safe_url("https://scryfall.com/sets/blb"), "https://scryfall.com/sets/blb")

    def test_refuses_everything_else(self):
        for url in (
            "http://cards.scryfall.io/a.jpg",       # not https
            "https://evil.com/a.jpg",               # wrong host
            "https://scryfall.io.evil.com/a.jpg",   # suffix lookalike
            "javascript:alert(1)",
            "",
            None,
        ):
            with self.subTest(url=url):
                self.assertIsNone(safe_url(url))


class CommonMarkHazard(unittest.TestCase):
    """A <div> HTML block ends at a blank line; 4-space indents become code.

    Streamlit's dedent hides this until two builders are concatenated, at
    which point the panel renders as visible source. compact() is the fix.
    """

    def test_compact_produces_a_single_line(self):
        out = compact("<div>\n    <p>a\n    b</p>\n\n    <p>c</p>\n")
        self.assertNotIn("\n", out)

    def test_compact_keeps_word_breaks(self):
        out = compact("<p>alzata\nda poche</p>")
        self.assertIn("alzata da poche", out)

    def test_compact_leaves_no_blank_or_indented_lines(self):
        out = compact("<div>\n\n    <span>x</span>\n")
        self.assertFalse(any(line.startswith("    ") or not line.strip() for line in out.splitlines()))

    def test_real_builders_survive_concatenation(self):
        """The exact shape that broke: col-0 wrapper + indented children."""
        combined = compact(
            '<div class="mvc-grid-3-2">'
            + _rarity_table_html(support.load_cards()[:40])
            + "</div>"
        )
        self.assertNotIn("\n", combined)
        self.assertTrue(combined.startswith('<div class="mvc-grid-3-2">'))


if __name__ == "__main__":
    unittest.main()
