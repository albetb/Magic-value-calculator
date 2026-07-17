# -*- coding: utf-8 -*-
"""Design tokens and the stylesheet injected into the page.

The palette lives here in Python rather than only in CSS, because three
consumers need the same values: the stylesheet below, the HTML builders in
`components.py`, and the matplotlib histogram — which cannot read CSS.

Semantic states are fixed and independent of MTG's own colour pie:
green = good deal, red = bad deal, amber = grey zone / speculative,
blue = experimental or insufficient data.
"""

from __future__ import annotations

# --- Palette ---------------------------------------------------------------
BG = "#0c0f14"
BAR = "#0e1218"
SURFACE = "#10151b"
SURFACE_RAISED = "#12181f"
INSET = "#1a2129"
WELL = "#171d25"
STRIP = "#0e1319"
TABLE_HEAD = "#141a22"
BORDER = "#1c222b"
BORDER_STRONG = "#262c37"

TEXT = "#e6e9ee"
TEXT_BRIGHT = "#f2f5f9"
TEXT_SECONDARY = "#cdd4de"
TEXT_BODY = "#b6c0cd"
TEXT_MUTED = "#9aa4b2"
TEXT_SOFT = "#8b95a5"
TEXT_LABEL = "#7c8697"
TEXT_DIM = "#6b7686"
TEXT_DIMMER = "#5f6a79"

ACCENT = "#4db8e8"
ACCENT_HOVER = "#7fd0f2"
ACCENT_DEEP = "#2b7fb8"

GOOD = "#3fb950"
GOOD_BRIGHT = "#61d178"
WARN = "#d9a63a"
BAD = "#e5534b"
INFO = "#4a9eff"

# --- Semantic maps ---------------------------------------------------------
# verdict_style (from make_verdict) -> the state colour driving the banner.
# make_verdict already returns "info" for both Bassa and Insufficiente, which
# is what keeps a low-confidence estimate from ever rendering green.
VERDICT_COLORS = {"good": GOOD, "warn": WARN, "bad": BAD, "info": INFO}

# The headline sits on a dark surface; only green needs lifting for contrast.
VERDICT_HEADLINE = {"good": GOOD_BRIGHT, "warn": WARN, "bad": BAD, "info": INFO}

# Sober glyphs. "info" covers the low-confidence verdicts, so it must never
# read as a celebration.
VERDICT_GLYPHS = {"good": "▲", "warn": "!", "bad": "▼", "info": "i"}

CONFIDENCE_COLORS = {
    "Alta": GOOD,
    "Media": ACCENT,
    "Bassa": WARN,
    "Insufficiente": TEXT_SOFT,
}

RARITY_DOT_COLORS = {
    "Comuni": "#8b95a5",
    "Non comuni": "#b8c1cc",
    "Rare": "#d9a63a",
    "Mitiche": "#e5804b",
}

FONT_DISPLAY = "'Space Grotesk', system-ui, sans-serif"
FONT_BODY = "'Inter', system-ui, sans-serif"


STATIC_CSS = f"""
<style>
@import url('https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@400;500;600;700&family=Inter:wght@400;500;600&display=swap');

:root {{
    --mvc-bg: {BG};
    --mvc-bar: {BAR};
    --mvc-surface: {SURFACE};
    --mvc-surface-raised: {SURFACE_RAISED};
    --mvc-inset: {INSET};
    --mvc-well: {WELL};
    --mvc-strip: {STRIP};
    --mvc-border: {BORDER};
    --mvc-border-strong: {BORDER_STRONG};
    --mvc-text: {TEXT};
    --mvc-text-bright: {TEXT_BRIGHT};
    --mvc-text-secondary: {TEXT_SECONDARY};
    --mvc-text-body: {TEXT_BODY};
    --mvc-text-muted: {TEXT_MUTED};
    --mvc-text-soft: {TEXT_SOFT};
    --mvc-text-label: {TEXT_LABEL};
    --mvc-text-dim: {TEXT_DIM};
    --mvc-text-dimmer: {TEXT_DIMMER};
    --mvc-accent: {ACCENT};
    --mvc-accent-hover: {ACCENT_HOVER};
    --mvc-good: {GOOD};
    --mvc-warn: {WARN};
    --mvc-bad: {BAD};
    --mvc-info: {INFO};
    --mvc-display: {FONT_DISPLAY};
    --mvc-body: {FONT_BODY};
}}

/* ---------- App chrome ---------- */
html, body, [data-testid="stAppViewContainer"] {{
    background: var(--mvc-bg);
    font-family: var(--mvc-body);
    color: var(--mvc-text);
    -webkit-font-smoothing: antialiased;
}}
/* The design supplies its own top bar, so Streamlit's floating toolbar goes. */
[data-testid="stHeader"] {{ display: none; }}
[data-testid="stToolbar"] {{ display: none; }}
footer {{ display: none; }}
#MainMenu {{ display: none; }}

[data-testid="stMain"] .block-container {{
    max-width: 1180px;
    padding: 0 28px 80px 28px;
}}

/* The top bar full-bleeds with negative viewport margins, but 100vw counts the
   vertical scrollbar, so it lands ~15px wider than the available width and
   raises a horizontal scrollbar. Clip the overflow instead. `clip` — not
   `hidden` — because it does not create a scroll container, so the bar's
   position: sticky keeps working. */
[data-testid="stAppViewContainer"], [data-testid="stMain"] {{ overflow-x: clip; }}

/* Scrollbars carry the accent: a faint tinted channel with a solid thumb.
   scrollbar-color is the Firefox equivalent of the -webkit- rules below. */
* {{ scrollbar-width: thin; scrollbar-color: {ACCENT} {ACCENT}1a; }}
::-webkit-scrollbar {{ width: 10px; height: 10px; }}
::-webkit-scrollbar-track {{ background: {ACCENT}1a; border-radius: 6px; }}
::-webkit-scrollbar-thumb {{ background: {ACCENT}; border-radius: 6px; }}
::-webkit-scrollbar-thumb:hover {{ background: {ACCENT_HOVER}; }}
::-webkit-scrollbar-corner {{ background: transparent; }}

a, [data-testid="stMarkdownContainer"] a {{
    color: var(--mvc-accent);
    text-decoration: none;
}}
a:hover, [data-testid="stMarkdownContainer"] a:hover {{
    color: var(--mvc-accent-hover);
    text-decoration: underline;
}}

/* ---------- Top bar ---------- */
.mvc-topbar {{
    position: sticky;
    top: 0;
    z-index: 999;
    background: var(--mvc-bar);
    border-bottom: 1px solid var(--mvc-border);
    /* Full-bleed out of the centred block container, with the inner row kept
       on the 1180px grid. max() keeps the padding valid below 1124px, where
       the calc() would go negative and drop the declaration. */
    margin-left: calc(50% - 50vw);
    margin-right: calc(50% - 50vw);
    padding: 0 max(28px, calc(50vw - 562px));
}}
.mvc-topbar-inner {{
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 14px 0;
    gap: 12px;
}}
.mvc-brand {{ display: flex; align-items: center; gap: 12px; min-width: 0; }}
.mvc-logo {{
    width: 30px; height: 30px; border-radius: 7px; flex-shrink: 0;
    background: linear-gradient(135deg, {ACCENT}, {ACCENT_DEEP});
    box-shadow: 0 0 0 1px {ACCENT_DEEP} inset;
    display: flex; align-items: center; justify-content: center;
}}
.mvc-logo span {{
    width: 13px; height: 17px; border-radius: 2px;
    background: var(--mvc-bar); transform: rotate(-8deg); display: block;
}}
.mvc-wordmark {{
    font-family: var(--mvc-display); font-weight: 700; font-size: 15px;
    letter-spacing: -0.01em; color: var(--mvc-text); white-space: nowrap;
}}
.mvc-pill {{
    font-family: var(--mvc-display); font-size: 11px; color: var(--mvc-text-dim);
    border: 1px solid var(--mvc-border-strong); border-radius: 5px;
    padding: 2px 7px; letter-spacing: 0.02em; white-space: nowrap;
}}
.mvc-status {{
    display: flex; align-items: center; gap: 7px;
    font-size: 13px; color: var(--mvc-text-soft); white-space: nowrap;
}}
.mvc-dot-live {{
    width: 7px; height: 7px; border-radius: 50%;
    background: var(--mvc-good); box-shadow: 0 0 8px {GOOD}88; flex-shrink: 0;
}}

/* ---------- Hero ---------- */
.mvc-hero {{ padding: 40px 0 26px 0; }}
.mvc-eyebrow {{
    font-family: var(--mvc-display); font-size: 11px; font-weight: 600;
    letter-spacing: 0.22em; color: var(--mvc-accent); margin-bottom: 14px;
}}
.mvc-hero h1 {{
    font-family: var(--mvc-display); font-weight: 700; font-size: 42px;
    line-height: 1.05; letter-spacing: -0.02em; margin: 0 0 14px 0;
    max-width: 720px; text-wrap: balance; color: var(--mvc-text);
}}
.mvc-hero p {{
    font-size: 15px; line-height: 1.55; color: var(--mvc-text-muted);
    max-width: 640px; margin: 0; text-wrap: pretty;
}}

/* ---------- Tabs ---------- */
[data-testid="stTabs"] [data-baseweb="tab-list"] {{
    gap: 4px; background: transparent;
    border-bottom: 1px solid var(--mvc-border);
    margin-bottom: 30px;
}}
[data-testid="stTabs"] [data-baseweb="tab"] {{
    font-family: var(--mvc-display); font-weight: 600; font-size: 14px;
    background: none; border: none; padding: 12px 16px; margin-bottom: -1px;
    border-bottom: 2px solid transparent; color: var(--mvc-text-label);
}}
[data-testid="stTabs"] [data-baseweb="tab"]:hover {{ color: var(--mvc-text); }}
[data-testid="stTabs"] [aria-selected="true"] {{
    color: var(--mvc-text); border-bottom-color: var(--mvc-accent);
}}
[data-testid="stTabs"] [data-baseweb="tab-highlight"],
[data-testid="stTabs"] [data-baseweb="tab-border"] {{ display: none; }}

/* ---------- Section headers ---------- */
.mvc-section {{
    display: flex; align-items: center; gap: 12px; margin: 0 0 16px 0;
}}
.mvc-section-badge {{
    font-family: var(--mvc-display); font-weight: 700; font-size: 13px;
    color: var(--mvc-accent); background: {ACCENT}1a; border-radius: 6px;
    width: 24px; height: 24px; flex-shrink: 0;
    display: inline-flex; align-items: center; justify-content: center;
}}
.mvc-section h2 {{
    font-family: var(--mvc-display); font-weight: 700; font-size: 20px;
    letter-spacing: -0.01em; margin: 0; padding: 0; color: var(--mvc-text);
}}

/* ---------- Step flow ---------- */
.mvc-steps {{
    display: flex; align-items: stretch; margin-bottom: 34px;
    border: 1px solid var(--mvc-border); border-radius: 14px;
    overflow: hidden; background: var(--mvc-surface);
}}
.mvc-step {{
    flex: 1; display: flex; gap: 14px; align-items: center; padding: 18px 22px;
    min-width: 0;
}}
.mvc-step + .mvc-step {{ border-left: 1px solid var(--mvc-border); }}
.mvc-step-num {{
    flex-shrink: 0; width: 32px; height: 32px; border-radius: 9px;
    display: flex; align-items: center; justify-content: center;
    font-family: var(--mvc-display); font-weight: 700; font-size: 14px;
    background: {ACCENT}1a; color: var(--mvc-accent);
    border: 1px solid {ACCENT}40;
}}
.mvc-step-title {{
    font-family: var(--mvc-display); font-weight: 600; font-size: 14px;
    color: var(--mvc-text); margin-bottom: 2px;
}}
.mvc-step-sub {{ font-size: 12px; color: var(--mvc-text-dim); line-height: 1.35; }}

/* ---------- Panels ---------- */
.mvc-panel {{
    background: var(--mvc-surface); border: 1px solid var(--mvc-border);
    border-radius: 14px; padding: 20px 22px;
}}
.mvc-panel-title {{
    font-family: var(--mvc-display); font-weight: 600; font-size: 14px;
    color: var(--mvc-text); margin-bottom: 4px;
}}
.mvc-panel-sub {{ font-size: 11.5px; color: var(--mvc-text-dim); margin-bottom: 18px; }}
.mvc-label {{
    font-size: 11px; font-weight: 600; letter-spacing: 0.08em;
    color: var(--mvc-text-dim); margin-bottom: 10px; text-transform: uppercase;
}}

/* ---------- Set preview ---------- */
.mvc-setcard {{
    display: grid; grid-template-columns: auto 1fr 260px; gap: 24px;
    align-items: center; background: var(--mvc-surface);
    border: 1px solid var(--mvc-border); border-radius: 14px;
    padding: 20px 22px; margin-bottom: 22px;
}}
.mvc-symbol {{
    width: 74px; height: 74px; border-radius: 12px; background: var(--mvc-well);
    border: 1px solid var(--mvc-border-strong);
    display: flex; align-items: center; justify-content: center;
}}
.mvc-symbol i {{
    width: 34px; height: 34px; display: block; background: var(--mvc-text);
    -webkit-mask-position: center; mask-position: center;
    -webkit-mask-repeat: no-repeat; mask-repeat: no-repeat;
    -webkit-mask-size: contain; mask-size: contain;
}}
.mvc-setname {{
    font-family: var(--mvc-display); font-weight: 700; font-size: 22px;
    letter-spacing: -0.01em; margin-bottom: 6px; color: var(--mvc-text);
}}
.mvc-tags {{ display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 10px; }}
.mvc-tag {{
    font-size: 12px; color: var(--mvc-text-soft); background: var(--mvc-inset);
    border: 1px solid var(--mvc-border-strong); border-radius: 6px; padding: 3px 9px;
}}
.mvc-tag-code {{
    font-family: var(--mvc-display); font-size: 11px; font-weight: 600;
    letter-spacing: 0.04em; color: var(--mvc-text-secondary);
}}
.mvc-caveat {{
    font-size: 11.5px; color: var(--mvc-text-dimmer); margin: 12px 0 0 0;
    line-height: 1.5; max-width: 480px;
}}
.mvc-artcrop {{
    height: 118px; width: 100%; object-fit: cover; border-radius: 10px;
    border: 1px solid var(--mvc-border-strong); display: block;
}}
.mvc-artcrop-empty {{
    height: 118px; border-radius: 10px; border: 1px solid var(--mvc-border-strong);
    background: var(--mvc-well); display: flex; align-items: center;
    justify-content: center; font-size: 11.5px; color: var(--mvc-text-dim);
}}

/* ---------- Verdict banner ---------- */
.mvc-verdict {{
    display: flex; background: var(--mvc-surface); border-radius: 14px;
    overflow: hidden; margin-bottom: 18px; border: 1px solid var(--mvc-border);
}}
.mvc-verdict-bar {{ width: 6px; flex-shrink: 0; }}
.mvc-verdict-body {{ padding: 22px 24px; flex: 1; min-width: 0; }}
.mvc-verdict-head {{
    display: flex; align-items: center; gap: 12px; margin-bottom: 10px;
    flex-wrap: wrap;
}}
.mvc-verdict-icon {{
    width: 30px; height: 30px; border-radius: 8px; flex-shrink: 0;
    display: inline-flex; align-items: center; justify-content: center;
    font-family: var(--mvc-display); font-weight: 700; font-size: 14px;
}}
.mvc-verdict h3 {{
    font-family: var(--mvc-display); font-weight: 700; font-size: 26px;
    letter-spacing: -0.01em; margin: 0; padding: 0;
}}
.mvc-verdict p {{
    font-size: 15px; line-height: 1.55; color: var(--mvc-text-body);
    margin: 0; max-width: 720px;
}}
.mvc-chip {{
    margin-left: auto; display: inline-flex; align-items: center; gap: 7px;
    font-family: var(--mvc-display); font-size: 12px; font-weight: 600;
    border-radius: 999px; padding: 5px 12px; white-space: nowrap;
}}
.mvc-chip i {{ width: 7px; height: 7px; border-radius: 50%; display: block; }}

/* ---------- Metric row ---------- */
.mvc-metrics {{
    display: grid; grid-template-columns: 1fr 1fr 1.25fr 1.25fr; gap: 14px;
    margin-bottom: 14px;
}}
.mvc-metric {{
    background: var(--mvc-surface); border: 1px solid var(--mvc-border);
    border-radius: 12px; padding: 16px 18px; position: relative; min-width: 0;
}}
.mvc-metric-label {{
    font-size: 11.5px; font-weight: 600; letter-spacing: 0.03em;
    color: var(--mvc-text-label); margin-bottom: 10px;
}}
.mvc-metric-value {{
    font-family: var(--mvc-display); font-weight: 600; font-size: 26px;
    color: var(--mvc-text-secondary); font-feature-settings: 'tnum';
    letter-spacing: -0.01em;
}}
.mvc-metric-primary {{
    background: linear-gradient(180deg, var(--mvc-surface-raised), var(--mvc-surface));
}}
.mvc-metric-primary .mvc-metric-label {{ font-weight: 700; color: var(--mvc-text-secondary); }}
.mvc-metric-primary .mvc-metric-value {{
    font-weight: 700; font-size: 32px; color: var(--mvc-text-bright);
    letter-spacing: -0.02em;
}}
.mvc-metric-topbar {{
    position: absolute; top: 0; left: 18px; right: 18px; height: 2px;
    border-radius: 2px;
}}
.mvc-metric-row {{ display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; }}
.mvc-metric-delta {{
    font-family: var(--mvc-display); font-weight: 600; font-size: 14px;
    display: flex; align-items: center; gap: 3px;
}}
.mvc-metric-delta span {{ font-size: 11px; }}
.mvc-progress {{
    margin-top: 12px; height: 5px; border-radius: 3px;
    background: var(--mvc-inset); overflow: hidden;
}}
.mvc-progress i {{
    display: block; height: 100%; background: var(--mvc-accent); border-radius: 3px;
}}

/* ---------- Caption strip ---------- */
.mvc-strip {{
    font-size: 12.5px; color: var(--mvc-text-soft); line-height: 1.6;
    background: var(--mvc-strip); border: 1px solid var(--mvc-border);
    border-radius: 10px; padding: 12px 16px; margin-bottom: 30px;
}}
.mvc-strip strong {{ color: var(--mvc-text-secondary); font-weight: 600; }}

/* ---------- Histogram + reading panel ---------- */
.mvc-grid-3-2 {{
    display: grid; grid-template-columns: 3fr 2fr; gap: 20px; margin-bottom: 30px;
    align-items: start;
}}
.mvc-legend {{
    display: flex; gap: 20px; margin-top: 4px; font-size: 12px;
    color: var(--mvc-text-muted); flex-wrap: wrap;
}}
.mvc-legend span {{ display: flex; align-items: center; gap: 7px; }}
.mvc-legend .k-line {{ width: 14px; height: 3px; background: {BAD}; border-radius: 2px; }}
.mvc-legend .k-dash {{ width: 14px; height: 0; border-top: 2px dashed {TEXT_SECONDARY}; }}
.mvc-legend .k-box {{ width: 12px; height: 12px; background: {ACCENT}; border-radius: 2px; }}
.mvc-reading p {{
    font-size: 13.5px; line-height: 1.6; color: var(--mvc-text-muted);
    margin: 0 0 16px 0;
}}
.mvc-ratio {{
    border-top: 1px solid var(--mvc-border); padding-top: 14px;
    display: flex; align-items: center; justify-content: space-between; gap: 12px;
}}
.mvc-ratio span {{ font-size: 12.5px; color: var(--mvc-text-soft); }}
.mvc-ratio strong {{
    font-family: var(--mvc-display); font-weight: 700; font-size: 20px;
    font-feature-settings: 'tnum';
}}

/* ---------- Card grid ---------- */
.mvc-cards {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 14px; }}
.mvc-card {{ display: block; min-width: 0; }}
.mvc-card img, .mvc-card .mvc-card-blank {{
    aspect-ratio: 63/88; width: 100%; border-radius: 9px; object-fit: cover;
    border: 1px solid var(--mvc-border-strong); box-shadow: 0 4px 14px -6px #000;
    transition: transform .15s ease, box-shadow .15s ease; display: block;
}}
.mvc-card:hover img {{
    transform: translateY(-4px); box-shadow: 0 12px 24px -8px #000;
}}
.mvc-card-blank {{ background: var(--mvc-well); }}
.mvc-card-name {{
    margin-top: 9px; font-size: 12px; font-weight: 500;
    color: var(--mvc-text-secondary); line-height: 1.3;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
}}
.mvc-card-price {{
    font-family: var(--mvc-display); font-size: 12px; color: var(--mvc-accent);
    font-weight: 600; font-feature-settings: 'tnum';
}}
a.mvc-card:hover {{ text-decoration: none; }}
a.mvc-card:hover .mvc-card-name {{ color: var(--mvc-text); }}

/* ---------- Rarity table ---------- */
.mvc-rarity {{
    border: 1px solid var(--mvc-border); border-radius: 10px; overflow: hidden;
}}
.mvc-rarity-head, .mvc-rarity-row {{
    display: grid; grid-template-columns: 1.4fr 0.7fr 1fr 1fr 1fr;
    padding: 10px 14px; align-items: center;
}}
.mvc-rarity-head {{
    background: {TABLE_HEAD}; font-size: 11px; font-weight: 700;
    letter-spacing: 0.04em; color: var(--mvc-text-soft);
}}
.mvc-rarity-row {{ font-size: 13px; padding: 11px 14px; }}
.mvc-rarity-row + .mvc-rarity-row {{ border-top: 1px solid var(--mvc-border); }}
.mvc-rarity-name {{ display: flex; align-items: center; gap: 8px; color: var(--mvc-text); }}
.mvc-rarity-name i {{ width: 8px; height: 8px; border-radius: 50%; flex-shrink: 0; }}
.mvc-num {{ text-align: right; font-feature-settings: 'tnum'; color: var(--mvc-text-secondary); }}
.mvc-num-soft {{ text-align: right; font-feature-settings: 'tnum'; color: var(--mvc-text-muted); }}

/* ---------- Native widgets ---------- */
[data-testid="stForm"] {{
    background: var(--mvc-surface); border: 1px solid var(--mvc-border);
    border-radius: 14px; padding: 18px 20px;
}}
[data-testid="stWidgetLabel"] label p {{
    font-size: 12.5px; font-weight: 500; color: var(--mvc-text-muted);
}}
[data-testid="stNumberInput"] input,
[data-testid="stTextInput"] input {{
    font-family: var(--mvc-display); font-weight: 600; font-size: 16px;
    font-feature-settings: 'tnum'; color: var(--mvc-text-bright);
    background: var(--mvc-well); border-radius: 8px;
}}
[data-baseweb="input"], [data-baseweb="select"] > div, [data-baseweb="base-input"] {{
    background: var(--mvc-well) !important;
    border-color: var(--mvc-border-strong) !important;
    border-radius: 9px;
}}
[data-baseweb="input"]:focus-within, [data-baseweb="select"] > div:focus-within {{
    border-color: var(--mvc-accent) !important;
    box-shadow: 0 0 0 2px {ACCENT}33;
}}
[data-testid="stFormSubmitButton"] button {{
    background: var(--mvc-accent); color: #06121b; border: none;
    border-radius: 9px; padding: 11px;
    font-family: var(--mvc-display); font-weight: 700; font-size: 14px;
    letter-spacing: -0.01em;
}}
[data-testid="stFormSubmitButton"] button:hover {{
    background: var(--mvc-accent-hover); color: #06121b;
}}
[data-testid="stFormSubmitButton"] button:focus {{
    box-shadow: 0 0 0 2px {ACCENT}55;
}}

/* Expanders — the disclosures live in these, so keep them legible. */
[data-testid="stExpander"] details {{
    background: var(--mvc-surface); border: 1px solid var(--mvc-border);
    border-radius: 14px;
}}
[data-testid="stExpander"] summary {{
    font-family: var(--mvc-display); font-weight: 600; font-size: 14px;
    color: var(--mvc-text); padding: 16px 22px;
}}
[data-testid="stExpander"] summary:hover {{ color: var(--mvc-accent); }}

[data-testid="stDataFrame"] {{
    border: 1px solid var(--mvc-border); border-radius: 10px; overflow: hidden;
}}

[data-testid="stAlert"] {{ border-radius: 10px; font-size: 13.5px; }}
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] p {{
    color: var(--mvc-text-dim); font-size: 12.5px; line-height: 1.55;
}}
hr {{ border-color: var(--mvc-border); }}

/* ---------- Responsive ---------- */
@media (max-width: 900px) {{
    [data-testid="stMain"] .block-container {{ padding-left: 16px; padding-right: 16px; }}
    .mvc-topbar {{ padding: 0 16px; }}
    .mvc-hero h1 {{ font-size: 32px; }}
    /* The two primary cards keep their accent top-bar, so hierarchy survives. */
    .mvc-metrics {{ grid-template-columns: 1fr 1fr; }}
    .mvc-setcard {{ grid-template-columns: auto 1fr; }}
    .mvc-setcard .mvc-artcrop, .mvc-setcard .mvc-artcrop-empty {{ grid-column: 1 / -1; }}
    .mvc-steps {{ flex-direction: column; }}
    .mvc-step + .mvc-step {{ border-left: none; border-top: 1px solid var(--mvc-border); }}
    .mvc-cards {{ grid-template-columns: repeat(3, 1fr); }}
    .mvc-grid-3-2 {{ grid-template-columns: 1fr; }}
    .mvc-rarity-head, .mvc-rarity-row {{ grid-template-columns: 1.4fr 0.6fr 1fr 1fr; }}
    .mvc-rarity-head span:nth-child(4), .mvc-rarity-row span:nth-child(4) {{ display: none; }}
}}
@media (max-width: 640px) {{
    .mvc-cards {{ grid-template-columns: repeat(2, 1fr); }}
}}
</style>
"""
