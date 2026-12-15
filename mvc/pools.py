# -*- coding: utf-8 -*-
"""Price pools per rarity and finish, plus the price-coverage honesty metric.

Missing prices are imputed with the median of the same pool rather than
dropped, and :func:`price_coverage` reports what fraction was real. Coverage
feeds the confidence level, so imputation never hides behind a clean number.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import replace
from typing import Any, Iterable

from .models import RARITIES, STANDALONE_BOOSTER_TYPES, CardRecord


def collector_number_key(value: str) -> tuple[int, str]:
    match = re.match(r"(\d+)", value)
    return (int(match.group(1)) if match else 10**9, value)


def _representative_score(card: CardRecord) -> tuple[Any, ...]:
    return (
        card.is_special_treatment,
        card.variation,
        card.nonfoil_price is None,
        collector_number_key(card.collector_number),
    )


def dedupe_regular_cards(cards: Iterable[CardRecord]) -> list[CardRecord]:
    """Choose one ordinary representative for each mechanically unique card."""
    by_oracle: dict[str, CardRecord] = {}
    for card in cards:
        current = by_oracle.get(card.oracle_id)
        if current is None or _representative_score(card) < _representative_score(current):
            by_oracle[card.oracle_id] = card
    return list(by_oracle.values())


def _known_median(cards: Iterable[CardRecord], finish: str) -> float:
    values = [card.foil_price if finish == "foil" else card.nonfoil_price for card in cards]
    known = [value for value in values if value is not None]
    return statistics.median(known) if known else 0.0


def _imputed_values(cards: Iterable[CardRecord], finish: str) -> list[float]:
    materialized = list(cards)
    fallback = _known_median(materialized, finish)
    values: list[float] = []
    for card in materialized:
        value = card.foil_price if finish == "foil" else card.nonfoil_price
        values.append(value if value is not None else fallback)
    return values or [0.0]


MIN_INFERRED_BOOSTER_PRINTS = 60
# Missing numbers tolerated inside the main run (a print Scryfall lacks).
MAX_NUMBERING_GAP = 3

# Promo types that mark a print as something you do not open in a normal
# booster. Any *other* promo type is treated as a harmless tag: Scryfall also
# uses promo types to label ordinary main-set cards (franchise tags on
# Universes Beyond sets, for example), so "has a promo type" is not a boundary.
NON_BOOSTER_PROMO_TYPES = frozenset(
    {
        "boosterfun", "starterdeck", "promopack", "prerelease", "bundle", "buyabox", "release",
        "datestamped", "stamped", "serialized", "startercollection", "beginnerbox", "themepack",
        "planeswalkerdeck", "intropack", "jumpstart", "gameday", "playpromo", "storechampionship",
        "draftweekend", "convention", "tourney", "judgegift", "wizardsplaynetwork", "league",
        "openhouse", "instore", "setpromo", "event", "giftbox", "commanderparty", "sldbonus",
        "playtest", "welcome", "premiereshop", "fnm", "arenaleague", "headliner",
    }
)
# Frame effects of alternate-art variants. Ordinary cards carry others
# (`legendary`, `enchantment`, ...), so only these count.
VARIANT_FRAME_EFFECTS = frozenset({"showcase", "extendedart", "inverted", "etched", "shatteredglass"})


def _plain_number(card: CardRecord) -> int | None:
    """The collector number as an int, or None for suffixed numbers like '12a' or '★'."""
    return int(card.collector_number) if card.collector_number.isdigit() else None


def _is_booster_variant_or_promo(card: CardRecord) -> bool:
    return bool(
        NON_BOOSTER_PROMO_TYPES.intersection(card.promo_types)
        or VARIANT_FRAME_EFFECTS.intersection(card.frame_effects)
        or card.border_color == "borderless"
        or (card.full_art and not card.is_basic_land)
    )


def infer_booster_prints(cards: list[CardRecord]) -> list[CardRecord]:
    """Reconstruct the main-set booster prints when Scryfall has not flagged any.

    Scryfall's `booster` flag marks the main-set run: ordinary prints numbered
    from 1, commons through mythics plus basics, and nothing after it. The run
    ends where the variants start (borderless, showcase, `boosterfun`, ...).
    So: walk the plain collector numbers up from 1, keeping ordinary prints,
    and stop at the first number that is only a variant or promo, or at a gap
    in the numbering larger than MAX_NUMBERING_GAP. On the BLB fixture this
    reproduces Scryfall's own flags exactly (see tests).

    Returns [] when the result is too small to be a real booster set, so the
    caller refuses to model it rather than guessing.
    """
    by_number: dict[int, list[CardRecord]] = {}
    for card in cards:
        number = _plain_number(card)
        if number is not None:
            by_number.setdefault(number, []).append(card)

    inferred: list[CardRecord] = []
    number, gap = 1, 0
    while number <= max(by_number, default=0):
        prints = by_number.get(number)
        if prints is None:
            gap += 1
            if gap > MAX_NUMBERING_GAP:
                break
        else:
            ordinary = [card for card in prints if not _is_booster_variant_or_promo(card)]
            if not ordinary:
                break
            gap = 0
            inferred.extend(replace(card, booster=True) for card in ordinary)
        number += 1
    return inferred if len(inferred) >= MIN_INFERRED_BOOSTER_PRINTS else []


def booster_prints_for(set_type: str, parent_set_code: str | None, cards: list[CardRecord]) -> tuple[list[CardRecord], bool]:
    """The prints a booster of this set can contain, and whether they were inferred.

    Scryfall's flag wins whenever it is present. Inference only runs for a
    standalone booster set, never for a child set or a non-booster product.
    """
    flagged = [card for card in cards if card.booster]
    if flagged:
        return flagged, False
    if parent_set_code is not None or set_type not in STANDALONE_BOOSTER_TYPES:
        return [], False
    inferred = infer_booster_prints(cards)
    return inferred, bool(inferred)


def build_price_pools(cards: list[CardRecord]) -> dict[str, Any]:
    booster_prints = [card for card in cards if card.booster]
    regular_cards = dedupe_regular_cards(booster_prints)

    pools: dict[str, Any] = {
        "regular": {"nonfoil": {}, "foil": {}},
        "collector": {"nonfoil": {}, "foil": {}},
        "land": {"nonfoil": [], "foil": []},
        "booster_prints": booster_prints,
        "regular_cards": regular_cards,
    }

    for rarity in RARITIES:
        regular_rarity = [card for card in regular_cards if card.rarity == rarity and not card.is_basic_land]
        collector_rarity = [card for card in booster_prints if card.rarity == rarity and not card.is_basic_land]
        pools["regular"]["nonfoil"][rarity] = _imputed_values(
            [card for card in regular_rarity if "nonfoil" in card.finishes], "nonfoil"
        )
        pools["regular"]["foil"][rarity] = _imputed_values(
            [card for card in regular_rarity if "foil" in card.finishes], "foil"
        )
        pools["collector"]["nonfoil"][rarity] = _imputed_values(
            [card for card in collector_rarity if "nonfoil" in card.finishes], "nonfoil"
        )
        pools["collector"]["foil"][rarity] = _imputed_values(
            [card for card in collector_rarity if "foil" in card.finishes], "foil"
        )

    # Generic land slots contain basics or dedicated common lands, not every
    # rare/DFC land in the set. Set-specific land sheets remain an explicit
    # limitation of the generic profiles.
    land_cards = [
        card
        for card in regular_cards
        if card.is_basic_land or (card.is_land and card.rarity == "common")
    ]
    pools["land"]["nonfoil"] = _imputed_values(
        [card for card in land_cards if "nonfoil" in card.finishes], "nonfoil"
    )
    pools["land"]["foil"] = _imputed_values(
        [card for card in land_cards if "foil" in card.finishes], "foil"
    )
    return pools


def price_coverage(cards: Iterable[CardRecord], finish: str) -> float:
    relevant = [card for card in cards if finish in card.finishes]
    if not relevant:
        return 0.0
    if finish == "foil":
        priced = sum(card.foil_price is not None for card in relevant)
    else:
        priced = sum(card.nonfoil_price is not None for card in relevant)
    return priced / len(relevant)
