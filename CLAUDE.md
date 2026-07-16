# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A Streamlit web app that estimates the monetary value of a Magic: The Gathering booster pack (and box) for a given set, by averaging Scryfall's EUR card prices per rarity and weighting them by the average rarity composition of a booster. UI text is in Italian; code and comments are in English.

## Commands

```bash
pip install -r requirements.txt
python -m streamlit run app.py     # serves on http://localhost:8501
```

`python app.py` does **not** work — Streamlit's runtime must own the process, otherwise every `st.*` call is a no-op with a bare-mode warning.

There is no test suite, linter, or CI. There is no git repository.

## The two files are different generations, not modules

- **`app.py`** — the live app, and the only file that should be modified. Pulls data from the Scryfall **JSON API** (`api.scryfall.com`).
- **`magic_value_calculator.py`** — a dead export of the original Google Colab notebook. It **scrapes Scryfall's HTML** with `cloudscraper` + BeautifulSoup, parsing rows via positional string-splitting lambdas (`lname`, `lcost`, `lrarity`, …) that break whenever Scryfall changes markup. It is not importable or runnable: it contains a `!pip install` notebook magic, and calls `mean_value_exp()` plus a blocking `input()` at module top level. Its dependencies are deliberately absent from `requirements.txt`.

Keep it as reference only. Never import from it, revive its scraping approach, or "fix" it — the API rewrite in `app.py` exists precisely to replace it. If a feature exists in both, `app.py` is authoritative.

## Valuation model

Both the per-set and Modern-wide flows funnel through the same two functions:

`magic_cost_scraper(expansion, verbose)` accumulates per-rarity price sums and counts, then delegates to `mean_cost_for_pack(cost_dict, count_dict, verbose)`, which multiplies each rarity's mean price by that rarity's expected count in a pack. Two hardcoded booster profiles exist — draft (36 packs/box) and set (30 packs/box). Both functions return only the **draft** pack value; the set value is printed but never returned.

The `verbose` flag is the reuse mechanism: `verbose=True` renders results into the Streamlit page, `verbose=False` makes the function a pure calculator so `mean_value_exp()` can call it in a loop across every set. Any new output must stay behind this flag, or the Modern analysis tab will spray stray widgets into the page.

Rarity dicts are keyed `"Common" / "Uncommon" / "Rare" / "Mythic"` — matching Scryfall's lowercase `rarity` after `.capitalize()`. Insertion order matters: `mean_cost_for_pack` contains a special case where a set with **no mythics** folds the mythic slot into the rare price and then `break`s out of the loop, which is only correct because `Mythic` is the last key.

## Scryfall integration constraints

All requests go through `scryfall_get()`, which sleeps 100 ms per call to respect Scryfall's rate limit. Route new requests through it rather than calling `requests` directly.

- Prices come from `prices.eur` and are frequently `null` — those cards land in `unfound_card` and are reported, not silently dropped.
- Card search is **paginated**; follow `next_page` while `has_more` is true.
- The `is:booster` filter is applied only when the set's `booster` field is true, since non-booster sets would otherwise return zero cards.
- Basic lands are excluded from all averages (detected via `"Basic"` and `"Land"` in `type_line`).
- Set lists are cached with `@st.cache_data(ttl=3600)`.

`mean_value_exp()` defines "Modern legal" by slicing the newest-first expansion list at the code `mrd` (Mirrodin, the Modern cutoff) — a positional convention that depends on Scryfall returning sets newest-first.
