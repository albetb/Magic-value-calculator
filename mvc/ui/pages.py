# -*- coding: utf-8 -*-
"""The three tabs: evaluate a purchase, the set catalog, and the methodology.

Results are stashed in ``st.session_state["last_evaluation"]`` alongside an
``input_signature`` tuple of every input, and only render while the signature
still matches — this is what prevents a stale verdict from being shown against
edited inputs. Any new input that affects the math must join that tuple.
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
from ..models import PRODUCT_LABELS, PROFILE_NOTES, SET_TYPE_LABELS, CardRecord, EvaluationResult, SetInfo
from ..pools import build_price_pools
from ..scryfall import ScryfallError, fetch_set_cards, parse_cards
from .components import (
    render_product_panel,
    render_result,
    render_set_preview,
    render_step_flow,
    section_header,
)
from .formatting import card_choice_label, set_label, sort_prints_for_selection

MAX_SIMULATED_BOOSTERS = 200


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


def _select_set(paper_sets: list[SetInfo]) -> SetInfo | None:
    """Step 1: search, filter and pick the expansion."""
    section_header("1", "Trova l’espansione")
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
        return None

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

    return st.selectbox(
        "Espansione",
        options=filtered_sets,
        format_func=set_label,
        index=default_set_index,
        help="Il menu è ricercabile: aprilo e inizia a digitare.",
    )


def render_evaluate_tab(paper_sets: list[SetInfo]) -> None:
    render_step_flow()
    selected_set = _select_set(paper_sets)
    if selected_set is None:
        return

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

    section_header("2", "Descrivi quello che hai trovato")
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

    # The profile note is a load-bearing disclosure, not decoration: it says what
    # the model is assuming on the user's behalf. It gets a panel, not a whisper.
    note = PROFILE_NOTES.get(product_key)
    if note is None and product_key in {"bundle", "gift_bundle", "prerelease", "draft_night"}:
        note = (
            "La composizione è un preset comune e può variare per set. Controlla il retro della confezione e, "
            "se necessario, usa il prodotto personalizzato."
        )
    render_product_panel(PRODUCT_LABELS[product_key], note)

    fixed_selection: list[CardRecord] = []
    fixed_finish = "nonfoil"
    if product_key == "fixed":
        choice_map = {card_choice_label(card): card for card in sort_prints_for_selection(cards)}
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
        elif total_random_boosters > MAX_SIMULATED_BOOSTERS:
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
        section_header("3", "Verdetto")
        render_result(result, booster_cards if result.product_key != "fixed" else fixed_selection)
