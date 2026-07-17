# -*- coding: utf-8 -*-
"""Magic Value Calculator.

Estimates the expected singles value of sealed Magic: The Gathering products
from Scryfall card prices. Scryfall does not publish sealed-product SKUs or
collation odds, so every result also carries an explicit confidence level and
the UI clearly separates sourced data from model assumptions.

Layering, from the bottom up — each module imports only from the ones above it:

    models      dataclasses, constants, Italian labels
    scryfall    HTTP client, rate limiting, fetching, caching, parsing
    pools       per-rarity/finish price pools, imputation, coverage
    simulation  slot profiles and the Monte Carlo runs
    evaluation  confidence, verdicts, the two evaluation paths
    ui          theme, formatting, rendering
"""
