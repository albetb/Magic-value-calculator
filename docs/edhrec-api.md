# EDHREC JSON endpoints — findings

Notes on using EDHREC to answer *"how likely is this pack to contain a Commander-played card?"*
Verified 2026-07-17 against live endpoints; deck counts drift daily, so treat numbers as
illustrative.

**Status: evaluated, not adopted.** Nothing in `app.py` calls EDHREC today. Read
[Legitimacy](#legitimacy-read-before-adopting) before wiring this in.

## TL;DR

- Use `https://json.edhrec.com/pages/sets/<slug>.json`. One request returns every card in the set
  with its format-wide inclusion rate. Joins to `app.py`'s booster list at **100%** (261/261 on ONE).
- **Resolve the slug as `parent_set_code or code`.** Child sets return HTTP 200 with an *empty*
  payload. See [Resolving the set link](#resolving-the-set-link).
- **Never** use `edhrec.com/_next/data/<buildId>/sets/<code>.json`. The build ID dies on next deploy.
- **A 200 is not success.** Validate that you got non-empty rates.
- **Rates are far lower than intuition.** Median ONE booster card: 0.23%. Calibrate against the real
  distribution, not gut feel. See [Calibration](#calibration-the-main-trap).

## The endpoint

```
https://json.edhrec.com/pages/sets/one.json
```

Cards live under `container.json_dict.cardlists[]`, in six lists:

| tag | count (ONE) | in ONE boosters? |
|---|---|---|
| `cards(one)` | 252 | yes |
| `reprints` | 130 | yes |
| `commanders(one)` | 28 | yes |
| `cards(onc)` | 28 | **no** — Commander precon |
| `commanders(onc)` | 6 | **no** — Commander precon |
| `commanders(reprints)` | 2 | varies |

Each `cardviews[]` entry:

```json
{
  "name": "Mondrak, Glory Dominus",
  "sanitized": "mondrak-glory-dominus",
  "num_decks": 267428,
  "potential_decks": 4358440
}
```

`num_decks / potential_decks` is the **format-wide inclusion rate**: the fraction of decks that
could *legally* run the card and do. `potential_decks` is a colour-identity bucket (~9.39M
colourless, ~4.33M green, ~4.68M red, ~708k for a WUBG identity), so the ratio already normalises
for legality. Verified identical to the per-card endpoint on every card spot-checked — the set
endpoint is not an approximation.

> **Commander entries carry `label` (`"17155 decks"`) instead of `potential_decks`.** Guard for it.

### Why not the `_next/data` URL

```
https://edhrec.com/_next/data/4EtXfwS0m2GJGjs6MjUUo/sets/one.json?setCode=one   ❌
```

`4EtXfwS0m2GJGjs6MjUUo` is a Next.js build ID, regenerated on every deploy. It currently returns the
same payload (94,600 vs 94,562 bytes — the difference is the `pageProps`/`cookies` wrapper), but it
*will* break, and recovering the new ID means scraping `__NEXT_DATA__` out of EDHREC's HTML. The
`json.edhrec.com` form has no build ID and returns exactly the inner `pageProps.data` object.

## Resolving the set link

Scryfall set codes map directly onto EDHREC set slugs — `one` → `/pages/sets/one.json` — with **one
exception that matters** and two failure modes that don't announce themselves.

### The rule: redirect child sets to the parent

EDHREC has no standalone page for a child set. It files those cards under the **parent's** page, in
a `cards(<child>)` list. The child's own slug returns **HTTP 200 with zero cards**:

| Scryfall code | `parent_set_code` | own page | cards |
|---|---|---|---|
| `onc` (ONE Commander) | `one` | 200 | **0** |
| `big` (The Big Score) | `otj` | 200 | **0** |
| `ltc` (LOTR Commander) | `ltr` | 200 | **0** |
| `moc` (MOM Commander) | `mom` | 200 | **0** |
| `who` (Doctor Who) | *none* | 200 | 437 ✅ |

`app.py` already carries `parent_set_code` on `SetInfo`, so the fix is one line:

```python
def edhrec_set_slug(set_info: SetInfo) -> str:
    return (set_info.parent_set_code or set_info.code).lower()
```

**Consequence: the payload is a superset, not your set.** Resolving `big` returns OTJ's 607 rates;
`j25` returns Foundations' 1211. That's correct — the child's cards genuinely live there — but never
assume the response is scoped to the set you asked for. Always join *from* your Scryfall card list
*into* the rates dict; never iterate the EDHREC lists to enumerate a set.

### Failure modes

| Symptom | Cause | Handling |
|---|---|---|
| **HTTP 403** | Unknown slug — *or* rate-limited/blocked. Indistinguishable. | Treat as unavailable. Don't retry; you may be hammering a host already refusing you. |
| **200, zero cards** | Child set queried on its own slug. | Redirect to parent. If still empty, unavailable. |
| **200, no `container` key** | Occasional odd payload. | Treat as a miss, not a crash. |
| **`potential_decks == 0`** | Banned card (Black Lotus: `num_decks: 0, potential_decks: 0, banned: true`). | Guard the denominator. |

**A 200 is not success.** `onc` and `big` prove it: valid JSON, valid structure, zero cards. Validate
on *non-empty rates*, never on status code.

### Coverage

Tested across 26 recent standalone booster sets: **24/26 resolved (92%)**. Both failures — `ph23`
(2023 Heroes of the Realm) and `punk` — are promo/novelty sets that were never booster products, so
real-world coverage of sets this app can model is effectively total.

Historical depth is excellent: everything back to **Unlimited (1993)** resolves. Only **Alpha
(`lea`) and Beta (`leb`) 403** — presumably because they predate Commander-legal card data.

```
lea  HTTP 403      leb  HTTP 403      2ed  291 cards (1993-12-01)
arn   77 cards     ice  372 cards     mrd  288 cards      tsp  297 cards
```

### Tested resolver

Verified verbatim — `one` → 410 rates, `big` → 607 via `otj`, `onc` → 410 via `one`, `lea` →
degrades to unavailable, ONE join 261/261 = 100%.

```python
import json, re, urllib.error, urllib.request

EDHREC_BASE = "https://json.edhrec.com/pages/sets"


def edhrec_set_slug(set_info) -> str:
    """EDHREC files a child set's cards under its parent's page."""
    return (set_info.parent_set_code or set_info.code).lower()


def fetch_edhrec_rates(slug: str) -> dict[str, float]:
    """Map card slug -> EDH inclusion rate. Returns {} on any failure; never raises."""
    if not re.fullmatch(r"[a-z0-9]{1,8}", slug):
        return {}
    try:
        request = urllib.request.Request(
            f"{EDHREC_BASE}/{slug}.json",
            headers={"User-Agent": "MagicValueCalculator/2.0"},
        )
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.loads(response.read())
    except (urllib.error.HTTPError, urllib.error.URLError, ValueError, TimeoutError):
        return {}  # 403 = unknown slug OR rate-limited; indistinguishable, so give up

    if not isinstance(payload, dict):
        return {}
    cardlists = (payload.get("container") or {}).get("json_dict", {}).get("cardlists") or []

    rates: dict[str, float] = {}
    for cardlist in cardlists:
        for cardview in cardlist.get("cardviews") or []:
            potential = cardview.get("potential_decks") or 0
            slug_key = cardview.get("sanitized")
            if potential and slug_key:  # commanders carry `label`, no potential_decks
                rates[slug_key] = cardview["num_decks"] / potential
    return rates


def edhrec_card_slug(name: str, layout: str) -> str:
    """Scryfall name -> EDHREC slug. Split cards keep both faces; others take the first."""
    if layout != "split":
        name = name.split("//")[0]
    name = re.sub(r"['\",.:!?]", "", name.strip().lower())
    return re.sub(r"[^a-z0-9]+", "-", name).strip("-")
```

Empty dict means "no data" — every caller must degrade to *not available*, never to zero. A card
with no EDHREC entry is unknown, not unplayed.

### Card slug traps

Base rule: lowercase, strip apostrophes/commas, spaces to hyphens (`Kodama's Reach` →
`kodamas-reach`). Multi-face cards diverge, and Scryfall hands you the combined name:

| Scryfall `name` | Layout | Correct slug | Naive |
|---|---|---|---|
| `Vorinclex // The Grand Evolution` | `transform` | `vorinclex` (first face) | `vorinclex-the-grand-evolution` → **403** |
| `Wear // Tear` | `split` | `wear-tear` (both faces) | `wear-tear` → OK |

Transform and split follow **different** rules — drive it off Scryfall's `layout` field. On ONE this
never bit (261/261 matched), but it will on a set with more split cards.

## Joining to `app.py`

Join **from** the Scryfall booster list **into** the rates dict:

```python
rates = fetch_edhrec_rates(edhrec_set_slug(selected_set))
booster = [c for c in cards if c.booster and not c.is_basic_land]
rate_by_id = {c.id: rates.get(edhrec_card_slug(c.name, c.layout)) for c in booster}
```

Measured on ONE: **261/261 deduped booster cards matched (100%)**, zero misses.

**Direction matters.** Joining from Scryfall means `cards(onc)` — precon cards that can never be
opened in an ONE booster — is never looked up, so it's excluded for free. Iterating the EDHREC lists
directly would silently pad the set with unopenable cards and inflate every probability.

> `CardRecord` does not currently store `layout`. Adding it to `normalize_card()` is a one-line
> change and is required for correct split-card slugs.

## Calibration — the main trap

Rates are **much** lower than intuition. The denominator is millions of decks. For ONE's 261 booster
cards:

| | |
|---|---|
| Most-played (Phyrexian Arena) | **15.0%** |
| 90th percentile | 2.2% |
| **Median** | **0.23%** |
| Least-played | 0.011% |

| Threshold | Cards clearing it |
|---|---|
| ≥5% | 9 / 261 |
| ≥2% | 27 / 261 |
| ≥1% | 52 / 261 |
| ≥0.5% | 91 / 261 |

**A 5% card is a genuine staple.** Sol Ring at 83% is a singular outlier, not a reference point. A
naive "commonly played = 50%" cutoff scores every set at zero.

Top EDH-played cards openable in ONE boosters:

| Card | Rate | Rarity | EUR |
|---|---|---|---|
| Phyrexian Arena | 15.03% | rare | 3.61 |
| Terramorphic Expanse | 14.64% | common | 0.15 |
| Thrill of Possibility | 9.28% | common | 0.11 |
| Blackcleave Cliffs | 6.15% | rare | 1.73 |
| Mondrak, Glory Dominus | 6.14% | mythic | 29.74 |

Two of the top three are commons worth ~€0.15. **EDH playability and price are close to
independent** — this is a *different* axis from the EV model, not a proxy for it.

## Worked result

P(a Draft booster of ONE contains ≥1 card above threshold), from per-rarity qualifying fractions and
the 10C/3U/1×(R or M, mythic 1/8) profile:

| Threshold | common | uncommon | rare | mythic | **P(≥1 per pack)** |
|---|---|---|---|---|---|
| ≥5% | 2/101 | 0/80 | 6/60 | 1/20 | **25.8%** |
| ≥2% | 3/101 | 5/80 | 11/60 | 8/20 | **51.9%** |
| ≥1% | 8/101 | 10/80 | 20/60 | 14/20 | **81.8%** |

The swing from 26% to 82% across a plausible threshold range is the headline risk: **the threshold
choice dominates the answer.** Showing a percentile within the set, or the whole curve, is more
honest than a hardcoded cutoff — and fits an app that already refuses to oversell low-confidence
estimates.

## If adopted

- Route through a rate-limited helper mirroring `scryfall_get()`, host-pinned like
  `_validate_scryfall_url()`, wrapped in `@st.cache_data(ttl=CACHE_TTL_SECONDS)`.
- **Fail soft.** Missing rates degrade to "not available"; never break a valuation.
- **Keep it out of the EV maths.** EDH playability is a separate axis from price (see the €0.15
  commons). Context for the user, not an input to the simulation.
- Carry a confidence caveat: EDHREC samples decklists people chose to publish — not a random sample
  of Commander players. A popularity signal, not ground truth.

## Legitimacy — read before adopting

Scryfall documents a public API and asks for rate-limiting in return. **EDHREC publishes no API
terms**; `json.edhrec.com` is the private backend its own site consumes. It works, but it is not a
committed interface, and the 403s suggest traffic is noticed.

`CLAUDE.md` / `AGENTS.md` state data comes *exclusively* from the Scryfall JSON API. Adopting EDHREC
means **amending that constraint deliberately**, not quietly contradicting it.

## Reproducing

`set_extraction.json` (Phyrexia: All Will Be One, via the `_next/data` URL) and
`test_extraction.json` (Vorinclex commander page) are saved captures kept as structure references.

```python
import json, urllib.request

req = urllib.request.Request(
    "https://json.edhrec.com/pages/sets/one.json",
    headers={"User-Agent": "MagicValueCalculator/2.0"},
)
data = json.load(urllib.request.urlopen(req, timeout=20))

rates = {}
for lst in data["container"]["json_dict"]["cardlists"]:
    for cv in lst.get("cardviews", []):
        potential = cv.get("potential_decks") or 0
        if potential:
            rates[cv["sanitized"]] = cv["num_decks"] / potential

print(f"{len(rates)} cards with a rate")
print(f"phyrexian-arena: {rates['phyrexian-arena']:.2%}")
```
