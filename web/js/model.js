// The valuation model, ported from the Python package `mvc/`.
//
// This file must stay numerically identical to the Python model: the same
// inputs give the same numbers, byte for byte. `web/tests/model.test.mjs`
// checks it against `tests/fixtures/valuation_golden.json`, the snapshot the
// Python suite guards. That is why it reimplements Python's Mersenne Twister,
// `random.choices`, `math.fsum`, compensated `sum()` and `round(x, 4)` rather
// than using JavaScript's own.
//
// Pure logic: no DOM, no network. Runs in the browser and in Node.

export const APP_VERSION = "2.0";
export const SIMULATION_RUNS = 15000;
export const RARITIES = ["common", "uncommon", "rare", "mythic"];
export const RARITY_LABELS = { common: "Comuni", uncommon: "Non comuni", rare: "Rare", mythic: "Mitiche" };

export const SET_TYPE_LABELS = {
  core: "Set base", expansion: "Espansione", masters: "Masters", eternal: "Eternal",
  masterpiece: "Bonus sheet / Masterpiece", draft_innovation: "Draft speciale", commander: "Commander",
  box: "Box / Secret Lair", from_the_vault: "From the Vault", spellbook: "Signature Spellbook",
  premium_deck: "Premium Deck", duel_deck: "Duel Deck", planechase: "Planechase", archenemy: "Archenemy",
  starter: "Starter", promo: "Promo", funny: "Un-set", arsenal: "Commander Arsenal",
  treasure_chest: "Treasure Chest", vanguard: "Vanguard", alchemy: "Alchemy", token: "Token",
  memorabilia: "Memorabilia", minigame: "Minigame",
};

export const STANDALONE_BOOSTER_TYPES = new Set(["core", "expansion", "masters", "eternal", "draft_innovation", "funny"]);

export const INFERRED_BOOSTER_NOTE =
  "Scryfall non ha ancora marcato le carte di questo set come disponibili in busta. Le carte da busta sono " +
  "state ricavate dalla numerazione: tutte le stampe normali del set principale, escluse varianti " +
  "speciali, promo e carte da mazzi precostruiti.";

export const PRODUCT_LABELS = {
  play: "Play Booster", draft: "Draft Booster", set: "Set Booster",
  collector: "Collector Booster (stima sperimentale)", bundle: "Bundle", gift_bundle: "Gift Bundle",
  prerelease: "Prerelease Pack", draft_night: "Draft Night", custom: "Prodotto multipack personalizzato",
  fixed: "Contenuto fisso / Secret Lair",
};

export const PROFILE_NOTES = {
  play:
    "Profilo Play generico da 14 carte: 7 comuni, 3 non comuni, una " +
    "rara/mitica, una terra, una wildcard non foil e una wildcard foil. " +
    "Bonus sheet e percentuali speciali possono cambiare da set a set.",
  draft:
    "Profilo Draft classico da 15 carte con una rara/mitica garantita e " +
    "possibilità stimata di foil che sostituisce una comune.",
  set:
    "Profilo Set generico da 12 carte con due wildcard, una foil e una " +
    "rara/mitica garantita. The List non è ricostruibile automaticamente.",
  collector:
    "I Collector Booster cambiano composizione per ogni set. Questa è una " +
    "stima sperimentale (15 carte, 5 rare/mitiche e circa 10 foil), non una " +
    "collation ufficiale del prodotto selezionato.",
};

export const FIXED_PROFILE_NOTE =
  "Valore deterministico delle stampe selezionate. Scryfall non raggruppa i singoli Secret Lair drop: " +
  "verifica di aver selezionato esattamente le carte incluse.";

// ---------------------------------------------------------------------------
// Python numerics
// ---------------------------------------------------------------------------

/** Python's `math.fsum`: the correctly rounded sum (Shewchuk / msum). */
export function fsum(values) {
  const partials = [];
  for (let x of values) {
    let i = 0;
    for (let y of partials) {
      if (Math.abs(x) < Math.abs(y)) [x, y] = [y, x];
      const hi = x + y;
      const lo = y - (hi - x);
      if (lo) partials[i++] = lo;
      x = hi;
    }
    partials.length = i;
    partials.push(x);
  }
  let n = partials.length;
  let hi = 0;
  if (n > 0) {
    hi = partials[--n];
    let lo = 0;
    while (n > 0) {
      const x = hi;
      const y = partials[--n];
      hi = x + y;
      const yr = hi - x;
      lo = y - yr;
      if (lo) break;
    }
    // Round-half-even correction, as in CPython's math_fsum.
    if (n > 0 && ((lo < 0 && partials[n - 1] < 0) || (lo > 0 && partials[n - 1] > 0))) {
      const y = lo * 2;
      const x = hi + y;
      const yr = x - hi;
      if (y === yr) hi = x;
    }
  }
  return hi;
}

/** Python 3.12+ builtin `sum()` over floats: Neumaier compensated summation. */
export function pySum(values) {
  let s = 0;
  let c = 0;
  for (const x of values) {
    const t = s + x;
    if (Math.abs(s) >= Math.abs(x)) c += (s - t) + x;
    else c += (x - t) + s;
    s = t;
  }
  if (c && Number.isFinite(c)) s += c;
  return s;
}

/** Python's `round(x, 4)` (exact ties are vanishingly rare and round half-even). */
export function round4(x) {
  const scaled = x * 10000;
  const floor = Math.floor(scaled);
  if (scaled - floor === 0.5 && Number.isFinite(scaled)) {
    // An exact binary tie: Python rounds half to even.
    return (floor % 2 === 0 ? floor : floor + 1) / 10000;
  }
  return Number(x.toFixed(4));
}

export const fmean = (values) => fsum(values) / values.length;

export function median(values) {
  const ordered = [...values].sort((a, b) => a - b);
  const n = ordered.length;
  if (!n) throw new Error("median of empty data");
  const mid = Math.floor(n / 2);
  return n % 2 ? ordered[mid] : (ordered[mid - 1] + ordered[mid]) / 2;
}

export function quantile(values, probability) {
  const ordered = [...values].sort((a, b) => a - b);
  if (!ordered.length) return 0;
  if (ordered.length === 1) return ordered[0];
  const position = (ordered.length - 1) * Math.min(1, Math.max(0, probability));
  const lower = Math.floor(position);
  const upper = Math.ceil(position);
  if (lower === upper) return ordered[lower];
  const fraction = position - lower;
  return ordered[lower] * (1 - fraction) + ordered[upper] * fraction;
}

/** Python's `repr()` of a float, as used by `str()` and the golden digests. */
export function pyRepr(x) {
  if (Number.isInteger(x) && Math.abs(x) < 1e16) return x.toFixed(1);
  const abs = Math.abs(x);
  if (abs !== 0 && (abs < 1e-4 || abs >= 1e16)) {
    const [mantissa, exponent] = x.toExponential().split("e");
    const sign = exponent[0] === "-" ? "-" : "+";
    const digits = exponent.replace(/^[+-]/, "").padStart(2, "0");
    return `${mantissa}e${sign}${digits}`;
  }
  return String(x);
}

// ---------------------------------------------------------------------------
// Python's random.Random
// ---------------------------------------------------------------------------

/** Mersenne Twister MT19937, seeded exactly like `random.Random(int)`. */
export class PyRandom {
  constructor(seed) {
    this.mt = new Uint32Array(624);
    this.index = 625;
    let value = BigInt(seed);
    if (value < 0n) value = -value;
    const key = [];
    while (value > 0n) {
      key.push(Number(value & 0xffffffffn));
      value >>= 32n;
    }
    if (!key.length) key.push(0);
    this.initByArray(key);
  }

  initGenrand(s) {
    const mt = this.mt;
    mt[0] = s >>> 0;
    for (let i = 1; i < 624; i++) {
      const prev = mt[i - 1] ^ (mt[i - 1] >>> 30);
      mt[i] = (Math.imul(1812433253, prev) + i) >>> 0;
    }
    this.index = 624;
  }

  initByArray(key) {
    const mt = this.mt;
    this.initGenrand(19650218);
    let i = 1;
    let j = 0;
    for (let k = Math.max(624, key.length); k > 0; k--) {
      const prev = mt[i - 1] ^ (mt[i - 1] >>> 30);
      mt[i] = ((mt[i] ^ Math.imul(prev, 1664525)) + key[j] + j) >>> 0;
      i++;
      j++;
      if (i >= 624) {
        mt[0] = mt[623];
        i = 1;
      }
      if (j >= key.length) j = 0;
    }
    for (let k = 623; k > 0; k--) {
      const prev = mt[i - 1] ^ (mt[i - 1] >>> 30);
      mt[i] = ((mt[i] ^ Math.imul(prev, 1566083941)) - i) >>> 0;
      i++;
      if (i >= 624) {
        mt[0] = mt[623];
        i = 1;
      }
    }
    mt[0] = 0x80000000;
    this.index = 624;
  }

  uint32() {
    const mt = this.mt;
    if (this.index >= 624) {
      for (let kk = 0; kk < 624; kk++) {
        const y = (mt[kk] & 0x80000000) | (mt[(kk + 1) % 624] & 0x7fffffff);
        mt[kk] = mt[(kk + 397) % 624] ^ (y >>> 1) ^ (y & 1 ? 0x9908b0df : 0);
      }
      this.index = 0;
    }
    let y = mt[this.index++];
    y ^= y >>> 11;
    y ^= (y << 7) & 0x9d2c5680;
    y ^= (y << 15) & 0xefc60000;
    y ^= y >>> 18;
    return y >>> 0;
  }

  random() {
    const a = this.uint32() >>> 5;
    const b = this.uint32() >>> 6;
    return (a * 67108864 + b) / 9007199254740992;
  }

  getrandbits(k) {
    return k === 0 ? 0 : this.uint32() >>> (32 - k);
  }

  randbelow(n) {
    const k = Math.floor(Math.log2(n)) + 1; // n.bit_length(), n <= 2**32
    let r = this.getrandbits(k);
    while (r >= n) r = this.getrandbits(k);
    return r;
  }

  choice(seq) {
    return seq[this.randbelow(seq.length)];
  }

  /** `random.choices(population, weights, k=1)[0]`. */
  weightedChoice(population, weights) {
    const cum = [];
    let running = 0;
    for (const w of weights) cum.push((running += w));
    const total = cum[cum.length - 1] + 0.0;
    const x = this.random() * total;
    // bisect_right(cum, x, 0, n - 1)
    let lo = 0;
    let hi = population.length - 1;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (x < cum[mid]) hi = mid;
      else lo = mid + 1;
    }
    return population[lo];
  }
}

export async function sha256Bytes(text) {
  const digest = await globalThis.crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return new Uint8Array(digest);
}

export async function sha256Hex(text) {
  return [...(await sha256Bytes(text))].map((b) => b.toString(16).padStart(2, "0")).join("");
}

/** `_stable_seed`: the first 8 bytes of SHA-256 of the "|"-joined `str()` of each part. */
export async function stableSeed(parts) {
  const bytes = await sha256Bytes(parts.join("|"));
  let seed = 0n;
  for (let i = 0; i < 8; i++) seed = (seed << 8n) | BigInt(bytes[i]);
  return seed;
}

// ---------------------------------------------------------------------------
// Cards (mvc/scryfall.py normalize_card + models.CardRecord)
// ---------------------------------------------------------------------------

function toPrice(value) {
  if (value === null || value === undefined || value === "") return null;
  const price = Number(value);
  return Number.isFinite(price) && price >= 0 ? price : null;
}

function cardImage(card, kind) {
  const uris = card.image_uris || {};
  if (uris[kind]) return uris[kind];
  for (const face of card.card_faces || []) {
    if ((face.image_uris || {})[kind]) return face.image_uris[kind];
  }
  return null;
}

export function normalizeCard(card) {
  const rarity = String(card.rarity || "").toLowerCase();
  if (!RARITIES.includes(rarity)) return null;
  const prices = card.prices || {};
  const typeLine = String(card.type_line || "");
  return {
    id: String(card.id || ""),
    oracleId: String(card.oracle_id || card.id || ""),
    name: String(card.name || "Carta senza nome"),
    setCode: String(card.set || "").toLowerCase(),
    collectorNumber: String(card.collector_number || ""),
    rarity,
    typeLine,
    nonfoilPrice: toPrice(prices.eur),
    foilPrice: toPrice(prices.eur_foil),
    finishes: (card.finishes || []).map(String),
    booster: Boolean(card.booster),
    variation: Boolean(card.variation),
    fullArt: Boolean(card.full_art),
    borderColor: String(card.border_color || ""),
    frameEffects: (card.frame_effects || []).map(String),
    promoTypes: (card.promo_types || []).map(String),
    imageUrl: cardImage(card, "normal"),
    artCropUrl: cardImage(card, "art_crop"),
    scryfallUri: card.scryfall_uri || null,
    isBasicLand: typeLine.toLowerCase().includes("basic land"),
    isLand: typeLine.toLowerCase().includes("land"),
  };
}

export const parseCards = (raw) => raw.map(normalizeCard).filter(Boolean);

const isSpecialTreatment = (card) =>
  Boolean(card.variation || card.fullArt || card.borderColor === "borderless" || card.frameEffects.length || card.promoTypes.length);

// ---------------------------------------------------------------------------
// Pools (mvc/pools.py)
// ---------------------------------------------------------------------------

export function collectorNumberKey(value) {
  const match = /^(\d+)/.exec(value);
  return [match ? Number(match[1]) : 1e9, value];
}

function compareTuples(a, b) {
  for (let i = 0; i < a.length; i++) {
    const x = a[i];
    const y = b[i];
    if (Array.isArray(x)) {
      const c = compareTuples(x, y);
      if (c) return c;
    } else if (x < y) return -1;
    else if (x > y) return 1;
  }
  return 0;
}

const representativeScore = (card) => [
  isSpecialTreatment(card) ? 1 : 0,
  card.variation ? 1 : 0,
  card.nonfoilPrice === null ? 1 : 0,
  collectorNumberKey(card.collectorNumber),
];

export function dedupeRegularCards(cards) {
  const byOracle = new Map();
  for (const card of cards) {
    const current = byOracle.get(card.oracleId);
    if (current === undefined || compareTuples(representativeScore(card), representativeScore(current)) < 0) {
      byOracle.set(card.oracleId, card);
    }
  }
  return [...byOracle.values()];
}

const priceOf = (card, finish) => (finish === "foil" ? card.foilPrice : card.nonfoilPrice);

function imputedValues(cards, finish) {
  const known = cards.map((card) => priceOf(card, finish)).filter((v) => v !== null);
  const fallback = known.length ? median(known) : 0;
  const values = cards.map((card) => priceOf(card, finish) ?? fallback);
  return values.length ? values : [0];
}

export function buildPricePools(cards) {
  const boosterPrints = cards.filter((card) => card.booster);
  const regularCards = dedupeRegularCards(boosterPrints);
  const pools = {
    regular: { nonfoil: {}, foil: {} },
    collector: { nonfoil: {}, foil: {} },
    land: { nonfoil: [], foil: [] },
    boosterPrints,
    regularCards,
  };
  for (const rarity of RARITIES) {
    const regular = regularCards.filter((c) => c.rarity === rarity && !c.isBasicLand);
    const collector = boosterPrints.filter((c) => c.rarity === rarity && !c.isBasicLand);
    for (const finish of ["nonfoil", "foil"]) {
      pools.regular[finish][rarity] = imputedValues(regular.filter((c) => c.finishes.includes(finish)), finish);
      pools.collector[finish][rarity] = imputedValues(collector.filter((c) => c.finishes.includes(finish)), finish);
    }
  }
  const landCards = regularCards.filter((c) => c.isBasicLand || (c.isLand && c.rarity === "common"));
  for (const finish of ["nonfoil", "foil"]) {
    pools.land[finish] = imputedValues(landCards.filter((c) => c.finishes.includes(finish)), finish);
  }
  return pools;
}

export function priceCoverage(cards, finish) {
  const relevant = cards.filter((card) => card.finishes.includes(finish));
  if (!relevant.length) return 0;
  return relevant.filter((card) => priceOf(card, finish) !== null).length / relevant.length;
}

// Booster inference: see `infer_booster_prints` in mvc/pools.py.
const MIN_INFERRED_BOOSTER_PRINTS = 60;
const MAX_NUMBERING_GAP = 3;
const NON_BOOSTER_PROMO_TYPES = new Set([
  "boosterfun", "starterdeck", "promopack", "prerelease", "bundle", "buyabox", "release",
  "datestamped", "stamped", "serialized", "startercollection", "beginnerbox", "themepack",
  "planeswalkerdeck", "intropack", "jumpstart", "gameday", "playpromo", "storechampionship",
  "draftweekend", "convention", "tourney", "judgegift", "wizardsplaynetwork", "league",
  "openhouse", "instore", "setpromo", "event", "giftbox", "commanderparty", "sldbonus",
  "playtest", "welcome", "premiereshop", "fnm", "arenaleague", "headliner",
]);
const VARIANT_FRAME_EFFECTS = new Set(["showcase", "extendedart", "inverted", "etched", "shatteredglass"]);

const plainNumber = (card) => (/^\d+$/.test(card.collectorNumber) ? Number(card.collectorNumber) : null);

const isBoosterVariantOrPromo = (card) =>
  card.promoTypes.some((t) => NON_BOOSTER_PROMO_TYPES.has(t)) ||
  card.frameEffects.some((f) => VARIANT_FRAME_EFFECTS.has(f)) ||
  card.borderColor === "borderless" ||
  (card.fullArt && !card.isBasicLand);

export function inferBoosterPrints(cards) {
  const byNumber = new Map();
  for (const card of cards) {
    const number = plainNumber(card);
    if (number !== null) {
      if (!byNumber.has(number)) byNumber.set(number, []);
      byNumber.get(number).push(card);
    }
  }
  const maxNumber = byNumber.size ? Math.max(...byNumber.keys()) : 0;
  const prints = [];
  let gap = 0;
  for (let number = 1; number <= maxNumber; number++) {
    const atNumber = byNumber.get(number);
    if (atNumber === undefined) {
      if (++gap > MAX_NUMBERING_GAP) break;
      continue;
    }
    const ordinary = atNumber.filter((card) => !isBoosterVariantOrPromo(card));
    if (!ordinary.length) break;
    gap = 0;
    prints.push(...ordinary);
  }
  // Keep Scryfall's order, as the Python list comprehension over `cards` does.
  const keep = new Set(prints);
  const inferred = cards.filter((card) => keep.has(card)).map((card) => ({ ...card, booster: true }));
  return inferred.length >= MIN_INFERRED_BOOSTER_PRINTS ? inferred : [];
}

/** The prints a booster can contain, and whether they were inferred. */
export function boosterPrintsFor(setInfo, cards) {
  const flagged = cards.filter((card) => card.booster);
  if (flagged.length) return { prints: flagged, inferred: false };
  if (setInfo.parent_set_code || !STANDALONE_BOOSTER_TYPES.has(setInfo.set_type)) {
    return { prints: [], inferred: false };
  }
  const prints = inferBoosterPrints(cards);
  return { prints, inferred: prints.length > 0 };
}

// ---------------------------------------------------------------------------
// Simulation (mvc/simulation.py)
// ---------------------------------------------------------------------------

export const practicalCardValue = (value, realizationRate, saleFloor) =>
  value >= saleFloor ? value * realizationRate : 0;

function sampleValue(pools, family, finish, rarity, rng) {
  const values = pools[family][finish][rarity] || [0];
  return values[rng.randbelow(values.length)];
}

function sampleRareSlot(pools, family, finish, rng, mythicProbability) {
  let rarity = rng.random() < mythicProbability ? "mythic" : "rare";
  const values = pools[family][finish][rarity] || [];
  if (!values.length || (values.length === 1 && values[0] === 0)) {
    rarity = rarity === "mythic" ? "rare" : "mythic";
  }
  return sampleValue(pools, family, finish, rarity, rng);
}

function sampleWildcard(pools, family, finish, rng, weights) {
  return sampleValue(pools, family, finish, rng.weightedChoice(RARITIES, weights), rng);
}

const SET_MIX = [[5, 1], [4, 2], [3, 3], [2, 4], [1, 5], [0, 6]];

export function simulateBoosterOnce(pools, product, rng, realizationRate, saleFloor) {
  let gross = 0;
  let practical = 0;
  const add = (value) => {
    gross += value;
    practical += practicalCardValue(value, realizationRate, saleFloor);
  };

  if (product === "draft") {
    const commons = [];
    for (let i = 0; i < 10; i++) {
      const value = sampleValue(pools, "regular", "nonfoil", "common", rng);
      commons.push(value);
      add(value);
    }
    for (let i = 0; i < 3; i++) add(sampleValue(pools, "regular", "nonfoil", "uncommon", rng));
    add(sampleRareSlot(pools, "regular", "nonfoil", rng, 1 / 8));
    add(rng.choice(pools.land.nonfoil));
    if (rng.random() < 1 / 3) {
      const removed = rng.choice(commons);
      gross -= removed;
      practical -= practicalCardValue(removed, realizationRate, saleFloor);
      add(sampleWildcard(pools, "regular", "foil", rng, [0.58, 0.33, 0.075, 0.015]));
    }
  } else if (product === "set") {
    const [commonCount, uncommonCount] = rng.weightedChoice(SET_MIX, [0.35, 0.40, 0.125, 0.07, 0.035, 0.02]);
    for (let i = 0; i < commonCount; i++) add(sampleValue(pools, "regular", "nonfoil", "common", rng));
    for (let i = 0; i < uncommonCount; i++) add(sampleValue(pools, "regular", "nonfoil", "uncommon", rng));
    // Head-turning C/U slot. Python evaluates the rarity before sampling.
    const headTurner = rng.random() < 0.65 ? "uncommon" : "common";
    add(sampleValue(pools, "regular", "nonfoil", headTurner, rng));
    for (let i = 0; i < 2; i++) add(sampleWildcard(pools, "regular", "nonfoil", rng, [0.70, 0.175, 0.105, 0.02]));
    add(sampleRareSlot(pools, "regular", "nonfoil", rng, 1 / 7.4));
    add(sampleWildcard(pools, "regular", "foil", rng, [0.58, 0.33, 0.075, 0.015]));
    const landFinish = rng.random() < 0.15 ? "foil" : "nonfoil";
    add(rng.choice(pools.land[landFinish]));
  } else if (product === "play") {
    for (let i = 0; i < 7; i++) add(sampleValue(pools, "regular", "nonfoil", "common", rng));
    for (let i = 0; i < 3; i++) add(sampleValue(pools, "regular", "nonfoil", "uncommon", rng));
    add(sampleRareSlot(pools, "regular", "nonfoil", rng, 1 / 7));
    const landFinish = rng.random() < 0.20 ? "foil" : "nonfoil";
    add(rng.choice(pools.land[landFinish]));
    add(sampleWildcard(pools, "regular", "nonfoil", rng, [0.171, 0.621, 0.179, 0.029]));
    add(sampleWildcard(pools, "regular", "foil", rng, [0.581, 0.334, 0.073, 0.012]));
  } else if (product === "collector") {
    for (let i = 0; i < 5; i++) add(sampleValue(pools, "collector", "foil", "common", rng));
    for (let i = 0; i < 3; i++) add(sampleValue(pools, "collector", "foil", "uncommon", rng));
    add(rng.choice(pools.land.nonfoil));
    add(sampleRareSlot(pools, "collector", "foil", rng, 1 / 7));
    for (let i = 0; i < 4; i++) add(sampleRareSlot(pools, "collector", "nonfoil", rng, 1 / 7));
    add(sampleWildcard(pools, "collector", "foil", rng, [0.40, 0.30, 0.24, 0.06]));
  } else {
    throw new Error(`Profilo booster sconosciuto: ${product}`);
  }
  return [round4(gross), round4(practical)];
}

export async function simulateProduct(pools, components, units, extraValuePerUnit, realizationRate, saleFloor, seedParts, runs = SIMULATION_RUNS) {
  // str() of each seed part: realization rate and sale floor are Python floats, units an int.
  const seed = await stableSeed([...seedParts, pyRepr(realizationRate), pyRepr(saleFloor), String(units)]);
  const rng = new PyRandom(seed);
  const perBooster = {};
  for (const [product, count] of Object.entries(components)) {
    if (count <= 0) continue;
    const samples = new Array(runs);
    for (let i = 0; i < runs; i++) samples[i] = simulateBoosterOnce(pools, product, rng, realizationRate, saleFloor);
    perBooster[product] = samples;
  }
  const grossSamples = new Array(runs);
  const practicalSamples = new Array(runs);
  const extraGross = extraValuePerUnit * units;
  const extraPractical = practicalCardValue(extraValuePerUnit, realizationRate, saleFloor) * units;
  for (let index = 0; index < runs; index++) {
    let gross = extraGross;
    let practical = extraPractical;
    for (const [product, count] of Object.entries(components)) {
      const distribution = perBooster[product];
      if (!distribution) continue;
      for (let offset = 0; offset < count * units; offset++) {
        const sample = distribution[(index + offset * 997) % runs];
        gross += sample[0];
        practical += sample[1];
      }
    }
    grossSamples[index] = round4(gross);
    practicalSamples[index] = round4(practical);
  }
  return [grossSamples, practicalSamples];
}

// ---------------------------------------------------------------------------
// Evaluation (mvc/evaluation.py)
// ---------------------------------------------------------------------------

export function assessConfidence(productKey, components, coverage) {
  if (coverage < 0.5) return "Insufficiente";
  if (productKey === "fixed") return coverage >= 0.95 ? "Alta" : "Media";
  if ("collector" in components) return "Bassa";
  if (coverage < 0.85) return "Bassa";
  return "Media";
}

/** Short-circuits on low confidence *before* looking at the ratio: load-bearing. */
export function makeVerdict(practicalMean, purchasePrice, chanceBreakEven, confidence) {
  if (confidence === "Insufficiente") {
    return ["DATI INSUFFICIENTI", "Troppi prezzi mancano: il confronto non sarebbe abbastanza affidabile.", "info"];
  }
  if (confidence === "Bassa") {
    return [
      "STIMA SPERIMENTALE",
      "La composizione esatta non è disponibile: usa i numeri come ordine di grandezza, non come consiglio definitivo.",
      "info",
    ];
  }
  const ratio = purchasePrice > 0 ? practicalMean / purchasePrice : Infinity;
  if (ratio >= 1.15 && chanceBreakEven >= 0.45) {
    return ["PREZZO INTERESSANTE", "Il valore pratico atteso supera il prezzo con una probabilità di rientro non trascurabile.", "good"];
  }
  if (ratio >= 1.15) {
    return ["EV POSITIVO, MA SPECULATIVO", "La media è favorevole, ma dipende da pochi colpi importanti e molte aperture restano in perdita.", "warn"];
  }
  if (ratio >= 0.9) {
    return ["ZONA GRIGIA", "Il prezzo è vicino al valore pratico atteso: ha senso soprattutto se ti piace aprire il prodotto.", "warn"];
  }
  return ["NON CONVIENE ECONOMICAMENTE", "Il valore pratico atteso è sensibilmente inferiore al prezzo richiesto.", "bad"];
}

export async function evaluateSimulation({
  setInfo, productKey, components, units, purchasePrice, extraValuePerUnit, realizationRate, saleFloor, pools,
  profileUncertaintyNote = null, boosterInferred = false,
}) {
  const [gross, practical] = await simulateProduct(
    pools, components, units, extraValuePerUnit, realizationRate, saleFloor, [setInfo.code, productKey, APP_VERSION],
  );
  const totalPurchase = purchasePrice * units;
  const grossMean = fmean(gross);
  const practicalMean = fmean(practical);
  const nonfoilCoverage = priceCoverage(pools.boosterPrints, "nonfoil");
  const foilCoverage = priceCoverage(pools.boosterPrints, "foil");
  const needsFoil = Object.keys(components).some((key) => ["play", "set", "collector", "draft"].includes(key));
  const coverage = needsFoil ? Math.min(nonfoilCoverage, foilCoverage) : nonfoilCoverage;
  let confidence = assessConfidence(productKey, components, coverage);
  if (profileUncertaintyNote && !["Insufficiente", "Bassa"].includes(confidence)) confidence = "Bassa";
  const chanceBreakEven = practical.filter((v) => v >= totalPurchase).length / practical.length;
  const chanceHalf = practical.filter((v) => v >= totalPurchase * 0.5).length / practical.length;
  const [verdict, verdictDetail, verdictStyle] = makeVerdict(practicalMean, totalPurchase, chanceBreakEven, confidence);
  const notes = Object.keys(components).filter((key) => key in PROFILE_NOTES).map((key) => PROFILE_NOTES[key]);
  if (profileUncertaintyNote) notes.push(profileUncertaintyNote);
  if (boosterInferred) notes.push(INFERRED_BOOSTER_NOTE);
  return {
    setCode: setInfo.code, setName: setInfo.name, productKey, productLabel: PRODUCT_LABELS[productKey],
    components, units, purchasePrice: totalPurchase,
    grossMean, grossMedian: median(gross), practicalMean, practicalMedian: median(practical),
    p10Practical: quantile(practical, 0.1), p90Practical: quantile(practical, 0.9),
    chanceBreakEven, chanceHalfBack: chanceHalf, edge: practicalMean - totalPurchase,
    ratio: totalPurchase > 0 ? practicalMean / totalPurchase : Infinity,
    coverageNonfoil: nonfoilCoverage, coverageFoil: foilCoverage,
    confidence, verdict, verdictDetail, verdictStyle, profileNotes: notes,
    grossSamples: gross, practicalSamples: practical,
  };
}

export function evaluateFixedProduct({ setInfo, selectedCards, finish, units, purchasePrice, extraValuePerUnit, realizationRate, saleFloor }) {
  const raw = selectedCards.map((card) => priceOf(card, finish));
  const known = raw.filter((v) => v !== null);
  const fallback = known.length ? median(known) : 0;
  const values = raw.map((v) => v ?? fallback);
  const grossPerUnit = pySum(values) + extraValuePerUnit;
  const practicalPerUnit =
    pySum(values.map((v) => practicalCardValue(v, realizationRate, saleFloor))) +
    practicalCardValue(extraValuePerUnit, realizationRate, saleFloor);
  const grossTotal = grossPerUnit * units;
  const practicalTotal = practicalPerUnit * units;
  const totalPurchase = purchasePrice * units;
  const coverage = raw.length ? known.length / raw.length : 0;
  const confidence = assessConfidence("fixed", {}, coverage);
  const chance = practicalTotal >= totalPurchase ? 1 : 0;
  const [verdict, verdictDetail, verdictStyle] = makeVerdict(practicalTotal, totalPurchase, chance, confidence);
  return {
    setCode: setInfo.code, setName: setInfo.name, productKey: "fixed", productLabel: PRODUCT_LABELS.fixed,
    components: {}, units, purchasePrice: totalPurchase,
    grossMean: grossTotal, grossMedian: grossTotal, practicalMean: practicalTotal, practicalMedian: practicalTotal,
    p10Practical: practicalTotal, p90Practical: practicalTotal,
    chanceBreakEven: chance, chanceHalfBack: practicalTotal >= totalPurchase * 0.5 ? 1 : 0,
    edge: practicalTotal - totalPurchase, ratio: totalPurchase > 0 ? practicalTotal / totalPurchase : Infinity,
    coverageNonfoil: finish === "nonfoil" ? coverage : 0, coverageFoil: finish === "foil" ? coverage : 0,
    confidence, verdict, verdictDetail, verdictStyle, profileNotes: [FIXED_PROFILE_NOTE],
    grossSamples: [grossTotal], practicalSamples: [practicalTotal],
  };
}

export function productEra(setInfo) {
  const released = setInfo.released_at || "0000-00-00";
  if (released >= "2024-02-09") return "play";
  if (released >= "2020-09-25") return "set";
  return "draft";
}

export function productOptions(setInfo, hasBoosterCards) {
  if (!hasBoosterCards || setInfo.parent_set_code || !STANDALONE_BOOSTER_TYPES.has(setInfo.set_type)) return ["fixed"];
  const era = productEra(setInfo);
  if (era === "play") return ["play", "collector", "bundle", "gift_bundle", "prerelease", "draft_night", "custom", "fixed"];
  if (era === "set") return ["set", "draft", "collector", "bundle", "gift_bundle", "prerelease", "custom", "fixed"];
  return ["draft", "bundle", "prerelease", "custom", "fixed"];
}

export function defaultComponents(productKey, era) {
  if (["play", "draft", "set", "collector"].includes(productKey)) return { [productKey]: 1 };
  const boxCount = era === "play" ? 9 : era === "set" ? 8 : 10;
  if (productKey === "bundle") return { [era]: boxCount };
  if (productKey === "gift_bundle") return { [era]: boxCount, collector: 1 };
  if (productKey === "prerelease") return { [era === "play" ? "play" : "draft"]: 6 };
  if (productKey === "draft_night") return { play: 12, collector: 1 };
  return {};
}
