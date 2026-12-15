# Testing

How the test suite is structured and the rules for adding to it. Referenced from `CLAUDE.md` and `AGENTS.md`; both point here rather than restating it.

## Commands

```bash
python -m unittest discover -s tests -t .     # ~70 tests, ~5s, no network
python -m unittest tests.test_valuation       # one module
```

Stdlib `unittest`, so there is **nothing to install** — that keeps `requirements.txt` honest. `pytest tests/` also works if you prefer it. There is no linter or CI, so this suite is the whole safety net.

## The bar

**Writing tests is encouraged — please add to them.** The bar is low: if you fix a bug, leave behind the test that would have caught it. Tests here are cheap (the suite is hermetic and runs in seconds) and the app makes claims about people's money, so a regression is not a cosmetic problem. Prefer asserting on *behaviour a user would notice* — a verdict, a disclosure, a rendered figure — over internal shape.

The static version in `web/` has its own suite, run with Node (no install either):

```bash
node --test web/tests/*.test.mjs    # the JS model against the Python golden snapshot
```

It rebuilds `build_snapshot()` in JavaScript and must match `valuation_golden.json` exactly, so the golden now guards both implementations. If you change the model on purpose, change `mvc/` and `web/js/model.js` together, refresh the golden from Python, and both suites must go green on the same file.

## The suite

- **`tests/test_valuation.py`** — the golden snapshot plus the model's rules. `_stable_seed()` makes results deterministic, so every evaluation path over a frozen fixture must reproduce **byte for byte**. This is the strongest guard in the repo: it makes an accidental change to the maths impossible to merge quietly.
- **`tests/test_rendering.py`** — the two load-bearing safety rules: low confidence never renders as a buy signal, and everything from Scryfall is escaped or refused. Plus the CommonMark hazard (see UI conventions in `ARCHITECTURE.md`).
- **`tests/test_app_smoke.py`** — drives the real app end-to-end via `streamlit.testing.v1.AppTest` (ships with Streamlit): the booster flow, the inferred-booster flow, the refusal when a set has no usable cards, and the Secret Lair tab. Hermetic: both Scryfall fetches are patched to serve fixtures, so it never hits the network or a rate limit.
- **`tests/fixtures/`** — a frozen Bloomburrow set + the full set list, slimmed to the fields `normalize_card()` reads. Frozen deliberately: it makes the newest set stable and the tests deterministic.

## Fixtures and the golden

Regenerate with `tests/tools/refresh_fixtures.py` (schema changes, **not** price drift) and `tests/tools/refresh_golden.py`. **Never refresh the golden just to turn a red test green** — read the diff first. Every changed number there is a change in what the app tells a user to do with their money; that test failing is the feature.

## Three traps worth knowing before you add tests

- **Assert on `at.markdown`, not `at.metric`.** The result surfaces are hand-written HTML (see UI conventions in `ARCHITECTURE.md`), so `at.metric`, `at.title` and the result `at.dataframe` are all empty by design. Only the catalog tab renders a real `st.dataframe`.
- **Patch fetches where they are *used*.** `app.py` re-executes on each `AppTest` run so it picks up `mvc.scryfall.fetch_all_sets`, but `mvc.ui.pages` is imported once and binds `fetch_set_cards` into its own namespace — patch `mvc.ui.pages.fetch_set_cards`.
- **Find widgets by `key`, not by position.** Both tabs render on every run, so `at.selectbox[1]` shifts whenever a tab changes. Use `at.selectbox(key="b_product")`, `at.button(key="sl_submit")`, and so on.
- **The newest fixture set is the inference case.** The fake fetch in `test_app_smoke.py` serves the BLB cards with every `booster` flag stripped for `trk`, the newest standalone set and so the default selection. That is deliberate: it exercises `infer_booster_prints()` end to end. Use `blb` when you need Scryfall's own flags.

## What the suite does not cover

Beyond the suite, verification still means running the app and evaluating a real set end-to-end; the tests do not check that anything *looks* right.
