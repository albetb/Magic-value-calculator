// Magic Value Calculator: page logic. The model lives in model.js, the
// Scryfall client in scryfall.js; this file only wires inputs to them and
// renders results.
//
// Everything that comes from Scryfall is external input: text goes through
// esc() or textContent, image and link URLs through safeUrl(), which refuses
// anything that is not https on a Scryfall host.

import * as m from "./model.js";
import { ScryfallError, fetchAllSets, fetchSetCards } from "./scryfall.js";

const $ = (id) => document.getElementById(id);
const MAX_SIMULATED_BOOSTERS = 200;
const SECRET_LAIR_CODE = "sld";
const FIXED_PRODUCT_TYPES = new Set(["box", "promo", "arsenal", "from_the_vault", "spellbook", "premium_deck", "duel_deck", "treasure_chest"]);
const SET_TYPE_PRIORITY = { expansion: 9, core: 8, masters: 7, draft_innovation: 6, box: 5, commander: 4, masterpiece: 3, promo: 2 };

const COLORS = {
  good: "#3fb950", goodBright: "#61d178", warn: "#d9a63a", bad: "#e5534b", info: "#4a9eff", accent: "#4db8e8",
  textSoft: "#8b95a5", textSecondary: "#cdd4de", textDim: "#6b7686", border: "#1c222b",
};
const VERDICT = {
  good: { color: COLORS.good, headline: COLORS.goodBright, glyph: "▲" },
  warn: { color: COLORS.warn, headline: COLORS.warn, glyph: "!" },
  bad: { color: COLORS.bad, headline: COLORS.bad, glyph: "▼" },
  info: { color: COLORS.info, headline: COLORS.info, glyph: "i" },
};
const CONFIDENCE_COLORS = { Alta: COLORS.good, Media: COLORS.accent, Bassa: COLORS.warn, Insufficiente: COLORS.textSoft };
const RARITY_DOTS = { common: "#8b95a5", uncommon: "#b8c1cc", rare: "#d9a63a", mythic: "#e5804b" };

// ---------------------------------------------------------------------------
// Formatting and escaping
// ---------------------------------------------------------------------------
const esc = (value) =>
  String(value).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

function safeUrl(value) {
  if (!value) return null;
  try {
    const url = new URL(value);
    const host = url.hostname;
    const scryfall = host === "scryfall.com" || host.endsWith(".scryfall.com") || host.endsWith(".scryfall.io");
    return url.protocol === "https:" && scryfall ? esc(url.href) : null;
  } catch {
    return null;
  }
}

const formatEur = (v) =>
  `${v.toLocaleString("it-IT", { minimumFractionDigits: 2, maximumFractionDigits: 2, useGrouping: "always" })} €`;
const formatPct = (v) => `${(v * 100).toFixed(1).replace(".", ",")}%`;
const formatRatio = (v) => (v === Infinity ? "∞" : `${v.toFixed(2).replace(".", ",")}×`);

function setLabel(item) {
  const year = (item.released_at || "????").slice(0, 4);
  const type = m.SET_TYPE_LABELS[item.set_type] || item.set_type.replace(/_/g, " ");
  return `${item.name} · ${item.code.toUpperCase()} · ${year} · ${type}`;
}

function todayIso() {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}
const released = (item) => !item.released_at || item.released_at <= todayIso();

function readNumber(id, { min = -Infinity, max = Infinity, integer = false } = {}) {
  const value = Number($(id).value);
  if (!Number.isFinite(value) || value < min || value > max) return null;
  return integer ? Math.trunc(value) : value;
}

function alertHtml(kind, text) {
  return `<div class="alert ${kind}">${esc(text)}</div>`;
}

// ---------------------------------------------------------------------------
// Combobox: a searchable list on top of a text input
// ---------------------------------------------------------------------------
function combobox(input, list, { items, onSelect, limit = 60 }) {
  let shown = [];
  let active = -1;
  const close = () => {
    list.hidden = true;
    input.setAttribute("aria-expanded", "false");
    active = -1;
  };
  const render = () => {
    const query = input.value.trim().toLowerCase();
    const matches = items().filter((item) => !query || item.search.includes(query));
    shown = matches.slice(0, limit);
    list.innerHTML = shown.length
      ? shown.map((item, i) => `<li role="option" id="${list.id}-${i}" aria-selected="${i === active}">${esc(item.label)}</li>`).join("")
      : '<li class="empty">Nessun risultato</li>';
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
    input.setAttribute("aria-activedescendant", active >= 0 ? `${list.id}-${active}` : "");
  };
  const choose = (index) => {
    const item = shown[index];
    if (!item) return;
    close();
    onSelect(item.value, item);
  };
  input.addEventListener("focus", () => {
    input.select();
    render();
  });
  input.addEventListener("input", () => {
    active = -1;
    render();
  });
  input.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      if (list.hidden) render();
      const step = event.key === "ArrowDown" ? 1 : -1;
      active = Math.max(0, Math.min(shown.length - 1, active + step));
      render();
      list.children[active]?.scrollIntoView({ block: "nearest" });
    } else if (event.key === "Enter") {
      event.preventDefault();
      choose(active >= 0 ? active : 0);
    } else if (event.key === "Escape") {
      close();
    }
  });
  // pointerdown, not click: it fires before the input's blur closes the list.
  list.addEventListener("pointerdown", (event) => {
    const li = event.target.closest("li[role=option]");
    if (!li) return;
    event.preventDefault();
    choose([...list.children].indexOf(li));
  });
  input.addEventListener("blur", () => setTimeout(close, 120));
  return { close };
}

// ---------------------------------------------------------------------------
// Result rendering (mirrors mvc/ui/components.py)
// ---------------------------------------------------------------------------
function verdictHtml(r) {
  const v = VERDICT[r.verdictStyle] || VERDICT.info;
  const chip = CONFIDENCE_COLORS[r.confidence] || COLORS.textSoft;
  return `
    <div class="verdict" style="border-color:${v.color}33">
      <div class="verdict-bar" style="background:${v.color}"></div>
      <div class="verdict-body">
        <div class="verdict-head">
          <span class="verdict-icon" style="background:${v.color}22;color:${v.color}">${v.glyph}</span>
          <h3 style="color:${v.headline}">${esc(r.verdict)}</h3>
          <span class="chip-conf" style="color:${chip};background:${chip}1a;border:1px solid ${chip}40">
            <i style="background:${chip}"></i>Affidabilità: ${esc(r.confidence)}</span>
        </div>
        <p>${esc(r.verdictDetail)}</p>
      </div>
    </div>`;
}

function metricsHtml(r) {
  // A Bassa/Insufficiente estimate must never read as a confident buy signal.
  const low = r.confidence === "Bassa" || r.confidence === "Insufficiente";
  const edgeColor = low ? COLORS.textSoft : r.edge >= 0 ? COLORS.good : COLORS.bad;
  const border = low ? COLORS.info : edgeColor;
  const arrow = r.edge >= 0 ? "▲" : "▼";
  const sign = r.edge >= 0 ? "+" : "−";
  const probability = Math.max(0, Math.min(1, r.chanceBreakEven));
  return `
    <div class="metrics">
      <div class="metric"><div class="metric-label">Prezzo pagato</div><div class="metric-value">${esc(formatEur(r.purchasePrice))}</div></div>
      <div class="metric"><div class="metric-label">Valore di mercato</div><div class="metric-value">${esc(formatEur(r.grossMean))}</div></div>
      <div class="metric primary" style="border-color:${border}99">
        <div class="metric-label">Valore pratico atteso</div>
        <div class="metric-row">
          <div class="metric-value">${esc(formatEur(r.practicalMean))}</div>
          <div class="metric-delta" style="color:${edgeColor}"><span>${arrow}</span> ${sign}${esc(formatEur(Math.abs(r.edge)))}</div>
        </div>
      </div>
      <div class="metric primary" style="border-color:${COLORS.accent}99">
        <div class="metric-label">Probabilità di rientro</div>
        <div class="metric-row"><div class="metric-value">${esc(formatPct(r.chanceBreakEven))}</div></div>
        <div class="progress"><i style="width:${(probability * 100).toFixed(1)}%"></i></div>
      </div>
    </div>`;
}

function stripHtml(r) {
  return `<div class="strip">Mediana pratica <strong>${esc(formatEur(r.practicalMedian))}</strong> ·
    80% delle simulazioni tra <strong>${esc(formatEur(r.p10Practical))}</strong> e
    <strong>${esc(formatEur(r.p90Practical))}</strong> · probabilità di recuperare almeno metà prezzo
    <strong>${esc(formatPct(r.chanceHalfBack))}</strong>.</div>`;
}

function niceTicks(max, count = 5) {
  if (max <= 0) return [0];
  const raw = max / count;
  const magnitude = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((f) => f * magnitude).find((s) => s >= raw);
  const ticks = [];
  for (let t = 0; t <= max + 1e-9; t += step) ticks.push(t);
  return ticks;
}

function drawHistogram(svg, r) {
  const width = Math.max(280, svg.clientWidth || svg.parentElement.clientWidth);
  const height = Math.round(Math.min(320, Math.max(220, width * 0.42)));
  const pad = { left: 52, right: 12, top: 10, bottom: 42 };
  const samples = r.practicalSamples;
  let lo = Math.min(...samples, r.purchasePrice);
  let hi = Math.max(...samples, r.purchasePrice);
  if (hi === lo) hi = lo + 1;
  lo = Math.min(lo, 0);
  const bins = new Array(55).fill(0);
  const sampleLo = Math.min(...samples);
  const sampleHi = Math.max(...samples);
  const binWidth = (sampleHi - sampleLo) / 55 || 1;
  for (const v of samples) bins[Math.min(54, Math.floor((v - sampleLo) / binWidth))]++;
  const maxCount = Math.max(...bins);
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;
  const x = (v) => pad.left + ((v - lo) / (hi - lo)) * plotW;
  const y = (c) => pad.top + plotH - (c / maxCount) * plotH;
  const yTicks = niceTicks(maxCount, 4);
  const xTicks = niceTicks(hi, 6).filter((t) => t >= lo);
  const parts = [];
  for (const t of yTicks) {
    parts.push(`<line x1="${pad.left}" x2="${width - pad.right}" y1="${y(t)}" y2="${y(t)}" stroke="${COLORS.border}"/>`);
    parts.push(`<text x="${pad.left - 8}" y="${y(t) + 4}" text-anchor="end">${t.toLocaleString("it-IT")}</text>`);
  }
  bins.forEach((count, i) => {
    if (!count) return;
    const x0 = x(sampleLo + i * binWidth);
    const x1 = x(sampleLo + (i + 1) * binWidth);
    parts.push(`<rect x="${x0}" y="${y(count)}" width="${Math.max(1, x1 - x0 - 1)}" height="${pad.top + plotH - y(count)}" fill="${COLORS.accent}" fill-opacity="0.9"/>`);
  });
  for (const t of xTicks) {
    parts.push(`<text x="${x(t)}" y="${pad.top + plotH + 18}" text-anchor="middle">${t.toLocaleString("it-IT")}</text>`);
  }
  parts.push(`<line x1="${pad.left}" x2="${width - pad.right}" y1="${pad.top + plotH}" y2="${pad.top + plotH}" stroke="${COLORS.textDim}"/>`);
  parts.push(`<line x1="${x(r.practicalMedian)}" x2="${x(r.practicalMedian)}" y1="${pad.top}" y2="${pad.top + plotH}" stroke="${COLORS.textSecondary}" stroke-width="2" stroke-dasharray="5 4"/>`);
  parts.push(`<line x1="${x(r.purchasePrice)}" x2="${x(r.purchasePrice)}" y1="${pad.top}" y2="${pad.top + plotH}" stroke="${COLORS.bad}" stroke-width="2"/>`);
  parts.push(`<text x="${pad.left + plotW / 2}" y="${height - 6}" text-anchor="middle">Euro</text>`);
  parts.push(`<text transform="translate(12 ${pad.top + plotH / 2}) rotate(-90)" text-anchor="middle">Simulazioni</text>`);
  svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
  svg.innerHTML = parts.join("");
}

function histogramHtml(r) {
  const runs = r.practicalSamples.length.toLocaleString("it-IT");
  return `
    <div class="panel hist">
      <div class="panel-title">Distribuzione simulata del valore pratico</div>
      <div class="panel-sub">${esc(runs)} aperture simulate · Euro</div>
      <svg role="img" aria-label="Istogramma del valore pratico simulato"></svg>
      <div class="legend"><span><span class="k-line"></span>Prezzo pagato</span><span><span class="k-dash"></span>Mediana</span><span><span class="k-box"></span>Simulazioni</span></div>
    </div>`;
}

function readingHtml(r) {
  const low = r.confidence === "Bassa" || r.confidence === "Insufficiente";
  const ratioColor = !low && r.ratio >= 1 ? COLORS.good : COLORS.textSecondary;
  const text =
    r.practicalSamples.length > 1
      ? "La media può essere alzata da poche chase card. La mediana descrive meglio una busta tipica; la probabilità di rientro confronta ogni simulazione con il prezzo pagato."
      : "Il contenuto è noto, quindi il valore è uno solo: la somma delle carte selezionate, scontata per il valore pratico.";
  return `
    <div class="panel reading">
      <div class="reading-head">
        <div class="panel-title">Come leggere il risultato</div>
        <button class="help-btn" type="button" data-help aria-haspopup="dialog" aria-label="Su cosa si basa la stima" title="Su cosa si basa la stima">?</button>
      </div>
      <p>${esc(text)}</p>
      <div class="ratio"><span>Rapporto valore/prezzo</span><strong style="color:${ratioColor}">${esc(formatRatio(r.ratio))}</strong></div>
    </div>`;
}

function assumptionItems(r, extraNotes) {
  const items = [];
  const parts = Object.entries(r.components)
    .filter(([, count]) => count > 0)
    .map(([key, count]) => `${count}× ${m.PRODUCT_LABELS[key].replace(" (stima sperimentale)", "")}`);
  if (parts.length) items.push(`Composizione per confezione: <strong>${esc(parts.join(", "))}</strong>.`);
  for (const note of [...r.profileNotes, ...extraNotes]) items.push(esc(note));
  if (r.productKey === "fixed") {
    const coverage = r.coverageFoil || r.coverageNonfoil;
    items.push(`Carte selezionate con un prezzo Scryfall: <strong>${esc(formatPct(coverage))}</strong>. I prezzi mancanti sono imputati con la mediana delle carte selezionate e abbassano l’affidabilità.`);
  } else {
    items.push(`Copertura prezzi non foil: <strong>${esc(formatPct(r.coverageNonfoil))}</strong> · foil: <strong>${esc(formatPct(r.coverageFoil))}</strong>. I prezzi mancanti sono imputati con la mediana dello stesso pool e abbassano l’affidabilità.`);
  }
  items.push("Il valore pratico esclude le carte sotto la soglia di vendita scelta e applica la percentuale di realizzo impostata. Accessori e valore da collezione del prodotto ancora sigillato non sono inclusi.");
  return items;
}

function topCards(cards, limit = 5) {
  const best = (c) => Math.max(c.nonfoilPrice || 0, c.foilPrice || 0);
  const seen = new Set();
  const top = [];
  for (const card of [...cards].sort((a, b) => best(b) - best(a))) {
    if (seen.has(card.oracleId)) continue;
    seen.add(card.oracleId);
    top.push(card);
    if (top.length === limit) break;
  }
  return top;
}

function cardsHtml(cards) {
  const tiles = topCards(cards).map((card) => {
    const image = safeUrl(card.imageUrl);
    const link = safeUrl(card.scryfallUri);
    const best = Math.max(card.nonfoilPrice || 0, card.foilPrice || 0);
    const art = image ? `<img src="${image}" alt="${esc(card.name)}" loading="lazy">` : '<div class="blank"></div>';
    const body = `${art}<div class="card-name">${esc(card.name)}</div><div class="card-price">fino a ${esc(formatEur(best))}</div>`;
    return link ? `<a class="card" href="${link}" target="_blank" rel="noopener">${body}</a>` : `<div class="card">${body}</div>`;
  });
  const mean = (xs) => (xs.length ? formatEur(m.fmean(xs)) : "n/d");
  const rows = m.RARITIES.map((rarity) => {
    const group = cards.filter((c) => c.rarity === rarity);
    const nonfoil = group.map((c) => c.nonfoilPrice).filter((v) => v !== null);
    const foil = group.map((c) => c.foilPrice).filter((v) => v !== null);
    const all = [...nonfoil, ...foil];
    return `<div class="rarity-row"><span class="rarity-name"><i style="background:${RARITY_DOTS[rarity]}"></i>${m.RARITY_LABELS[rarity]}</span>
      <span class="num-soft">${group.length}</span><span class="num">${esc(mean(nonfoil))}</span><span class="num">${esc(mean(foil))}</span>
      <span class="num">${esc(all.length ? formatEur(Math.max(...all)) : "n/d")}</span></div>`;
  }).join("");
  return `
    <details class="box">
      <summary>Carte più preziose e prezzi per rarità</summary>
      <div class="box-body">
        <div class="cards">${tiles.join("")}</div>
        <div class="rarity">
          <div class="rarity-head"><span>RARITÀ</span><span class="num-soft">CARTE</span><span class="num">MEDIA NF</span><span class="num">MEDIA FOIL</span><span class="num">MASSIMO</span></div>
          ${rows}
        </div>
      </div>
    </details>`;
}

let histogramObserver = null;

function renderResult(container, r, cards, extraNotes = []) {
  const distribution = r.practicalSamples.length > 1;
  container.innerHTML =
    verdictHtml(r) +
    metricsHtml(r) +
    (distribution ? stripHtml(r) + `<div class="grid-3-2">${histogramHtml(r)}${readingHtml(r)}</div>` : readingHtml(r)) +
    cardsHtml(cards);
  const items = assumptionItems(r, extraNotes);
  container.querySelector("[data-help]").addEventListener("click", () => openHelp(items));
  if (distribution) {
    const svg = container.querySelector(".hist svg");
    histogramObserver?.disconnect();
    histogramObserver = new ResizeObserver(() => drawHistogram(svg, r));
    histogramObserver.observe(svg.parentElement);
    drawHistogram(svg, r);
  }
}

// The assumptions modal. Only our own escaped strings go into it.
const helpDialog = $("help-dialog");
function openHelp(items) {
  $("help-list").innerHTML = items.map((item) => `<li>${item}</li>`).join("");
  helpDialog.showModal();
}
$("help-close").addEventListener("click", () => helpDialog.close());
helpDialog.addEventListener("click", (event) => {
  if (event.target === helpDialog) helpDialog.close(); // a click on the backdrop
});

// ---------------------------------------------------------------------------
// Tabs
// ---------------------------------------------------------------------------
const TABS = ["buste", "secret-lair", "come-funziona"];
function showTab(name) {
  for (const tab of TABS) {
    $(tab).hidden = tab !== name;
    $(`tab-${tab}`).setAttribute("aria-selected", String(tab === name));
  }
  if (name === "buste") history.replaceState(null, "", location.pathname + location.search);
  else if (location.hash !== `#${name}`) location.hash = name;
}
for (const tab of TABS) $(`tab-${tab}`).addEventListener("click", () => showTab(tab));
window.addEventListener("hashchange", () => showTab(TABS.includes(location.hash.slice(1)) ? location.hash.slice(1) : "buste"));

// ---------------------------------------------------------------------------
// Boosters and boxes
// ---------------------------------------------------------------------------
const booster = { set: null, cards: [], prints: [], inferred: false, related: [], loadToken: 0 };

function renderSetLine(set, count, inferred) {
  const symbol = safeUrl(set.icon_svg_uri);
  const link = safeUrl(set.scryfall_uri);
  return `<div class="setline">
    <div class="setline-symbol">${symbol ? `<i style="-webkit-mask-image:url('${symbol}');mask-image:url('${symbol}')"></i>` : ""}</div>
    <div class="setline-text"><strong>${esc(set.name)}</strong>
      <span>${esc(set.code.toUpperCase())} · ${esc(set.released_at || "data n/d")} · ${count} stampe da busta</span>
      ${inferred ? '<span class="flag">carte da busta ricavate dalla numerazione</span>' : ""}</div>
    ${link ? `<a href="${link}" target="_blank" rel="noopener">Scryfall →</a>` : ""}
  </div>`;
}

function clearBoosterResult() {
  $("b-result").innerHTML = "";
  $("b-message").innerHTML = "";
}

async function selectBoosterSet(set, allSets) {
  const token = ++booster.loadToken;
  booster.set = set;
  $("b-set").value = setLabel(set);
  $("b-form").hidden = true;
  clearBoosterResult();
  $("b-status").innerHTML = '<div class="loading">Carico carte e prezzi aggiornati da Scryfall…</div>';
  let cards;
  try {
    cards = await fetchSetCards(set.code, (n, total) => {
      if (token === booster.loadToken) {
        $("b-status").innerHTML = `<div class="loading">Carico carte e prezzi da Scryfall… ${n} di ${total}</div>`;
      }
    });
  } catch (error) {
    if (token !== booster.loadToken) return;
    $("b-status").innerHTML = alertHtml("error", error instanceof ScryfallError ? error.message : "Errore imprevisto nel caricamento.");
    return;
  }
  if (token !== booster.loadToken) return; // a newer selection won
  const { prints, inferred } = m.boosterPrintsFor(set, cards);
  Object.assign(booster, { cards, prints, inferred, related: allSets.filter((s) => s.parent_set_code === set.code) });
  let status = renderSetLine(set, prints.length, inferred);
  if (!prints.length) {
    status += alertHtml("warn", "Scryfall non permette ancora di ricostruire le buste di questo set: mancano le carte o la loro numerazione. Riprova tra qualche giorno.");
    $("b-status").innerHTML = status;
    return;
  }
  $("b-status").innerHTML = status;
  const options = m.productOptions(set, true).filter((key) => key !== "fixed");
  const previous = $("b-product").value;
  $("b-product").innerHTML = options.map((key) => `<option value="${key}">${esc(m.PRODUCT_LABELS[key])}</option>`).join("");
  if (options.includes(previous)) $("b-product").value = previous;
  $("b-custom").hidden = $("b-product").value !== "custom";
  $("b-form").hidden = false;
}

async function submitBooster() {
  clearBoosterResult();
  const set = booster.set;
  const productKey = $("b-product").value;
  const price = readNumber("b-price", { min: 0.01 });
  const units = readNumber("b-units", { min: 1, max: 100, integer: true });
  const floor = readNumber("b-floor", { min: 0 });
  const extra = readNumber("b-extra", { min: 0 });
  const realization = Number($("b-realization").value);
  if (price === null || units === null || floor === null || extra === null) {
    $("b-message").innerHTML = alertHtml("warn", "Controlla i numeri inseriti: prezzo almeno 0,01 €, confezioni tra 1 e 100, valori non negativi.");
    return;
  }
  let components;
  if (productKey === "custom") {
    components = {};
    for (const key of ["play", "draft", "set", "collector"]) {
      const count = readNumber(`b-c-${key}`, { min: 0, max: 100, integer: true }) || 0;
      if (count > 0) components[key] = count;
    }
  } else {
    components = m.defaultComponents(productKey, m.productEra(set));
  }
  const totalBoosters = Object.values(components).reduce((a, b) => a + b, 0) * units;
  if (!Object.keys(components).length) {
    $("b-message").innerHTML = alertHtml("warn", "Inserisci almeno una busta nel prodotto personalizzato.");
    return;
  }
  if (totalBoosters > MAX_SIMULATED_BOOSTERS) {
    $("b-message").innerHTML = alertHtml("warn", "Per mantenere il calcolo veloce puoi simulare al massimo 200 buste per volta.");
    return;
  }
  let note = null;
  if (set.set_type === "draft_innovation") {
    note = "Questo set usa una struttura di draft speciale che il profilo generico non può ricostruire.";
  } else if (booster.related.some((s) => s.set_type === "masterpiece")) {
    note = "È presente una bonus sheet collegata, ma Scryfall non espone le probabilità necessarie per inserirla nel profilo.";
  }
  const extraNotes = booster.related.length
    ? [`Set collegati non inclusi, perché Scryfall non ne pubblica le probabilità: ${booster.related.slice(0, 5).map((s) => `${s.name} (${s.code.toUpperCase()})`).join(", ")}.`]
    : [];
  const button = $("b-submit");
  button.disabled = true;
  button.textContent = "Simulo le aperture…";
  await new Promise((resolve) => setTimeout(resolve, 20)); // let the label paint
  try {
    const result = await m.evaluateSimulation({
      setInfo: set, productKey, components, units, purchasePrice: price, extraValuePerUnit: extra,
      realizationRate: realization / 100, saleFloor: floor, pools: m.buildPricePools(booster.prints),
      profileUncertaintyNote: note, boosterInferred: booster.inferred,
    });
    renderResult($("b-result"), result, booster.prints, extraNotes);
  } finally {
    button.disabled = false;
    button.textContent = "Calcola se conviene";
  }
}

// ---------------------------------------------------------------------------
// Secret Lair and other fixed products
// ---------------------------------------------------------------------------
const fixed = { set: null, cards: [], selected: [], loadToken: 0 };

function clearFixedResult() {
  $("sl-result").innerHTML = "";
  $("sl-message").innerHTML = "";
}

function cardChoiceLabel(card) {
  const nonfoil = card.nonfoilPrice !== null ? formatEur(card.nonfoilPrice) : "n/d";
  const foil = card.foilPrice !== null ? formatEur(card.foilPrice) : "n/d";
  return `${card.name} · #${card.collectorNumber} · non foil ${nonfoil} · foil ${foil}`;
}

function renderChips() {
  $("sl-chips").innerHTML = fixed.selected
    .map((card, i) => `<span class="chip">${esc(`${card.name} #${card.collectorNumber}`)}<button type="button" data-remove="${i}" aria-label="Rimuovi ${esc(card.name)}">×</button></span>`)
    .join("");
}
$("sl-chips").addEventListener("click", (event) => {
  const button = event.target.closest("[data-remove]");
  if (!button) return;
  fixed.selected.splice(Number(button.dataset.remove), 1);
  renderChips();
  clearFixedResult();
});

async function selectFixedSet(set) {
  const token = ++fixed.loadToken;
  Object.assign(fixed, { set, cards: [], selected: [] });
  $("sl-set").value = setLabel(set);
  $("sl-form").hidden = true;
  renderChips();
  clearFixedResult();
  $("sl-status").innerHTML = '<div class="loading">Carico carte e prezzi aggiornati da Scryfall…</div>';
  try {
    const cards = await fetchSetCards(set.code, (n, total) => {
      if (token === fixed.loadToken) $("sl-status").innerHTML = `<div class="loading">Carico carte e prezzi da Scryfall… ${n} di ${total}</div>`;
    });
    if (token !== fixed.loadToken) return;
    fixed.cards = [...cards].sort((a, b) => {
      if (a.name !== b.name) return a.name < b.name ? -1 : 1;
      const [na, sa] = m.collectorNumberKey(a.collectorNumber);
      const [nb, sb] = m.collectorNumberKey(b.collectorNumber);
      return na - nb || (sa < sb ? -1 : sa > sb ? 1 : 0);
    });
    $("sl-status").innerHTML = "";
    $("sl-form").hidden = false;
  } catch (error) {
    if (token !== fixed.loadToken) return;
    $("sl-status").innerHTML = alertHtml("error", error instanceof ScryfallError ? error.message : "Errore imprevisto nel caricamento.");
  }
}

function submitFixed() {
  clearFixedResult();
  const price = readNumber("sl-price", { min: 0.01 });
  const units = readNumber("sl-units", { min: 1, max: 100, integer: true });
  const floor = readNumber("sl-floor", { min: 0 });
  if (!fixed.selected.length) {
    $("sl-message").innerHTML = alertHtml("warn", "Seleziona almeno una carta del prodotto.");
    return;
  }
  if (price === null || units === null || floor === null) {
    $("sl-message").innerHTML = alertHtml("warn", "Controlla i numeri inseriti: prezzo almeno 0,01 €, confezioni tra 1 e 100, valori non negativi.");
    return;
  }
  const finish = document.querySelector('input[name="sl-finish"]:checked').value;
  const result = m.evaluateFixedProduct({
    setInfo: fixed.set, selectedCards: fixed.selected, finish, units, purchasePrice: price, extraValuePerUnit: 0,
    realizationRate: Number($("sl-realization").value) / 100, saleFloor: floor,
  });
  renderResult($("sl-result"), result, fixed.selected);
}

// ---------------------------------------------------------------------------
// Start
// ---------------------------------------------------------------------------
function wireStaleResults(formId, clear) {
  // Any edit invalidates the verdict on screen: it would no longer match the inputs.
  $(formId).addEventListener("input", (event) => {
    if (!event.target.closest(".result")) clear();
  });
  $(formId).addEventListener("change", (event) => {
    if (!event.target.closest(".result")) clear();
  });
}

function wireRange(id) {
  const update = () => ($(`${id}-out`).textContent = `${$(id).value}%`);
  $(id).addEventListener("input", update);
  update();
}

async function start() {
  $("version").textContent = `v${m.APP_VERSION}`;
  wireRange("b-realization");
  wireRange("sl-realization");
  wireStaleResults("b-form", clearBoosterResult);
  wireStaleResults("sl-form", clearFixedResult);
  $("b-product").addEventListener("change", () => ($("b-custom").hidden = $("b-product").value !== "custom"));
  $("b-submit").addEventListener("click", submitBooster);
  $("sl-submit").addEventListener("click", submitFixed);
  const hash = location.hash.slice(1);
  if (TABS.includes(hash)) showTab(hash);

  let allSets;
  try {
    allSets = await fetchAllSets();
  } catch (error) {
    $("b-status").innerHTML = alertHtml("error", error instanceof ScryfallError ? error.message : "Errore imprevisto nel caricamento.") +
      alertHtml("info", "Ricarica la pagina per riprovare. Il catalogo viene conservato per 24 ore.");
    $("b-set").placeholder = "Catalogo non disponibile";
    return;
  }
  const paper = allSets
    .filter((s) => !s.digital && !["token", "memorabilia", "minigame"].includes(s.set_type))
    .sort((a, b) => {
      const ra = a.released_at || "0000-00-00";
      const rb = b.released_at || "0000-00-00";
      if (ra !== rb) return ra < rb ? 1 : -1;
      return (SET_TYPE_PRIORITY[b.set_type] || 1) - (SET_TYPE_PRIORITY[a.set_type] || 1);
    });
  const toItem = (s) => ({ value: s, label: setLabel(s), search: `${s.name} ${s.code}`.toLowerCase() });
  const boosterItems = paper.filter((s) => m.STANDALONE_BOOSTER_TYPES.has(s.set_type) && !s.parent_set_code && released(s)).map(toItem);
  const fixedItems = paper
    .filter((s) => FIXED_PRODUCT_TYPES.has(s.set_type) && released(s))
    .sort((a, b) => (a.code === SECRET_LAIR_CODE ? -1 : b.code === SECRET_LAIR_CODE ? 1 : 0))
    .map(toItem);

  for (const id of ["b-set", "sl-set"]) {
    $(id).disabled = false;
  }
  $("b-set").placeholder = "Cerca per nome o codice del set…";
  combobox($("b-set"), $("b-set-list"), {
    items: () => boosterItems,
    onSelect: (set) => selectBoosterSet(set, paper),
  });
  combobox($("sl-set"), $("sl-set-list"), { items: () => fixedItems, onSelect: (set) => selectFixedSet(set) });
  combobox($("sl-card"), $("sl-card-list"), {
    items: () =>
      fixed.cards
        .filter((c) => !fixed.selected.includes(c))
        .map((c) => ({ value: c, label: cardChoiceLabel(c), search: `${c.name} ${c.collectorNumber}`.toLowerCase() })),
    onSelect: (card) => {
      fixed.selected.push(card);
      $("sl-card").value = "";
      renderChips();
      clearFixedResult();
    },
  });
  // Restore the visible label if the user leaves the search half-typed.
  $("b-set").addEventListener("blur", () => setTimeout(() => booster.set && ($("b-set").value = setLabel(booster.set)), 150));
  $("sl-set").addEventListener("blur", () => setTimeout(() => fixed.set && ($("sl-set").value = setLabel(fixed.set)), 150));

  if (boosterItems.length) selectBoosterSet(boosterItems[0].value, paper);
}

start();
