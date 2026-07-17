# -*- coding: utf-8 -*-
"""Italian-locale formatting and the option labels used by the select widgets."""

from __future__ import annotations

from ..models import SET_TYPE_LABELS, CardRecord, SetInfo
from ..pools import collector_number_key


def format_eur(value: float) -> str:
    return f"{value:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def format_pct(value: float, decimals: int = 1) -> str:
    """Format a 0..1 fraction as an Italian percentage: 0.524 -> '52,4%'."""
    return f"{value * 100:.{decimals}f}%".replace(".", ",")


def format_ratio(value: float) -> str:
    """Format the value/price multiple: 1.22 -> '1,22×'."""
    if value == float("inf"):
        return "∞"
    return f"{value:.2f}×".replace(".", ",")


def set_label(item: SetInfo) -> str:
    year = (item.released_at or "????")[:4]
    type_label = SET_TYPE_LABELS.get(item.set_type, item.set_type.replace("_", " ").title())
    return f"{item.name} · {item.code.upper()} · {year} · {type_label}"


def card_choice_label(card: CardRecord) -> str:
    nonfoil = format_eur(card.nonfoil_price) if card.nonfoil_price is not None else "n/d"
    foil = format_eur(card.foil_price) if card.foil_price is not None else "n/d"
    return f"{card.name} · #{card.collector_number} · non foil {nonfoil} · foil {foil}"


def sort_prints_for_selection(cards: list[CardRecord]) -> list[CardRecord]:
    """Order every print of a set for the fixed-product picker."""
    return sorted(cards, key=lambda card: (card.name, collector_number_key(card.collector_number)))
