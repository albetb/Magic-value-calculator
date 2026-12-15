# -*- coding: utf-8 -*-
"""Streamlit entrypoint. Run with: python -m streamlit run app.py

The application itself lives in the `mvc` package; this module only wires the
page together. See mvc/__init__.py for the layering.
"""

from __future__ import annotations

import streamlit as st

from mvc.scryfall import ScryfallError, fetch_all_sets, parse_set
from mvc.models import SetInfo
from mvc.ui.components import render_hero, render_top_bar
from mvc.ui.pages import render_booster_tab, render_methodology, render_secret_lair_tab
from mvc.ui.theme import STATIC_CSS

# Sets a user is most likely to be shopping for come first when two share a
# release date.
SET_TYPE_PRIORITY = {
    "expansion": 9,
    "core": 8,
    "masters": 7,
    "draft_innovation": 6,
    "box": 5,
    "commander": 4,
    "masterpiece": 3,
    "promo": 2,
}


def paper_sets_newest_first(all_sets: list[SetInfo]) -> list[SetInfo]:
    paper_sets = [
        item
        for item in all_sets
        if not item.digital and item.set_type not in {"token", "memorabilia", "minigame"}
    ]
    paper_sets.sort(
        key=lambda item: (
            item.released_at or "0000-00-00",
            SET_TYPE_PRIORITY.get(item.set_type, 1),
        ),
        reverse=True,
    )
    return paper_sets


def main() -> None:
    st.set_page_config(page_title="Magic Value Calculator", page_icon="🃏", layout="wide")
    st.markdown(STATIC_CSS, unsafe_allow_html=True)
    render_top_bar()
    render_hero()

    try:
        raw_sets = fetch_all_sets()
    except ScryfallError as exc:
        st.error(str(exc))
        st.info("Ricarica la pagina per riprovare. Il catalogo viene conservato in cache per 24 ore.")
        return

    paper_sets = paper_sets_newest_first([parse_set(raw) for raw in raw_sets])

    booster_tab, secret_lair_tab, method_tab = st.tabs(["Buste e box", "Secret Lair", "Come funziona"])
    with booster_tab:
        render_booster_tab(paper_sets)
    with secret_lair_tab:
        render_secret_lair_tab(paper_sets)
    with method_tab:
        render_methodology()


if __name__ == "__main__":
    main()
