# -*- coding: utf-8 -*-
"""The display-only pieces: chrome, set preview, and the verdict block.

The read-only surfaces here are hand-written HTML rather than `st.metric` /
`st.dataframe` / `st.image`, because the design needs coloured card borders, signed
deltas, an inline progress bar, per-row rarity dots and hover-lift — none of
which those widgets expose. Every interactive control stays native.

Anything coming from Scryfall is external input: it goes through
`markup.esc()` (text) or `markup.safe_url()` (images and links) before it
reaches an `unsafe_allow_html` block.
"""

from __future__ import annotations

import base64
import io
import statistics
from typing import Any

import matplotlib.pyplot as plt
import streamlit as st

from ..models import (
    APP_VERSION,
    PRODUCT_LABELS,
    RARITIES,
    RARITY_LABELS,
    CardRecord,
    EvaluationResult,
    SetInfo,
)
from . import theme
from .formatting import format_eur, format_pct, format_ratio
from .markup import compact, esc, safe_url


def _html(markup: str) -> None:
    """Render an HTML block. Always go through this, never st.markdown direct."""
    st.markdown(compact(markup), unsafe_allow_html=True)


# --------------------------------------------------------------------------
# Page chrome
# --------------------------------------------------------------------------
def render_top_bar() -> None:
    _html(f"""
        <div class="mvc-topbar"><div class="mvc-topbar-inner">
          <div class="mvc-brand">
            <div class="mvc-logo"><span></span></div>
            <span class="mvc-wordmark">Magic Value Calculator</span>
            <span class="mvc-pill">v{esc(APP_VERSION)}</span>
          </div>
          <div class="mvc-status"><span class="mvc-dot-live"></span>Prezzi Scryfall · EUR</div>
        </div></div>
        """)


def render_hero() -> None:
    _html("""
        <div class="mvc-hero">
          <h1>Questa bustina vale il prezzo?</h1>
          <p>Scegli il set e il prodotto, scrivi quanto costa: l’app simula migliaia di aperture
          e ti dice quanto valgono davvero le carte che troverai.</p>
        </div>
        """)


# --------------------------------------------------------------------------
# Set line
# --------------------------------------------------------------------------
def render_set_line(set_info: SetInfo, booster_count: int, inferred: bool) -> None:
    """One compact line under the set picker: what was loaded, and from where."""
    symbol_url = safe_url(set_info.icon_svg_uri)
    symbol = (
        f'<i style="-webkit-mask-image:url({symbol_url});mask-image:url({symbol_url})"></i>'
        if symbol_url
        else ""
    )
    set_url = safe_url(set_info.scryfall_uri)
    link = f'<a href="{set_url}" target="_blank">Scryfall →</a>' if set_url else ""
    source = (
        '<span class="mvc-setline-flag">carte da busta ricavate dalla numerazione</span>'
        if inferred
        else ""
    )
    _html(f"""
        <div class="mvc-setline">
          <div class="mvc-setline-symbol">{symbol}</div>
          <div class="mvc-setline-text">
            <strong>{esc(set_info.name)}</strong>
            <span>{esc(set_info.code.upper())} · {esc(set_info.released_at or "data n/d")} ·
            {esc(booster_count)} stampe da busta</span>
            {source}
          </div>
          {link}
        </div>
        """)


# --------------------------------------------------------------------------
# Result: data helpers
# --------------------------------------------------------------------------
def top_cards(cards: list[CardRecord], limit: int = 5) -> list[CardRecord]:
    """The most valuable cards, one print per mechanically unique card."""
    ranked = sorted(
        cards,
        key=lambda card: max(card.nonfoil_price or 0.0, card.foil_price or 0.0),
        reverse=True,
    )
    top: list[CardRecord] = []
    seen: set[str] = set()
    for card in ranked:
        if card.oracle_id in seen:
            continue
        seen.add(card.oracle_id)
        top.append(card)
        if len(top) == limit:
            break
    return top


def rarity_rows(cards: list[CardRecord]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for rarity in RARITIES:
        rarity_cards = [card for card in cards if card.rarity == rarity]
        nonfoil = [card.nonfoil_price for card in rarity_cards if card.nonfoil_price is not None]
        foil = [card.foil_price for card in rarity_cards if card.foil_price is not None]
        rows.append(
            {
                "Rarità": RARITY_LABELS[rarity],
                "Carte": len(rarity_cards),
                "Media non foil": format_eur(statistics.fmean(nonfoil)) if nonfoil else "n/d",
                "Media foil": format_eur(statistics.fmean(foil)) if foil else "n/d",
                "Massimo": format_eur(max(nonfoil + foil)) if nonfoil or foil else "n/d",
            }
        )
    return rows


# --------------------------------------------------------------------------
# Result: HTML blocks
# --------------------------------------------------------------------------
def _verdict_banner_html(result: EvaluationResult) -> str:
    style = result.verdict_style if result.verdict_style in theme.VERDICT_COLORS else "info"
    color = theme.VERDICT_COLORS[style]
    headline = theme.VERDICT_HEADLINE[style]
    glyph = theme.VERDICT_GLYPHS[style]
    chip_color = theme.CONFIDENCE_COLORS.get(result.confidence, theme.TEXT_SOFT)

    return f"""
    <div class="mvc-verdict" style="border-color:{color}33;">
      <div class="mvc-verdict-bar" style="background:{color};"></div>
      <div class="mvc-verdict-body">
        <div class="mvc-verdict-head">
          <span class="mvc-verdict-icon" style="background:{color}22; color:{color};">{glyph}</span>
          <h3 style="color:{headline};">{esc(result.verdict)}</h3>
          <span class="mvc-chip" style="color:{chip_color}; background:{chip_color}1a; border:1px solid {chip_color}40;">
            <i style="background:{chip_color};"></i>Affidabilità: {esc(result.confidence)}</span>
        </div>
        <p>{esc(result.verdict_detail)}</p>
      </div>
    </div>
    """


def _metric_row_html(result: EvaluationResult) -> str:
    # A Bassa/Insufficiente estimate must never read as a confident buy signal,
    # so the value card drops its green/red signalling and goes neutral.
    low_confidence = result.confidence in {"Bassa", "Insufficiente"}
    if low_confidence:
        edge_color = theme.TEXT_SOFT
        value_bar = theme.INFO
    else:
        edge_color = theme.GOOD if result.edge >= 0 else theme.BAD
        value_bar = edge_color
    arrow = "▲" if result.edge >= 0 else "▼"
    sign = "+" if result.edge >= 0 else "−"
    probability = max(0.0, min(1.0, result.chance_break_even))

    return f"""
    <div class="mvc-metrics">
      <div class="mvc-metric">
        <div class="mvc-metric-label">Prezzo pagato</div>
        <div class="mvc-metric-value">{esc(format_eur(result.purchase_price))}</div>
      </div>
      <div class="mvc-metric">
        <div class="mvc-metric-label">Valore di mercato</div>
        <div class="mvc-metric-value">{esc(format_eur(result.gross_mean))}</div>
      </div>
      <div class="mvc-metric mvc-metric-primary" style="border-color:{value_bar}99;">
        <div class="mvc-metric-label">Valore pratico atteso</div>
        <div class="mvc-metric-row">
          <div class="mvc-metric-value">{esc(format_eur(result.practical_mean))}</div>
          <div class="mvc-metric-delta" style="color:{edge_color};">
            <span>{arrow}</span> {sign}{esc(format_eur(abs(result.edge)))}</div>
        </div>
      </div>
      <div class="mvc-metric mvc-metric-primary" style="border-color:{theme.ACCENT}99;">
        <div class="mvc-metric-label">Probabilità di rientro</div>
        <div class="mvc-metric-row">
          <div class="mvc-metric-value">{esc(format_pct(result.chance_break_even))}</div>
        </div>
        <div class="mvc-progress"><i style="width:{probability * 100:.1f}%;"></i></div>
      </div>
    </div>
    """


def _strip_html(result: EvaluationResult) -> str:
    return f"""
    <div class="mvc-strip">
      Mediana pratica <strong>{esc(format_eur(result.practical_median))}</strong> ·
      80% delle simulazioni tra <strong>{esc(format_eur(result.p10_practical))}</strong> e
      <strong>{esc(format_eur(result.p90_practical))}</strong> ·
      probabilità di recuperare almeno metà prezzo
      <strong>{esc(format_pct(result.chance_half_back))}</strong>.
    </div>
    """


def _histogram_png(result: EvaluationResult) -> str:
    """Render the distribution as a transparent PNG that sits inside the panel."""
    fig, ax = plt.subplots(figsize=(8, 3.2))
    fig.patch.set_alpha(0)
    ax.set_facecolor("none")

    ax.hist(result.practical_samples, bins=55, color=theme.ACCENT, alpha=0.9)
    ax.axvline(result.purchase_price, color=theme.BAD, linewidth=2)
    ax.axvline(result.practical_median, color=theme.TEXT_SECONDARY, linestyle="--", linewidth=2)

    ax.spines[["top", "right"]].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(theme.TEXT_DIM)
    # The PNG is scaled to the panel width, so apparent text size is
    # fontsize * panel_px / (figwidth_in * 72) and is independent of dpi;
    # dpi only buys crispness. At the ~690px panel these land near 11-12px.
    ax.tick_params(colors=theme.TEXT_DIM, labelsize=9)
    ax.set_xlabel("Euro", color=theme.TEXT_DIM, fontsize=10)
    ax.set_ylabel("Simulazioni", color=theme.TEXT_DIM, fontsize=10)
    ax.grid(axis="y", color=theme.BORDER, linewidth=0.8)
    ax.set_axisbelow(True)

    buffer = io.BytesIO()
    fig.savefig(buffer, format="png", dpi=180, transparent=True, bbox_inches="tight")
    plt.close(fig)
    return base64.b64encode(buffer.getvalue()).decode("ascii")


def _histogram_html(result: EvaluationResult) -> str:
    png = _histogram_png(result)
    runs = len(result.practical_samples)
    return f"""
    <div class="mvc-panel">
      <div class="mvc-panel-title">Distribuzione simulata del valore pratico</div>
      <div class="mvc-panel-sub">{esc(f"{runs:,}".replace(",", "."))} aperture simulate · Euro</div>
      <img src="data:image/png;base64,{png}" style="width:100%; display:block;"
           alt="Istogramma del valore pratico simulato">
      <div class="mvc-legend">
        <span><span class="k-line"></span>Prezzo pagato</span>
        <span><span class="k-dash"></span>Mediana</span>
        <span><span class="k-box"></span>Simulazioni</span>
      </div>
    </div>
    """


def _reading_html(result: EvaluationResult, help_html: str) -> str:
    ratio_color = theme.GOOD if result.ratio >= 1 else theme.TEXT_SECONDARY
    if result.confidence in {"Bassa", "Insufficiente"}:
        ratio_color = theme.TEXT_SECONDARY
    if len(result.practical_samples) > 1:
        reading = (
            "La media può essere alzata da poche chase card. La mediana descrive meglio una busta "
            "tipica; la probabilità di rientro confronta ogni simulazione con il prezzo pagato."
        )
    else:
        reading = (
            "Il contenuto è noto, quindi il valore è uno solo: la somma delle carte selezionate, "
            "scontata per il valore pratico."
        )
    return f"""
    <div class="mvc-panel mvc-reading">
      <div class="mvc-reading-head">
        <div class="mvc-panel-title">Come leggere il risultato</div>
        {help_html}
      </div>
      <p>{esc(reading)}</p>
      <div class="mvc-ratio">
        <span>Rapporto valore/prezzo</span>
        <strong style="color:{ratio_color};">{esc(format_ratio(result.ratio))}</strong>
      </div>
    </div>
    """


def _cards_grid_html(cards: list[CardRecord]) -> str:
    tiles = []
    for card in cards:
        image = safe_url(card.image_url)
        link = safe_url(card.scryfall_uri)
        best = max(card.nonfoil_price or 0.0, card.foil_price or 0.0)
        art = (
            f'<img src="{image}" alt="{esc(card.name)}" loading="lazy">'
            if image
            else '<div class="mvc-card-blank"></div>'
        )
        body = (
            f'{art}<div class="mvc-card-name">{esc(card.name)}</div>'
            f'<div class="mvc-card-price">fino a {esc(format_eur(best))}</div>'
        )
        if link:
            tiles.append(f'<a class="mvc-card" href="{link}" target="_blank">{body}</a>')
        else:
            tiles.append(f'<div class="mvc-card">{body}</div>')
    return f'<div class="mvc-cards">{"".join(tiles)}</div>'


def _rarity_table_html(cards: list[CardRecord]) -> str:
    head = (
        '<div class="mvc-rarity-head"><span>RARITÀ</span><span class="mvc-num">CARTE</span>'
        '<span class="mvc-num">MEDIA NF</span><span class="mvc-num">MEDIA FOIL</span>'
        '<span class="mvc-num">MASSIMO</span></div>'
    )
    body = []
    for row in rarity_rows(cards):
        dot = theme.RARITY_DOT_COLORS.get(row["Rarità"], theme.TEXT_SOFT)
        body.append(
            f'<div class="mvc-rarity-row">'
            f'<span class="mvc-rarity-name"><i style="background:{dot};"></i>{esc(row["Rarità"])}</span>'
            f'<span class="mvc-num-soft">{esc(row["Carte"])}</span>'
            f'<span class="mvc-num">{esc(row["Media non foil"])}</span>'
            f'<span class="mvc-num">{esc(row["Media foil"])}</span>'
            f'<span class="mvc-num">{esc(row["Massimo"])}</span></div>'
        )
    return f'<div class="mvc-rarity">{head}{"".join(body)}</div>'


def _assumptions_html(result: EvaluationResult, extra_notes: tuple[str, ...]) -> str:
    """What the number rests on, opened from the "?" in the reading panel."""
    items: list[str] = []
    if result.components:
        component_text = ", ".join(
            f"{count}× {PRODUCT_LABELS[key].replace(' (stima sperimentale)', '')}"
            for key, count in result.components.items()
            if count > 0
        )
        items.append(f"Composizione per confezione: <strong>{esc(component_text)}</strong>.")
    items.extend(esc(note) for note in (*result.profile_notes, *extra_notes))
    if result.product_key == "fixed":
        coverage = result.coverage_foil if result.coverage_foil else result.coverage_nonfoil
        items.append(
            f"Carte selezionate con un prezzo Scryfall: <strong>{esc(format_pct(coverage))}</strong>. "
            "I prezzi mancanti sono imputati con la mediana delle carte selezionate e abbassano l’affidabilità."
        )
    else:
        items.append(
            f"Copertura prezzi non foil: <strong>{esc(format_pct(result.coverage_nonfoil))}</strong> · "
            f"foil: <strong>{esc(format_pct(result.coverage_foil))}</strong>. "
            "I prezzi mancanti sono imputati con la mediana dello stesso pool e abbassano l’affidabilità."
        )
    items.append(
        "Il valore pratico esclude le carte sotto la soglia di vendita scelta e applica la percentuale di "
        "realizzo impostata. Accessori e valore da collezione del prodotto ancora sigillato non sono inclusi."
    )
    rows = "".join(f"<li>{item}</li>" for item in items)
    # A <details> styled as a modal: no script, no extra Streamlit widget, and
    # the text stays in the page. While it is open the summary's ::before
    # covers the viewport, so a click anywhere outside the dialog closes it.
    return f"""
    <details class="mvc-help">
      <summary aria-label="Su cosa si basa la stima" title="Su cosa si basa la stima">?</summary>
      <div class="mvc-help-dialog" role="dialog" aria-label="Su cosa si basa la stima">
        <div class="mvc-panel-title">Su cosa si basa la stima</div>
        <ul>{rows}</ul>
        <div class="mvc-help-close">Clicca fuori dal riquadro per chiudere.</div>
      </div>
    </details>
    """


# --------------------------------------------------------------------------
# Result
# --------------------------------------------------------------------------
def render_result(
    result: EvaluationResult, cards: list[CardRecord], extra_notes: tuple[str, ...] = ()
) -> None:
    _html(_verdict_banner_html(result))
    _html(_metric_row_html(result))
    reading = _reading_html(result, _assumptions_html(result, extra_notes))
    if len(result.practical_samples) > 1:
        _html(_strip_html(result))
        _html(f'<div class="mvc-grid-3-2">{_histogram_html(result)}{reading}</div>')
    else:
        # A fixed product has a single sample, so there is no distribution to draw.
        _html(reading)

    with st.expander("Carte più preziose e prezzi per rarità"):
        _html(f'<div class="mvc-topcards">{_cards_grid_html(top_cards(cards))}{_rarity_table_html(cards)}</div>')
