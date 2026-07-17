# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A Streamlit web app that estimates whether a sealed Magic: The Gathering product (Play/Draft/Set/Collector booster, bundle, prerelease kit, Secret Lair) is worth its asking price. It pulls EUR prices for every printing in a set from the Scryfall JSON API, builds price pools per rarity and finish, runs a Monte Carlo simulation of thousands of pack openings, and compares the resulting distribution against the price you type in.

UI text is in Italian; code and comments are in English. Keep it that way — don't translate the Italian copy.

## Commands

```bash
pip install -r requirements.txt
python -m streamlit run app.py     # serves on http://localhost:8501
```

`python app.py` does **not** work — Streamlit's runtime must own the process, otherwise every `st.*` call is a no-op with a bare-mode warning.

There is no test suite, linter, or CI. Verification means running the app and evaluating a real set end-to-end.

## Layout

- **`app.py`** — the entire live app (~1430 lines, single module). All application code lives here.
- **`requirements.txt`** — `streamlit`, `requests`, `matplotlib`. That's the whole dependency set; keep it that way unless there's a real need.
- **`AGENTS.md`** — a byte-identical twin of this file addressed to Codex, differing only in the first three lines. **Any edit here must be mirrored there.**
- **`docs/`** — research notes. Nothing here is wired into the app; see below.

Data comes exclusively from the Scryfall **JSON API** (`api.scryfall.com`). Never scrape Scryfall's HTML — the API is the supported interface and markup-parsing breaks silently whenever the site changes.

## docs/edhrec-api.md — research, not adopted

`docs/edhrec-api.md` documents EDHREC's undocumented JSON endpoints, evaluated as a source for "how often is this card played in Commander?". **`app.py` does not call EDHREC, and the exclusive-Scryfall rule above still stands.** Adopting it means amending that rule deliberately — EDHREC publishes no API terms, and `json.edhrec.com` is the private backend its own site consumes.

Read the doc before touching this area; it records verified findings and several dead ends worth not re-deriving:

- Use `json.edhrec.com/pages/sets/<slug>.json` — one request per set, joins to the booster list at 100%. **Never** the `edhrec.com/_next/data/<buildId>/…` form: the build ID dies on every EDHREC deploy.
- Resolve the slug as `parent_set_code or code`. Child sets (`onc`, `big`, `ltc`) have no page of their own and return **HTTP 200 with zero cards** — a 200 is not success, so validate on non-empty data.
- The payload is a **superset** of the set you asked for. Always join *from* the Scryfall card list *into* EDHREC's data; never enumerate a set from EDHREC's lists, or you'll include precon cards that can't be opened in a booster.
- `synergy` on the commander endpoint **cannot** be inverted to recover a global rate. The arithmetic looks right and yields ~57% where the true figure is 32.9%.
- Inclusion rates are far lower than intuition (median booster card ≈0.2%; a 5% card is a genuine staple), and are **near-independent of price** — two of ONE's top three EDH cards are €0.15 commons. It is a separate axis from the EV model, not a proxy for it, and must not feed the simulation maths.

## Valuation model

Two evaluation paths produce the same `EvaluationResult` dataclass, which is the sole contract the rendering layer reads:

- **`evaluate_simulation()`** — random products. Delegates to `simulate_product()` → `simulate_booster_once()`, which hardcodes one slot-by-slot profile per booster type (`play`, `draft`, `set`, `collector`) in a single if/elif chain. `SIMULATION_RUNS = 15_000`.
- **`evaluate_fixed_product()`** — deterministic products (`fixed`, i.e. Secret Lair and anything with a known card list). No simulation; just sums the selected printings. Its "distribution" is a single sample, which is why `render_result()` guards the histogram behind `len(practical_samples) > 1`.

**Gross vs practical value is the core distinction.** Gross is the raw sum of Scryfall prices. Practical applies `realization_rate` (a user slider: spread, fees, shipping) and zeroes out any card below `sale_floor` (bulk that is technically priced but not economically sellable) — see `_practical_card_value()`. **Every verdict is computed from the practical value, never the gross.**

**Confidence is a first-class output, not decoration.** `assess_confidence()` returns Alta/Media/Bassa/Insufficiente. Coverage below 50% is always `Insufficiente`; any product containing a `collector` booster is always capped at `Bassa`, because Collector collation changes per set and is not reconstructible from Scryfall. `make_verdict()` short-circuits on `Insufficiente` and `Bassa` *before* it ever looks at the ratio — a low-confidence estimate must never render as a confident buy signal. Preserve that ordering.

**Booster era is inferred from release date**, not from set metadata: `product_era()` returns `play` for sets released on/after 2024-02-09, `set` on/after 2020-09-25, else `draft`. `product_options()` then gates what the user may select, and deliberately collapses to `["fixed"]` for anything with a `parent_set_code`, a non-standalone `set_type`, or no booster-marked cards — the fallback exists to refuse inventing a profile rather than to guess one.

**Results are deterministic.** `_stable_seed()` hashes the seed parts with SHA-256, and `APP_VERSION` is one of them: bumping the version intentionally invalidates every cached result. Same inputs always produce the same number, so a changed output in a diff means the model changed.

## Scryfall integration constraints

All requests go through **`scryfall_get()`**. Route new requests through it rather than calling `requests` directly — it holds a global lock and enforces per-endpoint rate limits via `_minimum_interval()`: **520 ms** for `/cards/*` lookup endpoints, 110 ms elsewhere. It also maps status codes to Italian, user-safe `ScryfallError` messages.

- **`_validate_scryfall_url()` is a security boundary**, not a formality: it pins scheme to `https` and host to `api.scryfall.com`. It is applied to `next_page` URLs too, because those come from the response body. Don't bypass it.
- Card search is **paginated**; follow `next_page` while `has_more` is true.
- The query is `set:{code} game:paper` with `unique=prints` — there is **no `is:booster` filter**. Booster membership is filtered client-side off `card.booster`, because the pools need every printing.
- **Missing prices are imputed, never dropped.** `prices.eur` is frequently `null`; `_imputed_values()` substitutes the median of the same pool, and `price_coverage()` reports what fraction was real. Coverage feeds confidence — that's the honesty mechanism, so don't silently drop unpriced cards.
- `dedupe_regular_cards()` keeps one representative printing per `oracle_id`, preferring ordinary over special-treatment prints. The `regular` pools use the deduped list; the `collector` pools use all booster prints, since special treatments are exactly what Collector boosters contain.
- Basic lands are excluded from the rarity pools; the land-slot pool is basics plus common lands only.
- Caches are `@st.cache_data(ttl=CACHE_TTL_SECONDS)` (24h) and **return plain dicts, not dataclasses** — `fetch_all_sets()` calls `asdict()`, and `parse_set()` / `parse_cards()` rehydrate. Keep cached returns serializable.

## UI conventions

- `main()` renders three tabs (Valuta un acquisto / Catalogo set / Metodo e limiti) and a numbered three-step flow inside the first.
- Results are stashed in `st.session_state["last_evaluation"]` alongside an `input_signature` tuple of every input. The result only renders when the signature still matches — this is what prevents a stale verdict from being shown against edited inputs. **If you add an input that affects the math, add it to that tuple.**
- Total simulated boosters are capped at 200 per run for responsiveness.
- Styling is the `STATIC_CSS` constant injected via `unsafe_allow_html=True`. **Anything from Scryfall (set names, card names) interpolated into an HTML block must be escaped with `html.escape()` first** — those strings are external input.
- The app's stated purpose is separating sourced data from model assumptions. Profile notes, coverage percentages, the confidence badge, and the "Scryfall publishes no sealed SKUs or collation odds" caveats are load-bearing. Make them more readable if you like; never make them quieter.
