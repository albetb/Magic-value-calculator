// Scryfall API client for the browser (mirrors mvc/scryfall.py).
//
// Every request goes through `scryfallGet`, which queues requests and keeps
// Scryfall's per-endpoint rate limits: 520 ms between /cards/search calls,
// 110 ms elsewhere. Only https://api.scryfall.com is ever contacted, including
// the `next_page` URLs that come back in response bodies.

import { parseCards } from "./model.js";

export const API_BASE = "https://api.scryfall.com";
const CACHE_TTL_MS = 24 * 60 * 60 * 1000;

export class ScryfallError extends Error {}

let lastRequestAt = 0;
let queue = Promise.resolve();

function minimumInterval(url) {
  const path = new URL(url).pathname;
  return /^\/cards\/(search|named|random|collection)/.test(path) ? 520 : 110;
}

export function validateScryfallUrl(url) {
  let parsed;
  try {
    parsed = new URL(url);
  } catch {
    throw new ScryfallError("Scryfall ha restituito un collegamento API non valido.");
  }
  if (parsed.protocol !== "https:" || parsed.host !== "api.scryfall.com") {
    throw new ScryfallError("Scryfall ha restituito un collegamento API non valido.");
  }
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function request(url) {
  const wait = minimumInterval(url) - (Date.now() - lastRequestAt);
  if (wait > 0) await sleep(wait);
  let response;
  try {
    response = await fetch(url, { headers: { Accept: "application/json" } });
  } catch {
    throw new ScryfallError("Non riesco a raggiungere Scryfall. Controlla la connessione.");
  } finally {
    lastRequestAt = Date.now();
  }
  if (response.status === 404) throw new ScryfallError("Scryfall non ha trovato dati per questa selezione.");
  if (response.status === 429) throw new ScryfallError("Limite Scryfall raggiunto. Attendi almeno 30 secondi e riprova.");
  if (response.status >= 500) throw new ScryfallError("Scryfall è temporaneamente indisponibile. Riprova più tardi.");
  let payload;
  try {
    payload = await response.json();
  } catch {
    throw new ScryfallError("Scryfall ha restituito una risposta non valida.");
  }
  if (!response.ok || !payload || typeof payload !== "object" || payload.object === "error") {
    throw new ScryfallError("Scryfall non può completare questa ricerca.");
  }
  return payload;
}

/** One Scryfall JSON object, serialized behind every earlier request. */
export function scryfallGet(url) {
  validateScryfallUrl(url);
  const run = queue.then(() => request(url));
  queue = run.catch(() => {});
  return run;
}

// A light 24h cache in localStorage: a convenience only, so every failure
// (private mode, quota, corrupt entry) just means fetching again.
function readCache(key) {
  try {
    const entry = JSON.parse(localStorage.getItem(key) || "null");
    if (entry && Date.now() - entry.at < CACHE_TTL_MS) return entry.data;
  } catch {}
  return null;
}

function writeCache(key, data) {
  try {
    localStorage.setItem(key, JSON.stringify({ at: Date.now(), data }));
  } catch {}
}

const SET_FIELDS = ["code", "name", "set_type", "released_at", "card_count", "digital", "icon_svg_uri", "scryfall_uri", "parent_set_code"];

export async function fetchAllSets() {
  const cached = readCache("mvc:sets:v1");
  if (cached) return cached;
  const payload = await scryfallGet(`${API_BASE}/sets`);
  const sets = (payload.data || []).map((raw) => {
    const item = Object.fromEntries(SET_FIELDS.map((field) => [field, raw[field] ?? null]));
    item.code = String(item.code || "").toLowerCase();
    item.name = String(item.name || "Set senza nome");
    item.set_type = String(item.set_type || "unknown");
    item.card_count = Number(item.card_count || 0);
    item.digital = Boolean(item.digital);
    return item;
  });
  writeCache("mvc:sets:v1", sets);
  return sets;
}

const memory = new Map();

/** Every paper print of a set, normalized. Cached in memory and, when it fits, for 24h. */
export async function fetchSetCards(setCode, onProgress = () => {}) {
  const code = String(setCode).toLowerCase().trim();
  if (!/^[a-z0-9]{1,8}$/.test(code)) throw new ScryfallError("Codice set non valido.");
  if (memory.has(code)) return memory.get(code);
  const cacheKey = `mvc:cards:v1:${code}`;
  const cached = readCache(cacheKey);
  if (cached) {
    memory.set(code, cached);
    return cached;
  }
  const params = new URLSearchParams({
    q: `set:${code} game:paper`, unique: "prints", order: "set", include_extras: "false", include_variations: "true",
  });
  let url = `${API_BASE}/cards/search?${params}`;
  const raw = [];
  while (url) {
    const payload = await scryfallGet(url);
    raw.push(...(payload.data || []));
    onProgress(raw.length, payload.total_cards || raw.length);
    const next = payload.has_more ? payload.next_page : null;
    if (next) validateScryfallUrl(next);
    url = next;
  }
  const cards = parseCards(raw);
  memory.set(code, cards);
  writeCache(cacheKey, cards);
  return cards;
}
