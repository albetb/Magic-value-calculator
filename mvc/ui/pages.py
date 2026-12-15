# -*- coding: utf-8 -*-
"""The three tabs: boosters and boxes, Secret Lair, and the methodology.

Each evaluating tab stashes its result in ``st.session_state`` under its own
key, alongside an ``input_signature`` tuple of every input, and only renders it
while the signature still matches — this is what prevents a stale verdict from
being shown against edited inputs. Any new input that affects the math must
join that tuple.

Every widget carries an explicit ``key`` with a per-tab prefix (``b_`` for
boosters, ``sl_`` for Secret Lair): both tabs execute on every run, and two
widgets with the same label and no key would collide.
"""

from __future__ import annotations

from datetime import date

import streamlit as st

from ..evaluation import (
    default_components,
    evaluate_fixed_product,
    evaluate_simulation,
    product_era,
    product_options,
)
from ..models import PRODUCT_LABELS, STANDALONE_BOOSTER_TYPES, CardRecord, EvaluationResult, SetInfo
from ..pools import booster_prints_for, build_price_pools
from ..scryfall import ScryfallError, fetch_set_cards, parse_cards
from .components import render_result, render_set_line
from .formatting import card_choice_label, set_label, sort_prints_for_selection

MAX_SIMULATED_BOOSTERS = 200
SECRET_LAIR_CODE = "sld"
# Set types that sell fixed, known card lists rather than random boosters.
FIXED_PRODUCT_TYPES = frozenset(
    {"box", "promo", "arsenal", "from_the_vault", "spellbook", "premium_deck", "duel_deck", "treasure_chest"}
)


# --------------------------------------------------------------------------
# Shared
# --------------------------------------------------------------------------
def _released(item: SetInfo) -> bool:
    return not item.released_at or item.released_at <= date.today().isoformat()


def _load_cards(set_info: SetInfo) -> list[CardRecord] | None:
    try:
        with st.spinner("Carico carte e prezzi aggiornati da Scryfall…"):
            return parse_cards(fetch_set_cards(set_info.code))
    except ScryfallError as exc:
        st.error(str(exc))
        return None


def _practical_settings(prefix: str) -> tuple[int, float]:
    realization_percentage = st.slider(
        "Quanto del prezzo di mercato riesci davvero a incassare (%)",
        min_value=40,
        max_value=100,
        value=75,
        step=5,
        help="Tiene conto di spread, commissioni, spedizione e trattativa.",
        key=f"{prefix}realization",
    )
    sale_floor = st.number_input(
        "Non contare le carte che valgono meno di (€)",
        min_value=0.0,
        value=1.0,
        step=0.25,
        help="Le carte bulk hanno un prezzo teorico ma spesso non sono economicamente vendibili da sole.",
        key=f"{prefix}sale_floor",
    )
    return int(realization_percentage), float(sale_floor)


def _show_if_current(state_key: str, signature: tuple, cards: list[CardRecord], notes: tuple[str, ...]) -> None:
    result = st.session_state.get(state_key)
    if isinstance(result, EvaluationResult) and st.session_state.get(f"{state_key}_signature") == signature:
        render_result(result, cards, notes)


# --------------------------------------------------------------------------
# Boosters and boxes
# --------------------------------------------------------------------------
def booster_sets(paper_sets: list[SetInfo]) -> list[SetInfo]:
    """The sets that are sold as their own boosters and are already out."""
    return [
        item
        for item in paper_sets
        if item.set_type in STANDALONE_BOOSTER_TYPES and not item.parent_set_code and _released(item)
    ]


def _custom_components() -> dict[str, int]:
    st.markdown("**Buste contenute in ogni confezione**")
    columns = st.columns(4)
    counts = {}
    for column, key in zip(columns, ("play", "draft", "set", "collector")):
        with column:
            counts[key] = int(st.number_input(key.title(), 0, 100, 0, 1, key=f"b_custom_{key}"))
    return {key: count for key, count in counts.items() if count > 0}


def render_booster_tab(paper_sets: list[SetInfo]) -> None:
    sets = booster_sets(paper_sets)
    if not sets:
        st.warning("Nessun set disponibile.")
        return

    selected_set = st.selectbox(
        "Set",
        options=sets,
        format_func=set_label,
        help="Il menu è ricercabile: aprilo e scrivi il nome o il codice del set.",
        key="b_set",
    )
    cards = _load_cards(selected_set)
    if cards is None:
        return

    booster_cards, inferred = booster_prints_for(selected_set.set_type, selected_set.parent_set_code, cards)
    render_set_line(selected_set, len(booster_cards), inferred)
    if not booster_cards:
        st.warning(
            "Scryfall non permette ancora di ricostruire le buste di questo set: mancano le carte o la loro "
            "numerazione. Riprova tra qualche giorno."
        )
        return

    options = [key for key in product_options(selected_set, True) if key != "fixed"]
    era = product_era(selected_set)

    product_col, price_col, units_col = st.columns([2, 1, 1])
    with product_col:
        product_key = st.selectbox(
            "Prodotto", options=options, format_func=lambda key: PRODUCT_LABELS[key], key="b_product"
        )
    with price_col:
        purchase_price = float(
            st.number_input("Prezzo per confezione (€)", min_value=0.01, value=5.00, step=0.50, key="b_price")
        )
    with units_col:
        units = int(st.number_input("Quante confezioni", min_value=1, max_value=100, value=1, step=1, key="b_units"))

    components = _custom_components() if product_key == "custom" else default_components(product_key, era)

    with st.expander("Impostazioni avanzate"):
        realization_percentage, sale_floor = _practical_settings("b_")
        extra_value = float(
            st.number_input(
                "Valore extra garantito per confezione (€)",
                min_value=0.0,
                value=0.0,
                step=0.50,
                help="Promo o altri contenuti con un valore verificabile. Non inserire dadi o box se non pensi di venderli.",
                key="b_extra",
            )
        )

    submitted = st.button("Calcola se conviene", type="primary", width="stretch", key="b_submit")

    signature = (
        selected_set.code,
        product_key,
        tuple(sorted(components.items())),
        units,
        round(purchase_price, 4),
        round(extra_value, 4),
        realization_percentage,
        round(sale_floor, 4),
        inferred,
    )

    related_sets = [item for item in paper_sets if item.parent_set_code == selected_set.code]
    notes: tuple[str, ...] = ()
    if related_sets:
        names = ", ".join(f"{item.name} ({item.code.upper()})" for item in related_sets[:5])
        notes = (f"Set collegati non inclusi, perché Scryfall non ne pubblica le probabilità: {names}.",)

    if submitted:
        total_boosters = sum(components.values()) * units
        if not components:
            st.warning("Inserisci almeno una busta nel prodotto personalizzato.")
        elif total_boosters > MAX_SIMULATED_BOOSTERS:
            st.warning("Per mantenere il calcolo veloce puoi simulare al massimo 200 buste per volta.")
        else:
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
            with st.spinner("Simulo le aperture…"):
                result = evaluate_simulation(
                    set_info=selected_set,
                    product_key=product_key,
                    components=components,
                    units=units,
                    purchase_price=purchase_price,
                    extra_value_per_unit=extra_value,
                    realization_rate=realization_percentage / 100,
                    sale_floor=sale_floor,
                    pools=build_price_pools(booster_cards),
                    profile_uncertainty_note=profile_uncertainty_note,
                    booster_inferred=inferred,
                )
            st.session_state["b_result"] = result
            st.session_state["b_result_signature"] = signature

    _show_if_current("b_result", signature, booster_cards, notes)


# --------------------------------------------------------------------------
# Secret Lair and other fixed products
# --------------------------------------------------------------------------
def fixed_product_sets(paper_sets: list[SetInfo]) -> list[SetInfo]:
    """Secret Lair first, then every other fixed-content product, newest first."""
    candidates = [item for item in paper_sets if item.set_type in FIXED_PRODUCT_TYPES and _released(item)]
    return sorted(candidates, key=lambda item: item.code != SECRET_LAIR_CODE)


def render_secret_lair_tab(paper_sets: list[SetInfo]) -> None:
    st.markdown(
        "Per i prodotti con carte già note: scegli il set, seleziona le carte incluse e confronta il loro "
        "valore con il prezzo."
    )
    sets = fixed_product_sets(paper_sets)
    if not sets:
        st.warning("Nessun set disponibile.")
        return

    # Nothing is fetched until a set is chosen: Secret Lair alone is thousands
    # of prints, and this tab runs on every page load.
    selected_set = st.selectbox(
        "Set",
        options=sets,
        index=None,
        format_func=set_label,
        placeholder="Scegli un set (es. Secret Lair Drop · SLD)…",
        key="sl_set",
    )
    if selected_set is None:
        return
    cards = _load_cards(selected_set)
    if cards is None:
        return

    choice_map = {card_choice_label(card): card for card in sort_prints_for_selection(cards)}
    selected_labels = st.multiselect(
        "Carte nel prodotto",
        options=list(choice_map),
        placeholder="Scrivi il nome di ogni carta del drop…",
        help="Seleziona solo le stampe comprese nello specifico drop.",
        key="sl_cards",
    )
    selection = [choice_map[label] for label in selected_labels]

    finish_col, price_col, units_col = st.columns([2, 1, 1])
    with finish_col:
        finish = st.radio(
            "Finitura",
            options=["nonfoil", "foil"],
            format_func=lambda value: "Non foil" if value == "nonfoil" else "Foil",
            horizontal=True,
            key="sl_finish",
        )
    with price_col:
        purchase_price = float(
            st.number_input("Prezzo per confezione (€)", min_value=0.01, value=30.00, step=1.0, key="sl_price")
        )
    with units_col:
        units = int(st.number_input("Quante confezioni", min_value=1, max_value=100, value=1, step=1, key="sl_units"))

    with st.expander("Impostazioni avanzate"):
        realization_percentage, sale_floor = _practical_settings("sl_")

    submitted = st.button("Calcola se conviene", type="primary", width="stretch", key="sl_submit")

    signature = (
        selected_set.code,
        tuple(sorted(card.id for card in selection)),
        finish,
        units,
        round(purchase_price, 4),
        realization_percentage,
        round(sale_floor, 4),
    )

    if submitted:
        if not selection:
            st.warning("Seleziona almeno una carta del prodotto.")
        else:
            st.session_state["sl_result"] = evaluate_fixed_product(
                set_info=selected_set,
                selected_cards=selection,
                finish=finish,
                units=units,
                purchase_price=purchase_price,
                extra_value_per_unit=0.0,
                realization_rate=realization_percentage / 100,
                sale_floor=sale_floor,
            )
            st.session_state["sl_result_signature"] = signature

    _show_if_current("sl_result", signature, selection, ())


# --------------------------------------------------------------------------
# Methodology
# --------------------------------------------------------------------------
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
        "affidabilità perché cambia per ogni espansione. Per i set più recenti Scryfall a volte non indica quali "
        "carte escono in busta: in quel caso l’app le ricava dalla numerazione del set e lo segnala. I Secret Lair "
        "richiedono la selezione manuale delle carte del drop."
    )
    st.markdown(
        "Fonti: [Scryfall API](https://scryfall.com/docs/api), "
        "[Scryfall Card Objects](https://scryfall.com/docs/api/cards), "
        "[Play Booster](https://magic.wizards.com/en/news/making-magic/what-are-play-boosters), "
        "[guida prodotti Magic](https://magic.wizards.com/en/product-guide)."
    )
