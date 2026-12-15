// The JS model must reproduce the Python golden snapshot exactly.
// Run: node --test web/tests
//
// Same fixture, same parameters, same seeds as tests/support.py build_snapshot().
// A failure here means the browser app would tell a user something different
// from the Python model for the same inputs.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";

import * as m from "../js/model.js";

const FIXTURES = new URL("../../tests/fixtures/", import.meta.url);
const load = (name) => JSON.parse(readFileSync(new URL(name, FIXTURES), "utf8"));

const golden = load("valuation_golden.json");
const setInfo = load("sets.json").find((s) => s.code === "blb");
const cards = m.parseCards(load("blb_cards.json"));
const PARAMS = { units: 2, purchasePrice: 5.0, extraValuePerUnit: 1.5, realizationRate: 0.75, saleFloor: 1.0 };

async function digest(samples) {
  return {
    n: samples.length,
    sha256: await m.sha256Hex(samples.map(m.pyRepr).join(",")),
    first5: samples.slice(0, 5),
    last5: samples.slice(-5),
  };
}

async function payload(r) {
  return {
    chance_break_even: r.chanceBreakEven, chance_half_back: r.chanceHalfBack, components: r.components,
    confidence: r.confidence, coverage_foil: r.coverageFoil, coverage_nonfoil: r.coverageNonfoil, edge: r.edge,
    gross_mean: r.grossMean, gross_median: r.grossMedian, gross_samples: await digest(r.grossSamples),
    p10_practical: r.p10Practical, p90_practical: r.p90Practical, practical_mean: r.practicalMean,
    practical_median: r.practicalMedian, practical_samples: await digest(r.practicalSamples),
    product_key: r.productKey, product_label: r.productLabel, profile_notes: r.profileNotes,
    purchase_price: r.purchasePrice, ratio: r.ratio, set_code: r.setCode, set_name: r.setName, units: r.units,
    verdict: r.verdict, verdict_detail: r.verdictDetail, verdict_style: r.verdictStyle,
  };
}

const boosterCards = cards.filter((c) => c.booster);
const pools = m.buildPricePools(boosterCards);
const era = m.productEra(setInfo);

test("pools and options match", () => {
  assert.equal(cards.length, golden.cards_parsed);
  assert.equal(boosterCards.length, golden.booster_cards);
  assert.equal(m.dedupeRegularCards(boosterCards).length, golden.deduped);
  assert.equal(era, golden.era);
  assert.deepEqual(m.productOptions(setInfo, true), golden.options);
  for (const family of ["regular", "collector"]) {
    for (const finish of ["nonfoil", "foil"]) {
      for (const [rarity, size] of Object.entries(golden.pool_sizes[family][finish])) {
        assert.equal(pools[family][finish][rarity].length, size, `${family}/${finish}/${rarity}`);
      }
    }
  }
  assert.equal(pools.land.nonfoil.length, golden.land_pool.nonfoil);
  assert.equal(pools.land.foil.length, golden.land_pool.foil);
});

for (const productKey of ["play", "collector", "bundle", "gift_bundle", "prerelease", "draft_night"]) {
  test(`simulation ${productKey} is byte-identical to Python`, async () => {
    const result = await m.evaluateSimulation({
      setInfo, productKey, components: m.defaultComponents(productKey, era), pools, ...PARAMS,
    });
    assert.deepEqual(await payload(result), golden.evaluations[productKey]);
  });
}

test("custom product with an uncertainty note is byte-identical to Python", async () => {
  const result = await m.evaluateSimulation({
    setInfo, productKey: "custom", components: { play: 3, collector: 1 }, pools,
    profileUncertaintyNote: "nota di test", ...PARAMS,
  });
  assert.deepEqual(await payload(result), golden.evaluations.custom_with_note);
});

for (const finish of ["nonfoil", "foil"]) {
  test(`fixed product ${finish} is identical to Python`, async () => {
    const selection = [...cards]
      .sort((a, b) => (a.name < b.name ? -1 : a.name > b.name ? 1 : a.collectorNumber < b.collectorNumber ? -1 : a.collectorNumber > b.collectorNumber ? 1 : 0))
      .slice(0, 12);
    const result = m.evaluateFixedProduct({ setInfo, selectedCards: selection, finish, ...PARAMS });
    assert.deepEqual(await payload(result), golden.evaluations[`fixed_${finish}`]);
  });
}

test("draft and set profiles run (not in the golden, so no Python reference)", async () => {
  for (const product of ["draft", "set"]) {
    const result = await m.evaluateSimulation({ setInfo, productKey: product, components: { [product]: 1 }, pools, ...PARAMS });
    assert.equal(result.practicalSamples.length, m.SIMULATION_RUNS);
  }
});

test("booster inference reproduces Scryfall's flags on BLB", () => {
  const stripped = cards.map((c) => ({ ...c, booster: false }));
  const inferred = m.inferBoosterPrints(stripped);
  assert.deepEqual(new Set(inferred.map((c) => c.id)), new Set(boosterCards.map((c) => c.id)));
  const tagged = stripped.map((c) => (["1", "2", "40"].includes(c.collectorNumber) ? { ...c, promoTypes: ["franchisetag"] } : c));
  assert.equal(m.inferBoosterPrints(tagged).length, boosterCards.length);
  assert.deepEqual(m.boosterPrintsFor({ set_type: "commander", parent_set_code: null }, stripped), { prints: [], inferred: false });
  assert.deepEqual(m.boosterPrintsFor({ set_type: "expansion", parent_set_code: "blb" }, stripped), { prints: [], inferred: false });
});

test("low confidence never becomes a buy signal", () => {
  for (const confidence of ["Bassa", "Insufficiente"]) {
    assert.equal(m.makeVerdict(100, 1, 1, confidence)[2], "info");
  }
});

test("python numerics", () => {
  assert.equal(m.pyRepr(1), "1.0");
  assert.equal(m.pyRepr(0.75), "0.75");
  assert.equal(m.pyRepr(0.00005), "5e-05");
  assert.equal(m.pySum([0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1, 0.1]), 1.0);
  assert.equal(m.fsum([0.1, 0.2, 0.3]), 0.6);
  assert.equal(m.round4(0.03125), 0.0312);
  // Python: random.Random(42).random() == 0.6394267984578837
  assert.equal(new m.PyRandom(42).random(), 0.6394267984578837);
});
