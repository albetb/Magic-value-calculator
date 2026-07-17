# -*- coding: utf-8 -*-
"""The display-only pieces: chrome, set preview, and the verdict block.

The read-only surfaces here are hand-written HTML rather than `st.metric` /
`st.dataframe` / `st.image`, because the design needs accent top-bars, signed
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
    SET_TYPE_LABELS,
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
          <div class="mvc-eyebrow">MAGIC: THE GATHERING · EXPECTED VALUE</div>
          <h1>Questa bustina vale il prezzo?</h1>
          <p>Scegli il set e il prodotto, inserisci il prezzo visto in negozio e confrontalo
          con il valore atteso delle carte e con il rischio reale di apertura.</p>
        </div>
        """)


STEPS = (
    ("1", "Trova l’espansione", "Cerca per nome o codice set"),
    ("2", "Descrivi quello che hai trovato", "Tipo di prodotto e prezzo"),
    ("3", "Verdetto", "Valore atteso e rischio reale"),
)


def render_step_flow() -> None:
    cells = "".join(
        f'<div class="mvc-step"><div class="mvc-step-num">{esc(number)}</div>'
        f'<div style="min-width:0"><div class="mvc-step-title">{esc(title)}</div>'
        f'<div class="mvc-step-sub">{esc(sub)}</div></div></div>'
        for number, title, sub in STEPS
    )
    _html(f'<div class="mvc-steps">{cells}</div>')


def section_header(number: str, title: str) -> None:
    _html(f'<div class="mvc-section"><span class="mvc-section-badge">{esc(number)}</span>'
        f"<h2>{esc(title)}</h2></div>")


# --------------------------------------------------------------------------
# Set preview
# --------------------------------------------------------------------------
def render_set_preview(set_info: SetInfo, cards: list[CardRecord], related_sets: list[SetInfo]) -> None:
    symbol_url = safe_url(set_info.icon_svg_uri)
    if symbol_url:
        symbol = (
            f'<div class="mvc-symbol"><i style="-webkit-mask-image:url({symbol_url});'
            f"mask-image:url({symbol_url})\"></i></div>"
        )
    else:
        symbol = '<div class="mvc-symbol"></div>'

    type_label = SET_TYPE_LABELS.get(set_info.set_type, set_info.set_type)
    tags = "".join(
        (
            f'<span class="mvc-tag mvc-tag-code">{esc(set_info.code.upper())}</span>',
            f'<span class="mvc-tag">{esc(type_label)}</span>',
            f'<span class="mvc-tag">{esc(set_info.released_at or "data non disponibile")}</span>',
            f'<span class="mvc-tag">{esc(set_info.card_count)} stampe</span>',
        )
    )

    set_url = safe_url(set_info.scryfall_uri)
    link = f'<a href="{set_url}" target="_blank">Apri il set su Scryfall →</a>' if set_url else ""

    related_note = ""
    if related_sets:
        names = ", ".join(f"{item.name} ({item.code.upper()})" for item in related_sets[:5])
        related_note = (
            f'<p class="mvc-caveat">Set collegati rilevati: {esc(names)}. '
            "Non sono inclusi automaticamente senza probabilità ufficiali.</p>"
        )

    preview = max(
        (card for card in cards if card.art_crop_url),
        key=lambda card: max(card.nonfoil_price or 0.0, card.foil_price or 0.0),
        default=None,
    )
    art_url = safe_url(preview.art_crop_url) if preview else None
    if art_url:
        art = f'<img class="mvc-artcrop" src="{art_url}" alt="Anteprima carte del set">'
    else:
        art = '<div class="mvc-artcrop-empty">Nessuna anteprima disponibile</div>'

    _html(f"""
        <div class="mvc-setcard">
          {symbol}
          <div style="min-width:0">
            <div class="mvc-setname">{esc(set_info.name)}</div>
            <div class="mvc-tags">{tags}</div>
            {link}
            {related_note}
            <p class="mvc-caveat">Scryfall non fornisce l’immagine ufficiale della confezione:
            l’immagine mostrata è un’anteprima del set.</p>
          </div>
          {art}
        </div>
        """)


def render_product_panel(product_label: str, note: str | None) -> None:
    note_html = f'<div class="mvc-step-sub" style="font-size:12px">{esc(note)}</div>' if note else ""
    _html(f"""
        <div class="mvc-panel" style="padding:16px 18px; margin-bottom:14px;">
          <div class="mvc-label">Prodotto</div>
          <div style="font-family:{theme.FONT_DISPLAY}; font-weight:600; font-size:16px; margin-bottom:4px;">
            {esc(product_label)}</div>
          {note_html}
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
      <div class="mvc-metric mvc-metric-primary" style="border-color:{value_bar}44;
           box-shadow: 0 0 0 1px {value_bar}15, 0 8px 24px -12px #000;">
        <div class="mvc-metric-topbar" style="background:{value_bar};"></div>
        <div class="mvc-metric-label">Valore pratico atteso</div>
        <div class="mvc-metric-row">
          <div class="mvc-metric-value">{esc(format_eur(result.practical_mean))}</div>
          <div class="mvc-metric-delta" style="color:{edge_color};">
            <span>{arrow}</span> {sign}{esc(format_eur(abs(result.edge)))}</div>
        </div>
      </div>
      <div class="mvc-metric mvc-metric-primary" style="border-color:{theme.ACCENT}44;
           box-shadow: 0 0 0 1px {theme.ACCENT}15, 0 8px 24px -12px #000;">
        <div class="mvc-metric-topbar" style="background:{theme.ACCENT};"></div>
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


def _reading_html(result: EvaluationResult) -> str:
    ratio_color = theme.GOOD if result.ratio >= 1 else theme.TEXT_SECONDARY
    if result.confidence in {"Bassa", "Insufficiente"}:
        ratio_color = theme.TEXT_SECONDARY
    return f"""
    <div class="mvc-panel mvc-reading">
      <div class="mvc-panel-title" style="margin-bottom:12px;">Come leggere il risultato</div>
      <p>La media può essere alzata da poche chase card. La mediana descrive meglio una busta
      tipica; la probabilità di rientro confronta ogni simulazione con il prezzo pagato.</p>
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


def _coverage_html(result: EvaluationResult) -> str:
    return f"""
    <div class="mvc-strip" style="background:transparent; border:none; padding:20px 0;">
      Copertura prezzi non foil: <strong>{esc(format_pct(result.coverage_nonfoil))}</strong> ·
      foil: <strong>{esc(format_pct(result.coverage_foil))}</strong>.
      I prezzi mancanti sono imputati con la mediana dello stesso pool e abbassano l’affidabilità.
    </div>
    """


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


# --------------------------------------------------------------------------
# Result
# --------------------------------------------------------------------------
def render_result(result: EvaluationResult, cards: list[CardRecord]) -> None:
    _html(_verdict_banner_html(result))
    _html(_metric_row_html(result))
    _html(_strip_html(result))

    # A fixed product has a single sample, so there is no distribution to draw.
    if len(result.practical_samples) > 1:
        _html(f'<div class="mvc-grid-3-2">{_histogram_html(result)}{_reading_html(result)}</div>')

    with st.expander("Carte più preziose e copertura dei prezzi", expanded=True):
        _html(_cards_grid_html(top_cards(cards))
            + _coverage_html(result)
            + _rarity_table_html(cards))

    with st.expander("Assunzioni usate in questo calcolo"):
        if result.components:
            component_text = ", ".join(
                f"{count}× {PRODUCT_LABELS[key].replace(' (stima sperimentale)', '')}"
                for key, count in result.components.items()
                if count > 0
            )
            st.write(f"Composizione per confezione: **{component_text}**.")
        for note in result.profile_notes:
            st.write(f"- {note}")
        st.write(
            "Il valore pratico esclude le carte sotto la soglia di vendita scelta e applica la percentuale di "
            "realizzo impostata. Accessori e valore da collezione del prodotto ancora sigillato non sono inclusi."
        )
