# -*- coding: utf-8 -*-
"""Confidence, verdicts, and the two evaluation paths.

Both paths produce the same :class:`EvaluationResult`, which is the sole
contract the rendering layer reads. Every verdict is computed from the
practical value, never the gross one.
"""

from __future__ import annotations

import math
import statistics
from typing import Any

from .models import (
    APP_VERSION,
    INFERRED_BOOSTER_NOTE,
    PRODUCT_LABELS,
    PROFILE_NOTES,
    STANDALONE_BOOSTER_TYPES,
    CardRecord,
    EvaluationResult,
    SetInfo,
)
from .pools import price_coverage
from .simulation import practical_card_value, quantile, simulate_product


def assess_confidence(product_key: str, components: dict[str, int], coverage: float) -> str:
    if coverage < 0.50:
        return "Insufficiente"
    if product_key == "fixed":
        return "Alta" if coverage >= 0.95 else "Media"
    if "collector" in components:
        return "Bassa"
    if coverage < 0.85:
        return "Bassa"
    return "Media"


def make_verdict(
    practical_mean: float,
    purchase_price: float,
    chance_break_even: float,
    confidence: str,
) -> tuple[str, str, str]:
    """Short-circuit on low confidence *before* looking at the ratio.

    A low-confidence estimate must never render as a confident buy signal, so
    this ordering is load-bearing.
    """
    if confidence == "Insufficiente":
        return (
            "DATI INSUFFICIENTI",
            "Troppi prezzi mancano: il confronto non sarebbe abbastanza affidabile.",
            "info",
        )
    if confidence == "Bassa":
        return (
            "STIMA SPERIMENTALE",
            "La composizione esatta non è disponibile: usa i numeri come ordine di grandezza, non come consiglio definitivo.",
            "info",
        )

    ratio = practical_mean / purchase_price if purchase_price > 0 else math.inf
    if ratio >= 1.15 and chance_break_even >= 0.45:
        return (
            "PREZZO INTERESSANTE",
            "Il valore pratico atteso supera il prezzo con una probabilità di rientro non trascurabile.",
            "good",
        )
    if ratio >= 1.15:
        return (
            "EV POSITIVO, MA SPECULATIVO",
            "La media è favorevole, ma dipende da pochi colpi importanti e molte aperture restano in perdita.",
            "warn",
        )
    if ratio >= 0.90:
        return (
            "ZONA GRIGIA",
            "Il prezzo è vicino al valore pratico atteso: ha senso soprattutto se ti piace aprire il prodotto.",
            "warn",
        )
    return (
        "NON CONVIENE ECONOMICAMENTE",
        "Il valore pratico atteso è sensibilmente inferiore al prezzo richiesto.",
        "bad",
    )


def evaluate_simulation(
    *,
    set_info: SetInfo,
    product_key: str,
    components: dict[str, int],
    units: int,
    purchase_price: float,
    extra_value_per_unit: float,
    realization_rate: float,
    sale_floor: float,
    pools: dict[str, Any],
    profile_uncertainty_note: str | None = None,
    booster_inferred: bool = False,
) -> EvaluationResult:
    gross, practical = simulate_product(
        pools,
        components,
        units,
        extra_value_per_unit,
        realization_rate,
        sale_floor,
        (set_info.code, product_key, APP_VERSION),
    )
    total_purchase = purchase_price * units
    gross_mean = statistics.fmean(gross)
    practical_mean = statistics.fmean(practical)
    relevant_cards = pools["booster_prints"]
    nonfoil_coverage = price_coverage(relevant_cards, "nonfoil")
    foil_coverage = price_coverage(relevant_cards, "foil")
    needs_foil = any(key in {"play", "set", "collector", "draft"} for key in components)
    coverage = min(nonfoil_coverage, foil_coverage) if needs_foil else nonfoil_coverage
    confidence = assess_confidence(product_key, components, coverage)
    if profile_uncertainty_note and confidence not in {"Insufficiente", "Bassa"}:
        confidence = "Bassa"
    chance_break_even = sum(value >= total_purchase for value in practical) / len(practical)
    chance_half = sum(value >= total_purchase * 0.5 for value in practical) / len(practical)
    verdict, verdict_detail, verdict_style = make_verdict(
        practical_mean, total_purchase, chance_break_even, confidence
    )
    notes_list = [PROFILE_NOTES[key] for key in components if key in PROFILE_NOTES]
    if profile_uncertainty_note:
        notes_list.append(profile_uncertainty_note)
    if booster_inferred:
        notes_list.append(INFERRED_BOOSTER_NOTE)
    notes = tuple(notes_list)

    return EvaluationResult(
        set_code=set_info.code,
        set_name=set_info.name,
        product_key=product_key,
        product_label=PRODUCT_LABELS[product_key],
        components=components,
        units=units,
        purchase_price=total_purchase,
        gross_mean=gross_mean,
        gross_median=statistics.median(gross),
        practical_mean=practical_mean,
        practical_median=statistics.median(practical),
        p10_practical=quantile(practical, 0.10),
        p90_practical=quantile(practical, 0.90),
        chance_break_even=chance_break_even,
        chance_half_back=chance_half,
        edge=practical_mean - total_purchase,
        ratio=practical_mean / total_purchase if total_purchase > 0 else math.inf,
        coverage_nonfoil=nonfoil_coverage,
        coverage_foil=foil_coverage,
        confidence=confidence,
        verdict=verdict,
        verdict_detail=verdict_detail,
        verdict_style=verdict_style,
        profile_notes=notes,
        gross_samples=tuple(gross),
        practical_samples=tuple(practical),
    )


def evaluate_fixed_product(
    *,
    set_info: SetInfo,
    selected_cards: list[CardRecord],
    finish: str,
    units: int,
    purchase_price: float,
    extra_value_per_unit: float,
    realization_rate: float,
    sale_floor: float,
) -> EvaluationResult:
    raw_values = [card.foil_price if finish == "foil" else card.nonfoil_price for card in selected_cards]
    known = [value for value in raw_values if value is not None]
    fallback = statistics.median(known) if known else 0.0
    values = [value if value is not None else fallback for value in raw_values]
    gross_per_unit = sum(values) + extra_value_per_unit
    practical_per_unit = sum(
        practical_card_value(value, realization_rate, sale_floor) for value in values
    ) + practical_card_value(extra_value_per_unit, realization_rate, sale_floor)
    gross_total = gross_per_unit * units
    practical_total = practical_per_unit * units
    total_purchase = purchase_price * units
    coverage = len(known) / len(raw_values) if raw_values else 0.0
    confidence = assess_confidence("fixed", {}, coverage)
    chance = 1.0 if practical_total >= total_purchase else 0.0
    verdict, detail, style = make_verdict(practical_total, total_purchase, chance, confidence)

    return EvaluationResult(
        set_code=set_info.code,
        set_name=set_info.name,
        product_key="fixed",
        product_label=PRODUCT_LABELS["fixed"],
        components={},
        units=units,
        purchase_price=total_purchase,
        gross_mean=gross_total,
        gross_median=gross_total,
        practical_mean=practical_total,
        practical_median=practical_total,
        p10_practical=practical_total,
        p90_practical=practical_total,
        chance_break_even=chance,
        chance_half_back=1.0 if practical_total >= total_purchase * 0.5 else 0.0,
        edge=practical_total - total_purchase,
        ratio=practical_total / total_purchase if total_purchase > 0 else math.inf,
        coverage_nonfoil=coverage if finish == "nonfoil" else 0.0,
        coverage_foil=coverage if finish == "foil" else 0.0,
        confidence=confidence,
        verdict=verdict,
        verdict_detail=detail,
        verdict_style=style,
        profile_notes=(
            "Valore deterministico delle stampe selezionate. Scryfall non raggruppa i singoli Secret Lair drop: verifica di aver selezionato esattamente le carte incluse.",
        ),
        gross_samples=(gross_total,),
        practical_samples=(practical_total,),
    )


def product_era(set_info: SetInfo) -> str:
    """Infer the booster era from the release date, not from set metadata."""
    released = set_info.released_at or "0000-00-00"
    if released >= "2024-02-09":
        return "play"
    if released >= "2020-09-25":
        return "set"
    return "draft"


def product_options(set_info: SetInfo, has_booster_cards: bool) -> list[str]:
    """Gate what the user may select.

    Deliberately collapses to ``["fixed"]`` rather than inventing a booster
    profile for something that has no reconstructible one.
    """
    if (
        not has_booster_cards
        or set_info.parent_set_code is not None
        or set_info.set_type not in STANDALONE_BOOSTER_TYPES
    ):
        return ["fixed"]

    era = product_era(set_info)
    if era == "play":
        return [
            "play",
            "collector",
            "bundle",
            "gift_bundle",
            "prerelease",
            "draft_night",
            "custom",
            "fixed",
        ]
    if era == "set":
        return [
            "set",
            "draft",
            "collector",
            "bundle",
            "gift_bundle",
            "prerelease",
            "custom",
            "fixed",
        ]
    return ["draft", "bundle", "prerelease", "custom", "fixed"]


def default_components(product_key: str, era: str) -> dict[str, int]:
    if product_key in {"play", "draft", "set", "collector"}:
        return {product_key: 1}
    if product_key == "bundle":
        return {era: 9 if era == "play" else (8 if era == "set" else 10)}
    if product_key == "gift_bundle":
        return {era: 9 if era == "play" else (8 if era == "set" else 10), "collector": 1}
    if product_key == "prerelease":
        # Set-era prerelease kits still contained Draft Boosters.
        return {"play" if era == "play" else "draft": 6}
    if product_key == "draft_night":
        return {"play": 12, "collector": 1}
    return {}
