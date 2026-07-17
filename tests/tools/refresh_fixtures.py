# -*- coding: utf-8 -*-
"""Regenerate the test fixtures from the live Scryfall API.

    python tests/tools/refresh_fixtures.py

The tests are hermetic: they never touch the network, so the fixtures are the
only thing that can go stale. Refresh them when the Scryfall card schema
changes — not to chase price movements, which are expected to drift and are
exactly why the golden snapshot is regenerated alongside them.

Cards are slimmed to the fields `normalize_card()` actually reads, which takes
the Bloomburrow dump from ~1.9 MB to something reasonable to commit.
"""

from __future__ import annotations

import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))

from mvc.scryfall import fetch_all_sets, fetch_set_cards  # noqa: E402

FIXTURES = pathlib.Path(__file__).resolve().parents[1] / "fixtures"
FIXTURE_SET_CODE = "blb"

# Exactly what normalize_card() looks at, and nothing else.
CARD_FIELDS = {
    "id", "oracle_id", "name", "set", "collector_number", "rarity", "type_line",
    "finishes", "booster", "variation", "full_art", "border_color",
    "frame_effects", "promo_types", "scryfall_uri",
}
PRICE_FIELDS = {"eur", "eur_foil", "eur_etched"}
IMAGE_FIELDS = {"normal", "art_crop"}


def _slim_images(image_uris: dict | None) -> dict | None:
    if not image_uris:
        return None
    return {k: v for k, v in image_uris.items() if k in IMAGE_FIELDS} or None


def slim_card(card: dict) -> dict:
    out = {key: value for key, value in card.items() if key in CARD_FIELDS}
    prices = card.get("prices") or {}
    out["prices"] = {k: v for k, v in prices.items() if k in PRICE_FIELDS}
    images = _slim_images(card.get("image_uris"))
    if images:
        out["image_uris"] = images
    faces = []
    for face in card.get("card_faces") or []:
        face_images = _slim_images(face.get("image_uris"))
        faces.append({"image_uris": face_images} if face_images else {})
    if any(faces):
        out["card_faces"] = faces
    return out


def write(name: str, payload: object) -> None:
    path = FIXTURES / name
    path.parent.mkdir(parents=True, exist_ok=True)
    # Stable, diffable, and small.
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=1, sort_keys=True),
        encoding="utf-8",
        newline="\n",
    )
    print(f"  {name:20s} {path.stat().st_size / 1024:8.1f} KB")


def main() -> None:
    print("Fetching from Scryfall…")
    # fetch_all_sets() already returns the SetInfo shape, so this fixture is
    # literally that function's return value.
    sets = fetch_all_sets()
    cards = [slim_card(card) for card in fetch_set_cards(FIXTURE_SET_CODE)]
    print(f"  {len(sets)} sets, {len(cards)} {FIXTURE_SET_CODE.upper()} prints")

    write("sets.json", sets)
    write(f"{FIXTURE_SET_CODE}_cards.json", cards)
    print("\nNow regenerate the golden snapshot:")
    print("  python tests/tools/refresh_golden.py")


if __name__ == "__main__":
    main()
