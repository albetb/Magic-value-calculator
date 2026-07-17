# Architecture

Module layout, the valuation model, the Scryfall integration constraints, and the UI conventions. Referenced from `CLAUDE.md` and `AGENTS.md`; both point here rather than restating it.

## Layout

- **`app.py`** — the Streamlit entrypoint, and nothing more: page config, CSS injection, top bar and hero, set loading and ordering, the three tabs. It wires; it does not compute. Keep it thin.
- **`mvc/`** — the application package, layered so that each module imports only from the ones above it. Respect the direction; a back-edge is how this becomes a monolith again.
  - **`models.py`** — `SetInfo`, `CardRecord`, `EvaluationResult`, constants, Italian labels. Depends on nothing.
  - **`scryfall.py`** — API client, rate limiting, fetching, caching, parsing. `ScryfallError` lives here.
  - **`pools.py`** — price pools per rarity and finish, imputation, `price_coverage()`.
  - **`simulation.py`** — the slot profiles and the Monte Carlo runs.
  - **`evaluation.py`** — confidence, verdicts, the two evaluation paths, product gating.
  - **`ui/theme.py`** (design tokens + `STATIC_CSS`) · **`ui/markup.py`** (the escaping boundary) · **`ui/formatting.py`** (Italian formatting, option labels) · **`ui/components.py`** (chrome, set preview, verdict block) · **`ui/pages.py`** (the three tabs).
- **`tests/`** — the test suite, its frozen fixtures, and the tools that regenerate them. See `TESTING.md`.
- **`.streamlit/config.toml`** — the dark Streamlit theme. Committed on purpose; only `secrets.toml` is git-ignored.
- **`requirements.txt`** — `streamlit`, `requests`, `matplotlib`. That's the whole dependency set; keep it that way unless there's a real need. The histogram is embedded as a base64 PNG using stdlib `io`/`base64`, so it costs no dependency of its own.
- **`docs/`** — reference material, none of it wired into the app. `edhrec-api.md` is research that was evaluated and **not** adopted (see `CLAUDE.md`). `set_extraction.json` and `test_extraction.json` are the raw EDHREC payloads that research was derived from, kept as evidence for the findings in that doc — they are captures, not fixtures, and nothing reads them at runtime. Note that `set_extraction.json` is a capture of the `_next/data` form the doc tells you never to use.
- **`CLAUDE.md` / `AGENTS.md` / `TESTING.md` / `ARCHITECTURE.md`** — the agent-facing docs at the root. See `CLAUDE.md` for the mirroring rule that binds the first two.

## Valuation model

Two evaluation paths produce the same `EvaluationResult` dataclass, which is the sole contract the rendering layer reads:

- **`evaluate_simulation()`** — random products. Delegates to `simulate_product()` → `simulate_booster_once()`, which hardcodes one slot-by-slot profile per booster type (`play`, `draft`, `set`, `collector`) in a single if/elif chain. `SIMULATION_RUNS = 15_000`.
- **`evaluate_fixed_product()`** — deterministic products (`fixed`, i.e. Secret Lair and anything with a known card list). No simulation; just sums the selected printings. Its "distribution" is a single sample, which is why `render_result()` guards the histogram behind `len(practical_samples) > 1`.

**Gross vs practical value is the core distinction.** Gross is the raw sum of Scryfall prices. Practical applies `realization_rate` (a user slider: spread, fees, shipping) and zeroes out any card below `sale_floor` (bulk that is technically priced but not economically sellable) — see `practical_card_value()` in `mvc/simulation.py`. **Every verdict is computed from the practical value, never the gross.**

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

- `main()` (in `app.py`) renders three tabs (Valuta un acquisto / Catalogo set / Metodo e limiti); `render_evaluate_tab()` in `ui/pages.py` drives the numbered three-step flow inside the first.
- Results are stashed in `st.session_state["last_evaluation"]` alongside an `input_signature` tuple of every input. The result only renders when the signature still matches — this is what prevents a stale verdict from being shown against edited inputs. **If you add an input that affects the math, add it to that tuple.**
- Total simulated boosters are capped at 200 per run for responsiveness (`MAX_SIMULATED_BOOSTERS`).
- **The theme is dark, and the palette lives in Python** (`ui/theme.py`), not only in CSS — three consumers need the same hex values: `STATIC_CSS`, the HTML builders in `ui/components.py`, and the matplotlib histogram, which cannot read CSS. Change a colour there, not inline. `.streamlit/config.toml` carries the matching Streamlit theme; it cannot load web fonts, so Space Grotesk and Inter come from the Google Fonts `@import` at the top of `STATIC_CSS`.
- **Read-only surfaces are hand-written HTML on purpose.** The verdict banner, metric row, card grid and rarity table are built as HTML strings rather than `st.metric` / `st.dataframe` / `st.image`, because the design needs accent top-bars, signed deltas, an inline progress bar, per-row rarity dots and hover-lift, and those widgets expose none of it. `st.metric` and `st.image` are unused; the only `st.dataframe` is the catalog tab's table. Everything interactive stays native and is themed via stable `[data-testid="..."]` selectors — never generated class names.
- **The histogram is a base64 PNG, not `st.pyplot()`.** That is what lets it sit inside a custom panel with the title, subtitle and legend, on a transparent background. Apparent text size in it is `fontsize * panel_px / (figwidth_in * 72)` and is **independent of dpi** — dpi only buys crispness. If the labels look wrong, change `fontsize`, not `dpi`.
- **The top bar full-bleeds out of the centred block container** via `margin: 0 calc(50% - 50vw)`. Because `100vw` includes the vertical scrollbar, that overflows by the scrollbar's width; `overflow-x: clip` on the app container absorbs it. It must stay `clip` and not `hidden` — `hidden` creates a scroll container and would break the bar's `position: sticky`.
- **Escaping is not optional.** Everything rendered as raw HTML comes from Scryfall. Text goes through `markup.esc()`; image and link URLs go through `markup.safe_url()`, which pins scheme to https and host to Scryfall and returns `None` for anything else — a URL is interpolated into `href` and into `url()` inside a `style` attribute, so an off-host value is refused rather than escaped and trusted. Don't reach for `html.escape()` directly.
- **Render HTML through `components._html()`, never `st.markdown(..., unsafe_allow_html=True)` directly.** Streamlit renders through CommonMark, where a `<div>` is a *type 6* HTML block: it **ends at the first blank line**, and any following 4-space-indented line becomes a **code block** — your markup renders as visible source. Streamlit's own dedent hides this only while a template is uniformly indented; concatenate two builders and the common indent becomes empty, the dedent no-ops, and the second one renders as code. `_html()` applies `markup.compact()`, which flattens the block to a single line and removes both hazards. The one exception is `STATIC_CSS`, injected directly from `app.py`: `<style>` is a *type 1* block that ends only at `</style>`, so blank lines and indentation are safe there — which is exactly why the stylesheet kept working when the markup didn't.
- The app's stated purpose is separating sourced data from model assumptions. Profile notes, coverage percentages, the confidence chip, and the "Scryfall publishes no sealed SKUs or collation odds" caveats are load-bearing. Make them more readable if you like; never make them quieter.
- **A low-confidence estimate must never look like a confident buy signal.** `make_verdict()` already returns the `info` style for `Bassa`/`Insufficiente`, and the metric row drops its green/red signalling to neutral for those, so a large positive edge cannot render green under a sober banner. If you touch the verdict or metric rendering, keep that true.
