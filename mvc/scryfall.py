# -*- coding: utf-8 -*-
"""Scryfall JSON API client, fetching and parsing.

Every request goes through :func:`scryfall_get`, which holds a global lock and
enforces Scryfall's per-endpoint rate limits. Route new requests through it
rather than calling ``requests`` directly.
"""

from __future__ import annotations

import math
import re
import threading
import time
from dataclasses import asdict
from typing import Any, Iterable
from urllib.parse import urlparse

import requests
import streamlit as st

from .models import API_BASE, APP_VERSION, CACHE_TTL_SECONDS, RARITIES, CardRecord, SetInfo


class ScryfallError(RuntimeError):
    """A user-safe Scryfall API error."""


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
