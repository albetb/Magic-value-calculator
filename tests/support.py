# -*- coding: utf-8 -*-
"""Fixture loading and the valuation snapshot, shared by the tests and tools.

`build_snapshot()` lives here rather than in the test so that the golden file
and the assertion are produced by the same code — a generator that drifts from
its checker proves nothing.
"""

from __future__ import annotations

import hashlib
import json
import pathlib
import sys
from dataclasses import asdict

ROOT = pathlib.Path(__file__).resolve().parents[1]
FIXTURES = pathlib.Path(__file__).resolve().parent / "fixtures"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from mvc.evaluation import (  # noqa: E402
    default_components,
    evaluate_fixed_product,
    evaluate_simulation,
    product_era,
    product_options,
)
from mvc.pools import build_price_pools, dedupe_regular_cards  # noqa: E402
from mvc.scryfall import parse_cards, parse_set  # noqa: E402

FIXTURE_SET_CODE = "blb"

# Deliberately not the defaults: units > 1, a non-zero extra, and a sale floor
# that actually zeroes bulk, so the snapshot exercises those paths.
SNAPSHOT_PARAMS = dict(
    units=2,
    purchase_price=5.00,
    extra_value_per_unit=1.50,
    realization_rate=0.75,
    sale_floor=1.0,
)


def load_json(name: str):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def load_sets() -> list[dict]:
    """The `fetch_all_sets()` return value: plain SetInfo-shaped dicts."""
    return load_json("sets.json")


def load_raw_cards() -> list[dict]:
    """The `fetch_set_cards('blb')` return value: raw Scryfall card dicts."""
    return load_json(f"{FIXTURE_SET_CODE}_cards.json")


def load_set_info():
    raw = next(item for item in load_sets() if item["code"] == FIXTURE_SET_CODE)
    return parse_set(raw)


def load_cards():
    return parse_cards(load_raw_cards())


def _digest(samples: tuple[float, ...]) -> dict:
    """Fingerprint a whole distribution without storing 15k floats."""
    blob = ",".join(repr(value) for value in samples).encode("utf-8")
    return {
        "n": len(samples),
        "sha256": hashlib.sha256(blob).hexdigest(),
        "first5": list(samples[:5]),
        "last5": list(samples[-5:]),
    }


def _payload(result) -> dict:
    data = asdict(result)
    data["gross_samples"] = _digest(result.gross_samples)
    data["practical_samples"] = _digest(result.practical_samples)
    return data


def build_snapshot() -> dict:
    """Every evaluation path over the frozen fixture, as comparable JSON."""
    set_info = load_set_info()
    cards = load_cards()
    booster_cards = [card for card in cards if card.booster]
    pools = build_price_pools(booster_cards)
    era = product_era(set_info)

    out: dict = {
        "cards_parsed": len(cards),
        "booster_cards": len(booster_cards),
        "deduped": len(dedupe_regular_cards(booster_cards)),
        "era": era,
        "options": product_options(set_info, True),
        "pool_sizes": {
            family: {
                finish: {rarity: len(values) for rarity, values in by_rarity.items()}
                for finish, by_rarity in pools[family].items()
            }
            for family in ("regular", "collector")
        },
        "land_pool": {finish: len(values) for finish, values in pools["land"].items()},
        "evaluations": {},
    }

    for product_key in ("play", "collector", "bundle", "gift_bundle", "prerelease", "draft_night"):
        result = evaluate_simulation(
            set_info=set_info,
            product_key=product_key,
            components=default_components(product_key, era),
            pools=pools,
            profile_uncertainty_note=None,
            **SNAPSHOT_PARAMS,
        )
        out["evaluations"][product_key] = _payload(result)

    # A custom multi-booster product, and the uncertainty-note branch that
    # forces confidence down to Bassa.
    out["evaluations"]["custom_with_note"] = _payload(
        evaluate_simulation(
            set_info=set_info,
            product_key="custom",
            components={"play": 3, "collector": 1},
            pools=pools,
            profile_uncertainty_note="nota di test",
            **SNAPSHOT_PARAMS,
        )
    )

    # The deterministic path, both finishes.
    selection = sorted(cards, key=lambda c: (c.name, c.collector_number))[:12]
    for finish in ("nonfoil", "foil"):
        out["evaluations"][f"fixed_{finish}"] = _payload(
            evaluate_fixed_product(
                set_info=set_info, selected_cards=selection, finish=finish, **SNAPSHOT_PARAMS
            )
        )

    return out


def dumps(snapshot: dict) -> str:
    return json.dumps(snapshot, indent=2, sort_keys=True, default=str)
