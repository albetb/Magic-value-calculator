# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A web app (Streamlit, plus a static GitHub Pages version in `web/`) that estimates whether a sealed Magic: The Gathering product (Play/Draft/Set/Collector booster, bundle, prerelease kit, Secret Lair) is worth its asking price. It pulls EUR prices for every printing in a set from the Scryfall JSON API, builds price pools per rarity and finish, runs a Monte Carlo simulation of thousands of pack openings, and compares the resulting distribution against the price you type in.

UI text is in Italian; code and comments are in English. Keep it that way — don't translate the Italian copy.

## Commands

```bash
pip install -r requirements.txt
python -m streamlit run app.py     # serves on http://localhost:8501
```

`python app.py` does **not** work — Streamlit's runtime must own the process, otherwise every `st.*` call is a no-op with a bare-mode warning.

```bash
python -m unittest discover -s tests -t .     # ~70 tests, ~5s, no network
```

## The GitHub Pages version (`web/`)

`web/` is the same app as a static page, published to GitHub Pages by `.github/workflows/pages.yml` on every push to `main`. It opens instantly (no server to wake) and calls the Scryfall API straight from the browser, which Scryfall allows (CORS). It is plain HTML, CSS and ES modules: no build step, no dependencies.

- **`web/js/model.js` is a port of `mvc/` and must stay numerically identical to it.** It reimplements Python's Mersenne Twister, `random.choices`, `math.fsum`, compensated `sum()` and `round(x, 4)` so that the same inputs give the same numbers byte for byte. `web/tests/model.test.mjs` checks it against `tests/fixtures/valuation_golden.json`; the workflow runs it and deploys nothing if it fails. **Any change to the model goes into both `mvc/` and `model.js`, in the same commit**, and both suites must pass.
- `web/js/scryfall.js` mirrors `mvc/scryfall.py`: one request queue, the same per-endpoint rate limits, the same host pinning, plus a 24h `localStorage` cache that is a convenience only.
- `web/js/app.js` mirrors the Streamlit UI and the same rules apply: escape everything from Scryfall (`esc()` / `safeUrl()`), keep low confidence neutral, and keep every disclosure.

```bash
node --test web/tests/*.test.mjs                 # the JS model against the golden, ~10s
python3 -m http.server 8000 --directory web      # then open http://localhost:8000
```

## Read these before you change anything

- **`ARCHITECTURE.md`** — module layout and the layering direction, the valuation model, the Scryfall integration constraints, the UI conventions. Read the section covering whatever you are about to touch; every rule in it is there because breaking it broke something.
- **`TESTING.md`** — how the suite is structured and the rules for adding to it. There is no linter and no CI, so it is the whole safety net. **Writing tests is encouraged.**

## Rules that outrank everything else

- **Data comes exclusively from the Scryfall JSON API** (`api.scryfall.com`). Never scrape Scryfall's HTML — the API is the supported interface and markup-parsing breaks silently whenever the site changes. See also the EDHREC note below.
- **Every verdict is computed from the practical value, never the gross**, and **a low-confidence estimate must never render as a confident buy signal.** Both rules are detailed in `ARCHITECTURE.md`; they are the reason this app can be trusted with someone's money.
- **Never refresh the golden snapshot just to turn a red test green.** Read the diff first — every changed number is a change in what the app tells a user to do with their money.
- **`AGENTS.md` is a byte-identical twin of this file addressed to Codex**, differing only in the first three lines. **Any edit here must be mirrored there.** `ARCHITECTURE.md` and `TESTING.md` are shared by both and need no twin.

## docs/edhrec-api.md — research, not adopted

`docs/edhrec-api.md` documents EDHREC's undocumented JSON endpoints, evaluated as a source for "how often is this card played in Commander?". **Nothing in the app calls EDHREC, and the exclusive-Scryfall rule above still stands.** Adopting it means amending that rule deliberately — EDHREC publishes no API terms, and `json.edhrec.com` is the private backend its own site consumes.

Read the doc before touching this area; it records verified findings and several dead ends worth not re-deriving:

- Use `json.edhrec.com/pages/sets/<slug>.json` — one request per set, joins to the booster list at 100%. **Never** the `edhrec.com/_next/data/<buildId>/…` form: the build ID dies on every EDHREC deploy.
- Resolve the slug as `parent_set_code or code`. Child sets (`onc`, `big`, `ltc`) have no page of their own and return **HTTP 200 with zero cards** — a 200 is not success, so validate on non-empty data.
- The payload is a **superset** of the set you asked for. Always join *from* the Scryfall card list *into* EDHREC's data; never enumerate a set from EDHREC's lists, or you'll include precon cards that can't be opened in a booster.
- `synergy` on the commander endpoint **cannot** be inverted to recover a global rate. The arithmetic looks right and yields ~57% where the true figure is 32.9%.
- Inclusion rates are far lower than intuition (median booster card ≈0.2%; a 5% card is a genuine staple), and are **near-independent of price** — two of ONE's top three EDH cards are €0.15 commons. It is a separate axis from the EV model, not a proxy for it, and must not feed the simulation maths.
