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

## Tests

```bash
python -m unittest discover -s tests -t .     # ~70 tests, ~5s, no network
python -m unittest tests.test_valuation       # one module
```

Stdlib `unittest`, so there is **nothing to install** — that keeps `requirements.txt` honest. `pytest tests/` also works if you prefer it. There is no linter or CI, so this suite is the whole safety net.

**Writing tests is encouraged — please add to them.** The bar is low: if you fix a bug, leave behind the test that would have caught it. Tests here are cheap (the suite is hermetic and runs in seconds) and the app makes claims about people's money, so a regression is not a cosmetic problem. Prefer asserting on *behaviour a user would notice* — a verdict, a disclosure, a rendered figure — over internal shape.

- **`tests/test_valuation.py`** — the golden snapshot plus the model's rules. `_stable_seed()` makes results deterministic, so every evaluation path over a frozen fixture must reproduce **byte for byte**. This is the strongest guard in the repo: it makes an accidental change to the maths impossible to merge quietly.
- **`tests/test_rendering.py`** — the two load-bearing safety rules: low confidence never renders as a buy signal, and everything from Scryfall is escaped or refused. Plus the CommonMark hazard (see UI conventions).
- **`tests/test_app_smoke.py`** — drives the real app end-to-end via `streamlit.testing.v1.AppTest` (ships with Streamlit). Hermetic: both Scryfall fetches are patched to serve fixtures, so it never hits the network or a rate limit.
- **`tests/fixtures/`** — a frozen Bloomburrow set + the full set list, slimmed to the fields `normalize_card()` reads. Frozen deliberately: it makes the newest set stable and the tests deterministic.

Regenerate with `tests/tools/refresh_fixtures.py` (schema changes, **not** price drift) and `tests/tools/refresh_golden.py`. **Never refresh the golden just to turn a red test green** — read the diff first. Every changed number there is a change in what the app tells a user to do with their money; that test failing is the feature.

Three traps worth knowing before you add tests:

- **Assert on `at.markdown`, not `at.metric`.** The result surfaces are hand-written HTML (see UI conventions), so `at.metric`, `at.title` and the result `at.dataframe` are all empty by design. Only the catalog tab renders a real `st.dataframe`.
- **Patch fetches where they are *used*.** `app.py` re-executes on each `AppTest` run so it picks up `mvc.scryfall.fetch_all_sets`, but `mvc.ui.pages` is imported once and binds `fetch_set_cards` into its own namespace — patch `mvc.ui.pages.fetch_set_cards`.
- **Don't test the newest expansion.** Scryfall has not yet marked its cards `booster`, so `product_options()` correctly collapses to `["fixed"]`, and a `fixed` product with more than 20 prints defaults to an empty selection and refuses to produce a verdict. That is the app working, not a bug — there is a test asserting exactly that. Use the fixture set instead.

Beyond the suite, verification still means running the app and evaluating a real set end-to-end; the tests do not check that anything *looks* right.

## Layout

- **`app.py`** — the Streamlit entrypoint, and nothing more: page config, CSS injection, top bar and hero, set loading and ordering, the three tabs. It wires; it does not compute. Keep it thin.
- **`mvc/`** — the application package, layered so that each module imports only from the ones above it. Respect the direction; a back-edge is how this becomes a monolith again.
  - **`models.py`** — `SetInfo`, `CardRecord`, `EvaluationResult`, constants, Italian labels. Depends on nothing.
  - **`scryfall.py`** — API client, rate limiting, fetching, caching, parsing. `ScryfallError` lives here.
  - **`pools.py`** — price pools per rarity and finish, imputation, `price_coverage()`.
  - **`simulation.py`** — the slot profiles and the Monte Carlo runs.
  - **`evaluation.py`** — confidence, verdicts, the two evaluation paths, product gating.
  - **`ui/theme.py`** (design tokens + `STATIC_CSS`) · **`ui/markup.py`** (the escaping boundary) · **`ui/formatting.py`** (Italian formatting, option labels) · **`ui/components.py`** (chrome, set preview, verdict block) · **`ui/pages.py`** (the three tabs).
- **`tests/`** — the test suite, its frozen fixtures, and the tools that regenerate them. See Tests above.
- **`.streamlit/config.toml`** — the dark Streamlit theme. Committed on purpose; only `secrets.toml` is git-ignored.
- **`requirements.txt`** — `streamlit`, `requests`, `matplotlib`. That's the whole dependency set; keep it that way unless there's a real need. The redesign added no dependencies: the histogram is embedded as a base64 PNG with stdlib `io`/`base64`.
- **`AGENTS.md`** — a byte-identical twin of this file addressed to Codex, differing only in the first three lines. **Any edit here must be mirrored there.**
- **`docs/`** — reference material, none of it wired into the app. `edhrec-api.md` is research that was evaluated and **not** adopted (see below). `design_handoff_mvc_redesign/` is the spec the current dark UI was built from; its `.dc.html` is a design reference, not code to ship, and its verdict-state gallery is documentation of the four states rather than a screen.

Data comes exclusively from the Scryfall **JSON API** (`api.scryfall.com`). Never scrape Scryfall's HTML — the API is the supported interface and markup-parsing breaks silently whenever the site changes.

## docs/edhrec-api.md — research, not adopted

`docs/edhrec-api.md` documents EDHREC's undocumented JSON endpoints, evaluated as a source for "how often is this card played in Commander?". **Nothing in the app calls EDHREC, and the exclusive-Scryfall rule above still stands.** Adopting it means amending that rule deliberately — EDHREC publishes no API terms, and `json.edhrec.com` is the private backend its own site consumes.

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
- **Read-only surfaces are hand-written HTML on purpose.** The verdict banner, metric row, card grid and rarity table are built as HTML strings rather than `st.metric` / `st.dataframe` / `st.image`, because the design needs accent top-bars, signed deltas, an inline progress bar, per-row rarity dots and hover-lift, and those widgets expose none of it. `st.metric` and `st.image` are now unused entirely; the only surviving `st.dataframe` is the catalog tab's table. Everything interactive stays native and is themed via stable `[data-testid="..."]` selectors — never generated class names.
- **The histogram is a base64 PNG, not `st.pyplot()`.** That is what lets it sit inside a custom panel with the title, subtitle and legend, on a transparent background. Apparent text size in it is `fontsize * panel_px / (figwidth_in * 72)` and is **independent of dpi** — dpi only buys crispness. If the labels look wrong, change `fontsize`, not `dpi`.
- **The top bar full-bleeds out of the centred block container** via `margin: 0 calc(50% - 50vw)`. Because `100vw` includes the vertical scrollbar, that overflows by the scrollbar's width; `overflow-x: clip` on the app container absorbs it. It must stay `clip` and not `hidden` — `hidden` creates a scroll container and would break the bar's `position: sticky`.
- **Escaping is not optional.** Everything rendered as raw HTML comes from Scryfall. Text goes through `markup.esc()`; image and link URLs go through `markup.safe_url()`, which pins scheme to https and host to Scryfall and returns `None` for anything else — a URL is interpolated into `href` and into `url()` inside a `style` attribute, so an off-host value is refused rather than escaped and trusted. Don't reach for `html.escape()` directly.
- **Render HTML through `components._html()`, never `st.markdown(..., unsafe_allow_html=True)` directly.** Streamlit renders through CommonMark, where a `<div>` is a *type 6* HTML block: it **ends at the first blank line**, and any following 4-space-indented line becomes a **code block** — your markup renders as visible source. Streamlit's own dedent hides this only while a template is uniformly indented; concatenate two builders and the common indent becomes empty, the dedent no-ops, and the second one renders as code. `_html()` applies `markup.compact()`, which flattens the block to a single line and removes both hazards. The one exception is `STATIC_CSS`, injected directly from `app.py`: `<style>` is a *type 1* block that ends only at `</style>`, so blank lines and indentation are safe there — which is exactly why the stylesheet kept working when the markup didn't.
- The app's stated purpose is separating sourced data from model assumptions. Profile notes, coverage percentages, the confidence chip, and the "Scryfall publishes no sealed SKUs or collation odds" caveats are load-bearing. Make them more readable if you like; never make them quieter.
- **A low-confidence estimate must never look like a confident buy signal.** `make_verdict()` already returns the `info` style for `Bassa`/`Insufficiente`, and the metric row drops its green/red signalling to neutral for those, so a large positive edge cannot render green under a sober banner. If you touch the verdict or metric rendering, keep that true.
