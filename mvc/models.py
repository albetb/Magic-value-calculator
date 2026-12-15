# -*- coding: utf-8 -*-
"""Dataclasses, constants and Italian labels shared across the app."""

from __future__ import annotations

from dataclasses import dataclass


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

# Set types that are sold as their own boosters. Anything else (Commander decks,
# bonus sheets, promos, Secret Lair) has no booster profile to reconstruct.
STANDALONE_BOOSTER_TYPES = frozenset(
    {"core", "expansion", "masters", "eternal", "draft_innovation", "funny"}
)

# Shown wherever booster membership had to be inferred instead of read from
# Scryfall's `booster` flag. Load-bearing: it is an assumption made for the user.
INFERRED_BOOSTER_NOTE = (
    "Scryfall non ha ancora marcato le carte di questo set come disponibili in busta. Le carte da busta sono "
    "state ricavate dalla numerazione: tutte le stampe normali del set principale, escluse varianti "
    "speciali, promo e carte da mazzi precostruiti."
)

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
