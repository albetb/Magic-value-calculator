# -*- coding: utf-8 -*-
import time
import streamlit as st
import matplotlib.pyplot as plt
import urllib.parse
import requests

CARD_TOOLTIP_CSS = """
<style>
.card-tip { position: relative; display: inline-block; }
.card-tip .tip-img {
    display: none; position: absolute; z-index: 9999;
    top: -300px; left: calc(100% + 8px);
    background: #111; border: 1px solid #555; border-radius: 10px;
    padding: 4px; box-shadow: 0 4px 20px rgba(0,0,0,0.6); pointer-events: none;
}
.card-tip:hover .tip-img { display: block; }
.card-tip .tip-img img { width: 300px; max-width: 300px; min-width: 300px; height: auto; border-radius: 8px; display: block; }
</style>
"""

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "MagicValueCalculator/1.0"})

def scryfall_get(url: str) -> dict:
    resp = SESSION.get(url, timeout=15)
    resp.raise_for_status()
    time.sleep(0.1)  # respect Scryfall rate limit
    return resp.json()


def card_link_html(name: str, expansion: str) -> str:
    enc = urllib.parse.quote(name)
    img_url  = f"https://api.scryfall.com/cards/named?format=image&version=large&exact={enc}&set={expansion}"
    card_url = f"https://scryfall.com/search?q=%21%22{enc}%22+set%3A{expansion}"
    return (
        f'<span class="card-tip">'
        f'<a href="{card_url}" target="_blank">{name}</a>'
        f'<span class="tip-img"><img src="{img_url}" /></span>'
        f'</span>'
    )


def avg(lst: list) -> float:
    return round(sum(lst) / len(lst), 2)


@st.cache_data(ttl=3600)
def fetch_all_sets() -> list[tuple[str, str, str]]:
    """Returns list of (display_label, code, set_type) for all sets, newest first."""
    data = scryfall_get("https://api.scryfall.com/sets").get("data", [])
    return [
        (f"{s['name']} ({s['code'].upper()})", s["code"], s["set_type"])
        for s in data
    ]


@st.cache_data(ttl=3600)
def fetch_expansion_codes() -> list[str]:
    data = scryfall_get("https://api.scryfall.com/sets").get("data", [])
    return [s["code"] for s in data if s["set_type"] == "expansion"]


def mean_cost_for_pack(cost_dict: dict, count_dict: dict, verbose: bool = True) -> float:
    num_draft = {"Common": 10, "Uncommon": 3, "Rare": 0.88, "Mythic": 0.12}
    num_set   = {"Common": 6.13, "Uncommon": 3.28, "Rare": 1.39, "Mythic": 0.19}
    box_draft, box_set = 36, 30

    total_cost_draft = total_cost_set = 0.0

    for key in cost_dict:
        if count_dict[key] > 0:
            mean_cost = round(cost_dict[key] / count_dict[key], 2)
            if key == "Rare" and count_dict["Mythic"] == 0:
                total_cost_draft += mean_cost * (num_draft[key] + num_draft["Mythic"])
                total_cost_set   += mean_cost * (num_set[key]   + num_set["Mythic"])
                break
            else:
                total_cost_draft += mean_cost * num_draft[key]
                total_cost_set   += mean_cost * num_set[key]

    if verbose:
        st.write(f"**Pacchetto draft:** {round(total_cost_draft, 2)}€ — box: {round(total_cost_draft * box_draft, 2)}€")
        st.write(f"**Pacchetto set:**   {round(total_cost_set,   2)}€ — box: {round(total_cost_set   * box_set,   2)}€")

    return round(total_cost_draft, 2)


def magic_cost_scraper(expansion: str, verbose: bool = True) -> float | None:
    expansion = expansion.lower().strip()

    land_card, unfound_card = 0, []
    cost_dict:          dict[str, float] = {"Common": 0.0, "Uncommon": 0.0, "Rare": 0.0, "Mythic": 0.0}
    count_dict:         dict[str, int]   = {"Common": 0,   "Uncommon": 0,   "Rare": 0,   "Mythic": 0}
    max_cost_dict:      dict[str, float] = {"Common": 0.0, "Uncommon": 0.0, "Rare": 0.0, "Mythic": 0.0}
    max_cost_name_dict: dict[str, str]   = {"Common": "",  "Uncommon": "",  "Rare": "",  "Mythic": ""}

    try:
        set_info = scryfall_get(f"https://api.scryfall.com/sets/{expansion}")
        if set_info.get("object") == "error":
            if verbose:
                st.error(f"Impossibile trovare un set dalla sigla **{expansion}**.")
            return None
        set_name     = set_info["name"]
        has_boosters = set_info.get("booster", False)
    except Exception as e:
        if verbose:
            st.error(f"Errore durante il caricamento del set **{expansion}**: {e}")
        return None

    # Paginate through all cards via API
    booster_filter = "+is:booster" if has_boosters else ""
    url: str | None = (
        f"https://api.scryfall.com/cards/search"
        f"?q=set:{expansion}{booster_filter}&unique=cards&order=set"
    )
    while url:
        try:
            page = scryfall_get(url)
        except Exception as e:
            if verbose:
                st.error(f"Errore durante il caricamento delle carte: {e}")
            return None

        for card in page.get("data", []):
            type_line = card.get("type_line", "")
            if "Basic" in type_line and "Land" in type_line:
                land_card += 1
                continue

            rarity = card["rarity"].capitalize()  # "mythic" → "Mythic", etc.
            if rarity not in cost_dict:
                continue

            price_str = card.get("prices", {}).get("eur")
            if price_str is None:
                unfound_card.append(card["name"])
                continue

            card_name = card["name"]
            card_cost = float(price_str)
            cost_dict[rarity]  += card_cost
            count_dict[rarity] += 1
            if max_cost_dict[rarity] < card_cost:
                max_cost_dict[rarity]      = card_cost
                max_cost_name_dict[rarity] = card_name

        url = page.get("next_page") if page.get("has_more") else None

    card_number = sum(count_dict.values()) + land_card

    if verbose:
        ita = {"Common": "comuni", "Uncommon": "non comuni", "Rare": "rare", "Mythic": "rare mitiche"}
        st.subheader(f"{set_name} — {card_number} carte")
        rows = []
        for key in cost_dict:
            if count_dict[key] > 0:
                link = card_link_html(max_cost_name_dict[key], expansion)
                rows.append(
                    f"<li><b>{ita[key].capitalize()}</b> ({count_dict[key]}): "
                    f"media {round(cost_dict[key]/count_dict[key], 2)}€ · "
                    f"più costosa: {link} ({round(max_cost_dict[key], 2)}€)</li>"
                )
        st.markdown(CARD_TOOLTIP_CSS + "<ul>" + "".join(rows) + "</ul>", unsafe_allow_html=True)

    total_cost_draft = mean_cost_for_pack(cost_dict, count_dict, verbose)

    if verbose:
        if land_card:
            st.info(f"Escluse dal calcolo {land_card} terre base.")
        if unfound_card:
            last_char = "ae"[min(len(unfound_card) - 1, 1)]
            st.warning(
                f"Costo non trovato per {len(unfound_card)} cart{last_char}: "
                + ", ".join(c for c in unfound_card if c)
            )

    return total_cost_draft


def mean_value_exp() -> None:
    exp_codes = fetch_expansion_codes()
    try:
        exp_codes = exp_codes[: exp_codes.index("mrd") + 1]
    except ValueError:
        st.error("Impossibile trovare il confine Modern (MRD) nella lista espansioni.")
        return

    st.write(f"Trovate **{len(exp_codes)}** espansioni legali in Modern.")
    bar    = st.progress(0.0)
    status = st.empty()

    cost_list: list[float] = []
    used_codes: list[str]  = []

    for index, code in enumerate(exp_codes):
        bar.progress((index + 1) / len(exp_codes))
        status.write(f"Analisi set **{code.upper()}** ({index + 1}/{len(exp_codes)})…")
        cost = magic_cost_scraper(code, verbose=False)
        if isinstance(cost, float) and cost > 0:
            cost_list.append(cost)
            used_codes.append(code.upper())
        else:
            st.warning(f"Dati non disponibili per **{code.upper()}**, saltato.")

    status.empty()
    bar.empty()

    if not cost_list:
        st.error("Nessun dato da mostrare.")
        return

    xs = list(range(1, len(cost_list) + 1))
    fig, ax = plt.subplots(figsize=(26, 8))
    ax.bar(xs, cost_list)
    ax.set_title("Valore per booster pack per espansione", fontsize="xx-large")
    ax.set_xlabel("Espansione", fontsize="x-large")
    ax.set_ylabel("Euro €", fontsize="x-large")
    ax.set_xticks(xs)
    ax.set_xticklabels(used_codes)
    ax.set_xlim(0, len(cost_list) + 1)
    ax.set_ylim(0, max(cost_list) + 0.2)
    ax.grid(axis="y")
    mean = avg(cost_list)
    ax.axhline(y=mean, xmin=0, xmax=1, color="grey", linestyle="--", lw=2, label=f"Valore medio: {mean}€")
    ax.legend(fontsize="x-large")
    st.pyplot(fig)


# ── UI ────────────────────────────────────────────────────────────────────────
st.set_page_config(page_title="Magic Value Calculator", page_icon="🃏", layout="wide")
st.title("🃏 Magic Value Calculator")

tab1, tab2 = st.tabs(["Cerca un set", "Analisi espansioni Modern"])

with tab1:
    all_sets   = fetch_all_sets()
    set_types  = ["All sets"] + sorted({t for _, _, t in all_sets})

    col_type, col_set, col_btn = st.columns([2, 3, 1])
    with col_type:
        selected_type = st.selectbox("Tipo", set_types, label_visibility="collapsed")
    with col_set:
        if selected_type == "All sets":
            filtered = [(label, code) for label, code, _ in all_sets]
        else:
            filtered = [(label, code) for label, code, t in all_sets if t == selected_type]
        labels   = [label for label, _ in filtered]
        code_map = {label: code for label, code in filtered}
        selected = st.selectbox("Seleziona un set", labels, label_visibility="collapsed")
    with col_btn:
        search = st.button("Calcola valore", use_container_width=True)

    if search and selected:
        with st.spinner("Caricamento in corso…"):
            magic_cost_scraper(code_map[selected])

with tab2:
    st.markdown("Analizza tutti i set espansione legali in Modern e mostra un grafico comparativo. (~2 minuti)")
    if st.button("Avvia analisi completa", use_container_width=True):
        mean_value_exp()
