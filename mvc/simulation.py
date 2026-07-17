# -*- coding: utf-8 -*-
"""Slot-by-slot booster profiles and the Monte Carlo runs.

Results are deterministic: :func:`_stable_seed` hashes the seed parts with
SHA-256 and ``APP_VERSION`` is one of them, so bumping the version
intentionally invalidates every cached result. Same inputs always produce the
same number — a changed output in a diff means the model changed.
"""

from __future__ import annotations

import hashlib
import math
import random
from typing import Any, Iterable

from .models import RARITIES, SIMULATION_RUNS


def _sample_value(pools: dict[str, Any], family: str, finish: str, rarity: str, rng: random.Random) -> float:
    values = pools[family][finish].get(rarity) or [0.0]
    return values[rng.randrange(len(values))]


def _sample_rare_slot(
    pools: dict[str, Any], family: str, finish: str, rng: random.Random, mythic_probability: float
) -> float:
    rarity = "mythic" if rng.random() < mythic_probability else "rare"
    values = pools[family][finish].get(rarity) or []
    if not values or values == [0.0]:
        rarity = "rare" if rarity == "mythic" else "mythic"
    return _sample_value(pools, family, finish, rarity, rng)


def _sample_wildcard(
    pools: dict[str, Any],
    family: str,
    finish: str,
    rng: random.Random,
    weights: tuple[float, float, float, float],
) -> float:
    rarity = rng.choices(RARITIES, weights=weights, k=1)[0]
    return _sample_value(pools, family, finish, rarity, rng)


def practical_card_value(value: float, realization_rate: float, sale_floor: float) -> float:
    """Discount a card to what it is actually worth to sell, or zero if bulk."""
    return value * realization_rate if value >= sale_floor else 0.0


def _add_card(
    totals: list[float], value: float, realization_rate: float, sale_floor: float
) -> None:
    totals[0] += value
    totals[1] += practical_card_value(value, realization_rate, sale_floor)


def simulate_booster_once(
    pools: dict[str, Any],
    product: str,
    rng: random.Random,
    realization_rate: float,
    sale_floor: float,
) -> tuple[float, float]:
    totals = [0.0, 0.0]

    def add(value: float) -> None:
        _add_card(totals, value, realization_rate, sale_floor)

    if product == "draft":
        common_values: list[float] = []
        for _ in range(10):
            value = _sample_value(pools, "regular", "nonfoil", "common", rng)
            common_values.append(value)
            add(value)
        for _ in range(3):
            add(_sample_value(pools, "regular", "nonfoil", "uncommon", rng))
        add(_sample_rare_slot(pools, "regular", "nonfoil", rng, 1 / 8))
        add(rng.choice(pools["land"]["nonfoil"]))
        if rng.random() < 1 / 3:
            # The foil replaces one of the ten commons already sampled.
            removed = rng.choice(common_values)
            totals[0] -= removed
            totals[1] -= practical_card_value(removed, realization_rate, sale_floor)
            add(_sample_wildcard(pools, "regular", "foil", rng, (0.58, 0.33, 0.075, 0.015)))

    elif product == "set":
        # Generic historical Set Booster profile. The exact C/U mix varied.
        common_count, uncommon_count = rng.choices(
            [(5, 1), (4, 2), (3, 3), (2, 4), (1, 5), (0, 6)],
            weights=(0.35, 0.40, 0.125, 0.07, 0.035, 0.02),
            k=1,
        )[0]
        for _ in range(common_count):
            add(_sample_value(pools, "regular", "nonfoil", "common", rng))
        for _ in range(uncommon_count):
            add(_sample_value(pools, "regular", "nonfoil", "uncommon", rng))
        # Head-turning C/U slot.
        add(
            _sample_value(
                pools,
                "regular",
                "nonfoil",
                "uncommon" if rng.random() < 0.65 else "common",
                rng,
            )
        )
        for _ in range(2):
            add(_sample_wildcard(pools, "regular", "nonfoil", rng, (0.70, 0.175, 0.105, 0.02)))
        add(_sample_rare_slot(pools, "regular", "nonfoil", rng, 1 / 7.4))
        add(_sample_wildcard(pools, "regular", "foil", rng, (0.58, 0.33, 0.075, 0.015)))
        land_finish = "foil" if rng.random() < 0.15 else "nonfoil"
        add(rng.choice(pools["land"][land_finish]))

    elif product == "play":
        for _ in range(7):
            add(_sample_value(pools, "regular", "nonfoil", "common", rng))
        for _ in range(3):
            add(_sample_value(pools, "regular", "nonfoil", "uncommon", rng))
        add(_sample_rare_slot(pools, "regular", "nonfoil", rng, 1 / 7))
        land_finish = "foil" if rng.random() < 0.20 else "nonfoil"
        add(rng.choice(pools["land"][land_finish]))
        add(_sample_wildcard(pools, "regular", "nonfoil", rng, (0.171, 0.621, 0.179, 0.029)))
        add(_sample_wildcard(pools, "regular", "foil", rng, (0.581, 0.334, 0.073, 0.012)))

    elif product == "collector":
        # Generic current fallback: 15 cards, 5 guaranteed R/M and 10 foils.
        for _ in range(5):
            add(_sample_value(pools, "collector", "foil", "common", rng))
        for _ in range(3):
            add(_sample_value(pools, "collector", "foil", "uncommon", rng))
        add(rng.choice(pools["land"]["nonfoil"]))
        add(_sample_rare_slot(pools, "collector", "foil", rng, 1 / 7))
        for _ in range(4):
            add(_sample_rare_slot(pools, "collector", "nonfoil", rng, 1 / 7))
        add(_sample_wildcard(pools, "collector", "foil", rng, (0.40, 0.30, 0.24, 0.06)))
    else:
        raise ValueError(f"Profilo booster sconosciuto: {product}")

    return round(totals[0], 4), round(totals[1], 4)


def _stable_seed(*parts: Any) -> int:
    encoded = "|".join(str(part) for part in parts).encode("utf-8")
    return int.from_bytes(hashlib.sha256(encoded).digest()[:8], "big")


def simulate_product(
    pools: dict[str, Any],
    components: dict[str, int],
    units: int,
    extra_value_per_unit: float,
    realization_rate: float,
    sale_floor: float,
    seed_parts: tuple[Any, ...],
    runs: int = SIMULATION_RUNS,
) -> tuple[list[float], list[float]]:
    rng = random.Random(_stable_seed(*seed_parts, realization_rate, sale_floor, units))
    per_booster: dict[str, list[tuple[float, float]]] = {}
    for product, count in components.items():
        if count <= 0:
            continue
        per_booster[product] = [
            simulate_booster_once(pools, product, rng, realization_rate, sale_floor)
            for _ in range(runs)
        ]

    gross_samples: list[float] = []
    practical_samples: list[float] = []
    extra_gross = extra_value_per_unit * units
    extra_practical = practical_card_value(extra_value_per_unit, realization_rate, sale_floor) * units

    for index in range(runs):
        gross = extra_gross
        practical = extra_practical
        for product, count in components.items():
            distribution = per_booster.get(product)
            if not distribution:
                continue
            for offset in range(count * units):
                sample = distribution[(index + offset * 997) % runs]
                gross += sample[0]
                practical += sample[1]
        gross_samples.append(round(gross, 4))
        practical_samples.append(round(practical, 4))

    return gross_samples, practical_samples


def quantile(values: Iterable[float], probability: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * min(1.0, max(0.0, probability))
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return ordered[lower]
    fraction = position - lower
    return ordered[lower] * (1 - fraction) + ordered[upper] * fraction
