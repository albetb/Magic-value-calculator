# -*- coding: utf-8 -*-
"""Magic Value Calculator.

Streamlit application that estimates the expected singles value of sealed
Magic: The Gathering products from Scryfall card prices. Scryfall does not
publish sealed-product SKUs or collation odds, so every result also carries an
explicit confidence level and the UI clearly separates sourced data from model
assumptions.
"""

from __future__ import annotations

import hashlib
import math
import random
import re
import statistics
import threading
import time
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import date
from typing import Any, Iterable
from urllib.parse import urlparse

import matplotlib.pyplot as plt
import requests
import streamlit as st


APP_VERSION = "2.0"
API_BASE = "https://api.scryfall.com"
CACHE_TTL_SECONDS = 24 * 60 * 60
SIMULATION_RUNS = 15_000
RARITIES = ("common", "uncommon", "rare", "mythic")
RARITY_LABELS = {
    "common": "Comuni",
    "uncommon": "Non comuni",
    "rare": "Rare",
    "mythic": "Mitiche",
}

SET_TYPE_LABELS = {
    "core": "Set base",
    "expansion": "Espansione",
    "masters": "Masters",
    "eternal": "Eternal",
    "masterpiece": "Bonus sheet / Masterpiece",
    "draft_innovation": "Draft speciale",
    "commander": "Commander",
    "box": "Box / Secret Lair",
    "from_the_vault": "From the Vault",
    "spellbook": "Signature Spellbook",
    "premium_deck": "Premium Deck",
    "duel_deck": "Duel Deck",
    "planechase": "Planechase",
    "archenemy": "Archenemy",
    "starter": "Starter",
    "promo": "Promo",
    "funny": "Un-set",
    "arsenal": "Commander Arsenal",
    "treasure_chest": "Treasure Chest",
    "vanguard": "Vanguard",
    "alchemy": "Alchemy",
    "token": "Token",
    "memorabilia": "Memorabilia",
    "minigame": "Minigame",
}

PRODUCT_LABELS = {
    "play": "Play Booster",
    "draft": "Draft Booster",
    "set": "Set Booster",
    "collector": "Collector Booster (stima sperimentale)",
    "bundle": "Bundle",
    "gift_bundle": "Gift Bundle",
    "prerelease": "Prerelease Pack",
    "draft_night": "Draft Night",
    "custom": "Prodotto multipack personalizzato",
    "fixed": "Contenuto fisso / Secret Lair",
}

PROFILE_NOTES = {
    "play": (
        "Profilo Play generico da 14 carte: 7 comuni, 3 non comuni, una "
        "rara/mitica, una terra, una wildcard non foil e una wildcard foil. "
        "Bonus sheet e percentuali speciali possono cambiare da set a set."
    ),
    "draft": (
        "Profilo Draft classico da 15 carte con una rara/mitica garantita e "
        "possibilità stimata di foil che sostituisce una comune."
    ),
    "set": (
        "Profilo Set generico da 12 carte con due wildcard, una foil e una "
        "rara/mitica garantita. The List non è ricostruibile automaticamente."
    ),
    "collector": (
        "I Collector Booster cambiano composizione per ogni set. Questa è una "
        "stima sperimentale (15 carte, 5 rare/mitiche e circa 10 foil), non una "
        "collation ufficiale del prodotto selezionato."
    ),
}

STATIC_CSS = """
<style>
    .block-container { max-width: 1180px; padding-top: 2rem; }
    [data-testid="stMetricValue"] { font-weight: 750; }
    .mvc-kicker { color: #7c8594; font-size: .95rem; margin-bottom: .2rem; }
    .mvc-subtitle { color: #7c8594; max-width: 780px; margin-top: -.5rem; }
    .mvc-verdict {
        border-radius: 14px; padding: 1rem 1.15rem; margin: .4rem 0 1rem 0;
        border: 1px solid rgba(127,127,127,.25);
    }
    .mvc-good { background: rgba(39, 174, 96, .13); }
    .mvc-warn { background: rgba(241, 196, 15, .14); }
    .mvc-bad { background: rgba(231, 76, 60, .13); }
    .mvc-info { background: rgba(52, 152, 219, .12); }
    .mvc-verdict h3 { margin: 0 0 .35rem 0; }
    .mvc-verdict p { margin: 0; }
</style>
"""


class ScryfallError(RuntimeError):
    """A user-safe Scryfall API error."""


@dataclass(frozen=True)
class SetInfo:
    code: str
    name: str
    set_type: str
    released_at: str | None
    card_count: int
    digital: bool
    foil_only: bool
    nonfoil_only: bool
    icon_svg_uri: str | None
    scryfall_uri: str | None
    parent_set_code: str | None


@dataclass(frozen=True)
class CardRecord:
    id: str
    oracle_id: str
    name: str
    set_code: str
    collector_number: str
    rarity: str
    type_line: str
    nonfoil_price: float | None
    foil_price: float | None
    etched_price: float | None
    finishes: tuple[str, ...]
    booster: bool
    variation: bool
    full_art: bool
    border_color: str
    frame_effects: tuple[str, ...]
    promo_types: tuple[str, ...]
    image_url: str | None
    art_crop_url: str | None
    scryfall_uri: str | None

    @property
    def is_basic_land(self) -> bool:
        return "basic land" in self.type_line.lower()

    @property
    def is_land(self) -> bool:
        return "land" in self.type_line.lower()

    @property
    def is_special_treatment(self) -> bool:
        return bool(
            self.variation
            or self.full_art
            or self.border_color == "borderless"
            or self.frame_effects
            or self.promo_types
        )


@dataclass(frozen=True)
class EvaluationResult:
    set_code: str
    set_name: str
    product_key: str
    product_label: str
    components: dict[str, int]
    units: int
    purchase_price: float
    gross_mean: float
    gross_median: float
    practical_mean: float
    practical_median: float
    p10_practical: float
    p90_practical: float
    chance_break_even: float
    chance_half_back: float
    edge: float
    ratio: float
    coverage_nonfoil: float
    coverage_foil: float
    confidence: str
    verdict: str
    verdict_detail: str
    verdict_style: str
    profile_notes: tuple[str, ...]
    gross_samples: tuple[float, ...]
    practical_samples: tuple[float, ...]


SESSION = requests.Session()
SESSION.headers.update(
    {
        "User-Agent": f"MagicValueCalculator/{APP_VERSION}",
        "Accept": "application/json;q=0.9,*/*;q=0.8",
    }
)
_REQUEST_LOCK = threading.Lock()
_LAST_REQUEST_AT = 0.0


def _minimum_interval(url: str) -> float:
    """Use Scryfall's stricter current limit for card lookup endpoints."""
    path = urlparse(url).path
    if path.startswith(("/cards/search", "/cards/named", "/cards/random", "/cards/collection")):
        return 0.52
    return 0.11


def _validate_scryfall_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.netloc != "api.scryfall.com":
        raise ScryfallError("Scryfall ha restituito un collegamento API non valido.")


def scryfall_get(url: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Fetch one Scryfall JSON object while respecting endpoint rate limits."""
    global _LAST_REQUEST_AT
    _validate_scryfall_url(url)

    with _REQUEST_LOCK:
        elapsed = time.monotonic() - _LAST_REQUEST_AT
        wait_for = _minimum_interval(url) - elapsed
        if wait_for > 0:
            time.sleep(wait_for)

        try:
            response = SESSION.get(url, params=params, timeout=(5, 25))
        except requests.Timeout as exc:
            raise ScryfallError("Scryfall non ha risposto in tempo. Riprova tra poco.") from exc
        except requests.RequestException as exc:
            raise ScryfallError("Non riesco a raggiungere Scryfall. Controlla la connessione.") from exc
        finally:
            _LAST_REQUEST_AT = time.monotonic()

    if response.status_code == 404:
        raise ScryfallError("Scryfall non ha trovato dati per questa selezione.")
    if response.status_code == 429:
        raise ScryfallError("Limite Scryfall raggiunto. Attendi almeno 30 secondi e riprova.")
    if response.status_code >= 500:
        raise ScryfallError("Scryfall è temporaneamente indisponibile. Riprova più tardi.")

    try:
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise ScryfallError("Scryfall ha restituito una risposta non valida.") from exc

    if not isinstance(payload, dict):
        raise ScryfallError("Formato della risposta Scryfall non riconosciuto.")
    if payload.get("object") == "error":
        raise ScryfallError("Scryfall non può completare questa ricerca.")
    return payload


def _to_price(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        price = float(value)
    except (TypeError, ValueError):
        return None
    return price if math.isfinite(price) and price >= 0 else None


def _card_image(card: dict[str, Any], kind: str) -> str | None:
    image_uris = card.get("image_uris") or {}
    if image_uris.get(kind):
        return image_uris[kind]
    for face in card.get("card_faces") or []:
        face_uris = face.get("image_uris") or {}
        if face_uris.get(kind):
            return face_uris[kind]
    return None


def normalize_card(card: dict[str, Any]) -> CardRecord | None:
    rarity = str(card.get("rarity", "")).lower()
    if rarity not in RARITIES:
        return None

    prices = card.get("prices") or {}
    return CardRecord(
        id=str(card.get("id", "")),
        oracle_id=str(card.get("oracle_id") or card.get("id", "")),
        name=str(card.get("name", "Carta senza nome")),
        set_code=str(card.get("set", "")).lower(),
        collector_number=str(card.get("collector_number", "")),
        rarity=rarity,
        type_line=str(card.get("type_line", "")),
        nonfoil_price=_to_price(prices.get("eur")),
        foil_price=_to_price(prices.get("eur_foil")),
        etched_price=_to_price(prices.get("eur_etched")),
        finishes=tuple(str(item) for item in card.get("finishes") or ()),
        booster=bool(card.get("booster", False)),
        variation=bool(card.get("variation", False)),
        full_art=bool(card.get("full_art", False)),
        border_color=str(card.get("border_color", "")),
        frame_effects=tuple(str(item) for item in card.get("frame_effects") or ()),
        promo_types=tuple(str(item) for item in card.get("promo_types") or ()),
        image_url=_card_image(card, "normal"),
        art_crop_url=_card_image(card, "art_crop"),
        scryfall_uri=card.get("scryfall_uri"),
    )


@st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
def fetch_all_sets() -> list[dict[str, Any]]:
    payload = scryfall_get(f"{API_BASE}/sets")
    sets: list[dict[str, Any]] = []
    for raw in payload.get("data") or []:
        item = SetInfo(
            code=str(raw.get("code", "")).lower(),
            name=str(raw.get("name", "Set senza nome")),
            set_type=str(raw.get("set_type", "unknown")),
            released_at=raw.get("released_at"),
            card_count=int(raw.get("card_count") or 0),
            digital=bool(raw.get("digital", False)),
            foil_only=bool(raw.get("foil_only", False)),
            nonfoil_only=bool(raw.get("nonfoil_only", False)),
            icon_svg_uri=raw.get("icon_svg_uri"),
            scryfall_uri=raw.get("scryfall_uri"),
            parent_set_code=raw.get("parent_set_code"),
        )
        sets.append(asdict(item))
    return sets


@st.cache_data(ttl=CACHE_TTL_SECONDS, show_spinner=False)
def fetch_set_cards(set_code: str) -> list[dict[str, Any]]:
    set_code = set_code.lower().strip()
    if not re.fullmatch(r"[a-z0-9]{1,8}", set_code):
        raise ScryfallError("Codice set non valido.")

    url: str | None = f"{API_BASE}/cards/search"
    params: dict[str, Any] | None = {
        "q": f"set:{set_code} game:paper",
        "unique": "prints",
        "order": "set",
        "include_extras": "false",
        "include_variations": "true",
    }
    cards: list[dict[str, Any]] = []

    while url:
        payload = scryfall_get(url, params=params)
        params = None
        cards.extend(payload.get("data") or [])
        next_page = payload.get("next_page") if payload.get("has_more") else None
        if next_page:
            _validate_scryfall_url(next_page)
        url = next_page

    return cards


def parse_set(raw: dict[str, Any]) -> SetInfo:
    return SetInfo(**raw)


def parse_cards(raw_cards: Iterable[dict[str, Any]]) -> list[CardRecord]:
    records: list[CardRecord] = []
    for raw in raw_cards:
        card = normalize_card(raw)
        if card:
            records.append(card)
    return records


def _collector_number_key(value: str) -> tuple[int, str]:
    match = re.match(r"(\d+)", value)
    return (int(match.group(1)) if match else 10**9, value)


def _representative_score(card: CardRecord) -> tuple[Any, ...]:
    return (
        card.is_special_treatment,
        card.variation,
        card.nonfoil_price is None,
        _collector_number_key(card.collector_number),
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


def _practical_card_value(value: float, realization_rate: float, sale_floor: float) -> float:
    return value * realization_rate if value >= sale_floor else 0.0


def _add_card(
    totals: list[float], value: float, realization_rate: float, sale_floor: float
) -> None:
    totals[0] += value
    totals[1] += _practical_card_value(value, realization_rate, sale_floor)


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
            totals[1] -= _practical_card_value(removed, realization_rate, sale_floor)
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
    extra_practical = _practical_card_value(extra_value_per_unit, realization_rate, sale_floor) * units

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
        _practical_card_value(value, realization_rate, sale_floor) for value in values
    ) + _practical_card_value(extra_value_per_unit, realization_rate, sale_floor)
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
    released = set_info.released_at or "0000-00-00"
    if released >= "2024-02-09":
        return "play"
    if released >= "2020-09-25":
        return "set"
    return "draft"


def product_options(set_info: SetInfo, has_booster_cards: bool) -> list[str]:
    standalone_booster_types = {
        "core",
        "expansion",
        "masters",
        "eternal",
        "draft_innovation",
        "funny",
    }
    if (
        not has_booster_cards
        or set_info.parent_set_code is not None
        or set_info.set_type not in standalone_booster_types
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


def format_eur(value: float) -> str:
    return f"{value:,.2f} €".replace(",", "X").replace(".", ",").replace("X", ".")


def _set_label(item: SetInfo) -> str:
    year = (item.released_at or "????")[:4]
    type_label = SET_TYPE_LABELS.get(item.set_type, item.set_type.replace("_", " ").title())
    return f"{item.name} · {item.code.upper()} · {year} · {type_label}"


def _card_choice_label(card: CardRecord) -> str:
    nonfoil = format_eur(card.nonfoil_price) if card.nonfoil_price is not None else "n/d"
    foil = format_eur(card.foil_price) if card.foil_price is not None else "n/d"
    return f"{card.name} · #{card.collector_number} · non foil {nonfoil} · foil {foil}"


def render_set_preview(set_info: SetInfo, cards: list[CardRecord], related_sets: list[SetInfo]) -> None:
    icon_col, info_col, art_col = st.columns([1, 4, 2])
    with icon_col:
        if set_info.icon_svg_uri:
            st.image(set_info.icon_svg_uri, width=86)
    with info_col:
        st.subheader(set_info.name)
        type_label = SET_TYPE_LABELS.get(set_info.set_type, set_info.set_type)
        st.write(
            f"**{set_info.code.upper()}** · {type_label} · "
            f"{set_info.released_at or 'data non disponibile'} · {set_info.card_count} stampe"
        )
        if set_info.scryfall_uri:
            st.markdown(f"[Apri il set su Scryfall]({set_info.scryfall_uri})")
        if related_sets:
            names = ", ".join(f"{item.name} ({item.code.upper()})" for item in related_sets[:5])
            st.caption(f"Set collegati rilevati: {names}. Non sono inclusi automaticamente senza probabilità ufficiali.")
    with art_col:
        preview = max(
            (card for card in cards if card.art_crop_url),
            key=lambda card: max(card.nonfoil_price or 0.0, card.foil_price or 0.0),
            default=None,
        )
        if preview and preview.art_crop_url:
            st.image(preview.art_crop_url, caption="Anteprima carte del set", width="stretch")
        else:
            st.caption("Nessuna anteprima disponibile.")
    st.caption("Scryfall non fornisce l’immagine ufficiale della confezione: l’immagine mostrata è un’anteprima del set.")


def render_result(result: EvaluationResult, cards: list[CardRecord]) -> None:
    style = result.verdict_style if result.verdict_style in {"good", "warn", "bad", "info"} else "info"
    st.markdown(
        f'<div class="mvc-verdict mvc-{style}"><h3>{result.verdict}</h3>'
        f"<p>{result.verdict_detail}</p></div>",
        unsafe_allow_html=True,
    )

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Prezzo pagato", format_eur(result.purchase_price))
    m2.metric("Valore medio di mercato", format_eur(result.gross_mean))
    m3.metric(
        "Valore pratico atteso",
        format_eur(result.practical_mean),
        delta=format_eur(result.edge),
        delta_color="normal",
    )
    m4.metric("Probabilità di rientro", f"{result.chance_break_even:.1%}")

    st.caption(
        f"Affidabilità: **{result.confidence}** · Mediana pratica {format_eur(result.practical_median)} · "
        f"80% delle simulazioni tra {format_eur(result.p10_practical)} e {format_eur(result.p90_practical)} · "
        f"probabilità di recuperare almeno metà prezzo {result.chance_half_back:.1%}."
    )

    if len(result.practical_samples) > 1:
        left, right = st.columns([3, 2])
        with left:
            fig, ax = plt.subplots(figsize=(8, 3.5))
            ax.hist(result.practical_samples, bins=55, color="#5b8ff9", alpha=0.82)
            ax.axvline(result.purchase_price, color="#e74c3c", linewidth=2, label="Prezzo pagato")
            ax.axvline(result.practical_median, color="#2c3e50", linestyle="--", label="Mediana")
            ax.set_title("Distribuzione simulata del valore pratico")
            ax.set_xlabel("Euro")
            ax.set_ylabel("Simulazioni")
            ax.legend()
            ax.grid(axis="y", alpha=0.2)
            st.pyplot(fig, width="stretch")
            plt.close(fig)
        with right:
            st.write("**Come leggere il risultato**")
            st.write(
                "La media può essere alzata da poche chase card. La mediana descrive meglio una busta tipica; "
                "la probabilità di rientro confronta ogni simulazione con il prezzo pagato."
            )
            st.write(f"Rapporto valore pratico/prezzo: **{result.ratio:.2f}×**")

    with st.expander("Carte più preziose e copertura dei prezzi"):
        ranked = sorted(
            cards,
            key=lambda card: max(card.nonfoil_price or 0.0, card.foil_price or 0.0),
            reverse=True,
        )
        top = []
        seen: set[str] = set()
        for card in ranked:
            if card.oracle_id in seen:
                continue
            seen.add(card.oracle_id)
            top.append(card)
            if len(top) == 5:
                break

        columns = st.columns(max(1, len(top)))
        for column, card in zip(columns, top):
            with column:
                if card.image_url:
                    st.image(card.image_url, width="stretch")
                best = max(card.nonfoil_price or 0.0, card.foil_price or 0.0)
                st.caption(f"{card.name} · fino a {format_eur(best)}")
                if card.scryfall_uri:
                    st.markdown(f"[Scryfall]({card.scryfall_uri})")

        st.write(
            f"Copertura prezzi non foil: **{result.coverage_nonfoil:.1%}** · "
            f"foil: **{result.coverage_foil:.1%}**. I prezzi mancanti sono imputati con la mediana dello stesso pool "
            "e abbassano l’affidabilità."
        )

        stats_rows: list[dict[str, Any]] = []
        for rarity in RARITIES:
            rarity_cards = [card for card in cards if card.rarity == rarity]
            nonfoil = [card.nonfoil_price for card in rarity_cards if card.nonfoil_price is not None]
            foil = [card.foil_price for card in rarity_cards if card.foil_price is not None]
            stats_rows.append(
                {
                    "Rarità": RARITY_LABELS[rarity],
                    "Carte": len(rarity_cards),
                    "Media non foil": format_eur(statistics.fmean(nonfoil)) if nonfoil else "n/d",
                    "Media foil": format_eur(statistics.fmean(foil)) if foil else "n/d",
                    "Massimo": format_eur(max(nonfoil + foil)) if nonfoil or foil else "n/d",
                }
            )
        st.dataframe(stats_rows, hide_index=True, width="stretch")

    with st.expander("Assunzioni usate in questo calcolo"):
        if result.components:
            component_text = ", ".join(
                f"{count}× {PRODUCT_LABELS[key].replace(' (stima sperimentale)', '')}"
                for key, count in result.components.items()
                if count > 0
            )
            st.write(f"Composizione per confezione: **{component_text}**.")
        for note in result.profile_notes:
            st.write(f"- {note}")
        st.write(
            "Il valore pratico esclude le carte sotto la soglia di vendita scelta e applica la percentuale di "
            "realizzo impostata. Accessori e valore da collezione del prodotto ancora sigillato non sono inclusi."
        )


def render_methodology() -> None:
    st.subheader("Che cosa misura davvero l’app")
    st.write(
        "L’app usa i prezzi EUR giornalieri delle singole stampe su Scryfall, costruisce i pool per rarità e "
        "finitura, quindi simula migliaia di aperture. Confronta il valore delle carte con il prezzo che inserisci."
    )
    st.write(
        "Il **valore di mercato** è la somma dei prezzi indicativi. Il **valore pratico** applica uno sconto per "
        "commissioni, spread e difficoltà di vendere le carte economiche. Il verdetto usa il secondo valore."
    )

    st.subheader("Limiti inevitabili")
    st.write(
        "Scryfall non possiede un catalogo dei prodotti sigillati e non pubblica prezzi sealed, pack art, SKU o "
        "probabilità degli slot. Draft, Set e Play usano profili generici; Collector usa sempre una stima a bassa "
        "affidabilità perché cambia per ogni espansione. Secret Lair richiede la selezione manuale delle carte del drop."
    )
    st.markdown(
        "Fonti: [Scryfall API](https://scryfall.com/docs/api), "
        "[Scryfall Card Objects](https://scryfall.com/docs/api/cards), "
        "[Play Booster](https://magic.wizards.com/en/news/making-magic/what-are-play-boosters), "
        "[guida prodotti Magic](https://magic.wizards.com/en/product-guide)."
    )


def render_catalog(sets: list[SetInfo]) -> None:
    st.subheader("Catalogo Scryfall")
    st.write("Tutti i set cartacei disponibili, inclusi Secret Lair, promo e prodotti a contenuto fisso.")
    rows = [
        {
            "Set": item.name,
            "Codice": item.code.upper(),
            "Data": item.released_at or "n/d",
            "Tipo": SET_TYPE_LABELS.get(item.set_type, item.set_type),
            "Carte": item.card_count,
        }
        for item in sets
    ]
    st.dataframe(rows, hide_index=True, width="stretch", height=560)


def main() -> None:
    st.set_page_config(page_title="Magic Value Calculator", page_icon="🃏", layout="wide")
    st.markdown(STATIC_CSS, unsafe_allow_html=True)
    st.markdown('<div class="mvc-kicker">MAGIC: THE GATHERING · EXPECTED VALUE</div>', unsafe_allow_html=True)
    st.title("🃏 Questa bustina vale il prezzo?")
    st.markdown(
        '<p class="mvc-subtitle">Scegli il set e il prodotto, inserisci il prezzo visto in negozio e confrontalo '
        "con il valore atteso delle carte e con il rischio reale di apertura.</p>",
        unsafe_allow_html=True,
    )

    try:
        raw_sets = fetch_all_sets()
    except ScryfallError as exc:
        st.error(str(exc))
        st.info("Ricarica la pagina per riprovare. Il catalogo viene conservato in cache per 24 ore.")
        return

    all_sets = [parse_set(raw) for raw in raw_sets]
    paper_sets = [item for item in all_sets if not item.digital and item.set_type not in {"token", "memorabilia", "minigame"}]
    set_type_priority = {
        "expansion": 9,
        "core": 8,
        "masters": 7,
        "draft_innovation": 6,
        "box": 5,
        "commander": 4,
        "masterpiece": 3,
        "promo": 2,
    }
    paper_sets.sort(
        key=lambda item: (
            item.released_at or "0000-00-00",
            set_type_priority.get(item.set_type, 1),
        ),
        reverse=True,
    )

    evaluate_tab, catalog_tab, method_tab = st.tabs(["Valuta un acquisto", "Catalogo set", "Metodo e limiti"])

    with catalog_tab:
        render_catalog(paper_sets)
    with method_tab:
        render_methodology()

    with evaluate_tab:
        st.subheader("1. Trova l’espansione")
        search_col, type_col, future_col = st.columns([4, 3, 2])
        with search_col:
            search_text = st.text_input(
                "Cerca per nome o codice",
                placeholder="Es. Final Fantasy, MH3, Secret Lair…",
            ).strip().lower()
        with type_col:
            available_types = sorted({item.set_type for item in paper_sets})
            selected_types = st.multiselect(
                "Tipi di set",
                options=available_types,
                default=[],
                format_func=lambda value: SET_TYPE_LABELS.get(value, value.replace("_", " ").title()),
                placeholder="Tutti i tipi",
            )
        with future_col:
            include_announced = st.checkbox("Includi set non ancora usciti", value=False)

        filtered_sets = paper_sets
        if not include_announced:
            today = date.today().isoformat()
            filtered_sets = [item for item in filtered_sets if not item.released_at or item.released_at <= today]
        if selected_types:
            filtered_sets = [item for item in filtered_sets if item.set_type in selected_types]
        if search_text:
            filtered_sets = [
                item
                for item in filtered_sets
                if search_text in item.name.lower() or search_text in item.code.lower()
            ]

        if not filtered_sets:
            st.warning("Nessun set corrisponde ai filtri.")
            return

        default_set_index = 0
        if not search_text and not selected_types:
            default_set_index = next(
                (
                    index
                    for index, item in enumerate(filtered_sets)
                    if item.set_type in {"expansion", "core", "masters", "draft_innovation"}
                    and not item.parent_set_code
                ),
                0,
            )

        selected_set = st.selectbox(
            "Espansione",
            options=filtered_sets,
            format_func=_set_label,
            index=default_set_index,
            help="Il menu è ricercabile: aprilo e inizia a digitare.",
        )

        try:
            with st.spinner("Carico carte e prezzi aggiornati da Scryfall…"):
                cards = parse_cards(fetch_set_cards(selected_set.code))
        except ScryfallError as exc:
            st.error(str(exc))
            return

        related_sets = [item for item in paper_sets if item.parent_set_code == selected_set.code]
        render_set_preview(selected_set, cards, related_sets)

        booster_cards = [card for card in cards if card.booster]
        has_booster_cards = bool(booster_cards)
        if not has_booster_cards:
            st.info(
                "Scryfall non marca stampe di questo set come disponibili in booster. Puoi comunque valutare un "
                "prodotto a contenuto fisso selezionando le carte garantite."
            )

        st.divider()
        st.subheader("2. Descrivi quello che hai trovato")
        options = product_options(selected_set, has_booster_cards)
        if options == ["fixed"] and has_booster_cards:
            st.info(
                "Queste stampe possono comparire dentro prodotti di un set principale, ma non costituiscono un "
                "booster autonomo modellabile. Per evitare una stima inventata è disponibile solo il contenuto fisso."
            )
        product_key = st.selectbox(
            "Tipo di prodotto",
            options=options,
            format_func=lambda key: PRODUCT_LABELS[key],
        )
        era = product_era(selected_set)

        if product_key in PROFILE_NOTES:
            st.caption(PROFILE_NOTES[product_key])
        elif product_key in {"bundle", "gift_bundle", "prerelease", "draft_night"}:
            st.caption(
                "La composizione è un preset comune e può variare per set. Controlla il retro della confezione e, "
                "se necessario, usa il prodotto personalizzato."
            )

        fixed_selection: list[CardRecord] = []
        fixed_finish = "nonfoil"
        if product_key == "fixed":
            unique_prints = sorted(cards, key=lambda card: (card.name, _collector_number_key(card.collector_number)))
            choice_map = {_card_choice_label(card): card for card in unique_prints}
            default_labels = list(choice_map) if len(choice_map) <= 20 else []
            selected_labels = st.multiselect(
                "Carte garantite nella confezione",
                options=list(choice_map),
                default=default_labels,
                placeholder="Cerca e seleziona ogni carta del prodotto…",
                help="Per Secret Lair seleziona solo le stampe comprese nello specifico drop.",
            )
            fixed_selection = [choice_map[label] for label in selected_labels]
            fixed_finish = st.radio(
                "Finitura del prodotto",
                options=["nonfoil", "foil"],
                format_func=lambda value: "Non foil" if value == "nonfoil" else "Foil",
                horizontal=True,
            )

        with st.form("purchase_form"):
            price_col, units_col, extra_col = st.columns(3)
            with price_col:
                purchase_price = st.number_input(
                    "Prezzo per confezione (€)", min_value=0.01, value=5.00, step=0.50
                )
            with units_col:
                units = st.number_input("Numero di confezioni", min_value=1, max_value=100, value=1, step=1)
            with extra_col:
                extra_value = st.number_input(
                    "Valore extra garantito (€)",
                    min_value=0.0,
                    value=0.0,
                    step=0.50,
                    help="Promo o altri contenuti con un valore verificabile. Non inserire dadi o box se non pensi di venderli.",
                )

            components = default_components(product_key, era)
            if product_key == "custom":
                st.write("**Booster contenuti in ogni confezione**")
                c1, c2, c3, c4 = st.columns(4)
                with c1:
                    play_count = st.number_input("Play", 0, 100, 0, 1)
                with c2:
                    draft_count = st.number_input("Draft", 0, 100, 0, 1)
                with c3:
                    set_count = st.number_input("Set", 0, 100, 0, 1)
                with c4:
                    collector_count = st.number_input("Collector", 0, 100, 0, 1)
                components = {
                    key: count
                    for key, count in {
                        "play": int(play_count),
                        "draft": int(draft_count),
                        "set": int(set_count),
                        "collector": int(collector_count),
                    }.items()
                    if count > 0
                }

            with st.expander("Impostazioni del valore pratico"):
                setting_col1, setting_col2 = st.columns(2)
                with setting_col1:
                    realization_percentage = st.slider(
                        "Percentuale del prezzo che riesci davvero a realizzare",
                        min_value=40,
                        max_value=100,
                        value=75,
                        step=5,
                        help="Tiene conto di spread, commissioni, spedizione e trattativa.",
                    )
                with setting_col2:
                    sale_floor = st.number_input(
                        "Ignora come rivendibili le carte sotto (€)",
                        min_value=0.0,
                        value=1.0,
                        step=0.25,
                        help="Le carte bulk hanno un prezzo teorico ma spesso non sono economicamente vendibili da sole.",
                    )

            submitted = st.form_submit_button("Calcola se conviene", width="stretch", type="primary")

        fixed_ids = tuple(sorted(card.id for card in fixed_selection))
        input_signature = (
            selected_set.code,
            product_key,
            tuple(sorted(components.items())),
            int(units),
            round(float(purchase_price), 4),
            round(float(extra_value), 4),
            int(realization_percentage),
            round(float(sale_floor), 4),
            fixed_finish,
            fixed_ids,
        )

        if submitted:
            total_random_boosters = sum(components.values()) * int(units)
            if product_key == "fixed" and not fixed_selection:
                st.warning("Seleziona almeno una carta garantita nel prodotto.")
            elif product_key == "custom" and not components:
                st.warning("Inserisci almeno un booster nel prodotto personalizzato.")
            elif total_random_boosters > 200:
                st.warning(
                    "Per mantenere il calcolo reattivo puoi simulare al massimo 200 booster complessivi per volta."
                )
            else:
                with st.spinner("Simulo le aperture e valuto il rischio…"):
                    if product_key == "fixed":
                        result = evaluate_fixed_product(
                            set_info=selected_set,
                            selected_cards=fixed_selection,
                            finish=fixed_finish,
                            units=int(units),
                            purchase_price=float(purchase_price),
                            extra_value_per_unit=float(extra_value),
                            realization_rate=realization_percentage / 100,
                            sale_floor=float(sale_floor),
                        )
                    else:
                        pools = build_price_pools(booster_cards)
                        profile_uncertainty_note = None
                        if selected_set.set_type == "draft_innovation":
                            profile_uncertainty_note = (
                                "Questo set usa una struttura di draft speciale che il profilo generico non può ricostruire."
                            )
                        elif any(item.set_type == "masterpiece" for item in related_sets):
                            profile_uncertainty_note = (
                                "È presente una bonus sheet collegata, ma Scryfall non espone le probabilità necessarie "
                                "per inserirla nel profilo."
                            )
                        result = evaluate_simulation(
                            set_info=selected_set,
                            product_key=product_key,
                            components=components,
                            units=int(units),
                            purchase_price=float(purchase_price),
                            extra_value_per_unit=float(extra_value),
                            realization_rate=realization_percentage / 100,
                            sale_floor=float(sale_floor),
                            pools=pools,
                            profile_uncertainty_note=profile_uncertainty_note,
                        )
                st.session_state["last_evaluation"] = result
                st.session_state["last_evaluation_signature"] = input_signature

        result = st.session_state.get("last_evaluation")
        if (
            isinstance(result, EvaluationResult)
            and result.set_code == selected_set.code
            and result.product_key == product_key
            and st.session_state.get("last_evaluation_signature") == input_signature
        ):
            st.divider()
            st.subheader("3. Verdetto")
            render_result(result, booster_cards if result.product_key != "fixed" else fixed_selection)


if __name__ == "__main__":
    main()
