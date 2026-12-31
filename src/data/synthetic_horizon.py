"""Synthetic structured dataset generator for SUIT-01 Time Horizon CatBoost training.

Strictly institution-agnostic and deterministic (fixed seed). Generates tabular
brokerage orders representing:
1. Clean aligned Time Horizon orders (label = 0)
2. Horizon mismatches & tight borderline buffers (label = 1)
3. Missing product-master horizon metadata on cyclical/high-risk products (label = 1)
4. Stale/suspicious horizon-risk combinations (label = 1)
"""

from __future__ import annotations

import numpy as np
import pandas as pd

PRODUCT_TYPES = ("Mutual_Fund", "Structured_Note", "Equity", "Private_Credit", "Treasury")
CLIENT_PROFILES = ("Conservative", "Moderate", "Aggressive")
PRODUCT_RATINGS = ("Low", "Medium", "High")

FEATURE_COLUMNS = [
    "product_type",
    "client_risk_profile",
    "product_risk_rating",
    "notional_usd",
    "client_investment_horizon_years",
    "product_recommended_horizon_years",
    "horizon_gap_years",
    "product_horizon_missing",
    "available_cash_usd",
    "cash_coverage_ratio",
]

CAT_FEATURES = ["product_type", "client_risk_profile", "product_risk_rating"]


def generate_synthetic_horizon_data(
    n_samples: int = 2000,
    seed: int = 42,
) -> tuple[pd.DataFrame, pd.Series]:
    """Return ``(X, y)`` synthetic structured orders for SUIT-01 anomaly scoring."""
    rng = np.random.default_rng(seed)

    product_type = rng.choice(
        PRODUCT_TYPES, size=n_samples, p=[0.42, 0.20, 0.18, 0.10, 0.10]
    )
    client_risk = rng.choice(CLIENT_PROFILES, size=n_samples, p=[0.30, 0.45, 0.25])

    # Assign realistic product risk ratings conditioned on product type
    product_risk = np.empty(n_samples, dtype=object)
    product_horizon = np.zeros(n_samples, dtype=float)
    for i, pt in enumerate(product_type):
        if pt == "Treasury":
            product_risk[i] = "Low"
            product_horizon[i] = rng.choice([0.25, 0.5, 1.0])
        elif pt == "Mutual_Fund":
            product_risk[i] = rng.choice(PRODUCT_RATINGS, p=[0.20, 0.50, 0.30])
            product_horizon[i] = rng.choice([1.0, 3.0, 5.0, 7.0])
        elif pt == "Structured_Note":
            product_risk[i] = rng.choice(["Medium", "High"], p=[0.40, 0.60])
            product_horizon[i] = rng.choice([2.0, 3.0, 5.0])
        elif pt == "Private_Credit":
            product_risk[i] = rng.choice(["Medium", "High"], p=[0.30, 0.70])
            product_horizon[i] = rng.choice([3.0, 5.0, 7.0])
        else:  # Equity
            product_risk[i] = rng.choice(["Medium", "High"], p=[0.55, 0.45])
            product_horizon[i] = rng.choice([3.0, 5.0])

    # Simulate client horizon (years)
    client_horizon = np.round(rng.uniform(0.5, 10.0, size=n_samples), 2)

    # Simulate missing Product Master horizon metadata (~14% on non-Treasury products)
    missing_mask = (product_type != "Treasury") & (rng.random(size=n_samples) < 0.14)
    observed_product_horizon = product_horizon.copy()
    observed_product_horizon[missing_mask] = np.nan

    # Simulate notionals and cash coverage
    notional_usd = np.round(rng.uniform(10_000.0, 290_000.0, size=n_samples), 2)
    coverage_mult = rng.uniform(0.85, 4.0, size=n_samples)
    available_cash_usd = np.round(notional_usd * coverage_mult, 2)
    cash_coverage_ratio = np.round(available_cash_usd / notional_usd, 3)

    horizon_gap = np.where(
        missing_mask,
        np.nan,
        np.round(client_horizon - observed_product_horizon, 2),
    )

    # Construct realistic noisy anomaly labels (1 = warrants Controls/horizon review)
    risk_score = np.zeros(n_samples, dtype=float)
    # 1. Explicit horizon mismatch (strongest signal)
    explicit_breach = (~missing_mask) & (client_horizon < product_horizon)
    risk_score += np.where(explicit_breach, 3.2, 0.0)

    # 2. Missing product horizon metadata (classic silent false-GREEN trap)
    risk_score += np.where(missing_mask, 2.4, 0.0)
    risk_score += np.where(missing_mask & (client_horizon <= 3.5), 1.0, 0.0)

    # 3. Tight borderline horizon buffer on higher-risk products
    tight_buffer = (
        (~missing_mask)
        & (horizon_gap >= 0.0)
        & (horizon_gap <= 0.75)
        & (product_risk != "Low")
    )
    risk_score += np.where(tight_buffer, 1.5, 0.0)

    # 4. Suspicious risk-profile vs. product-risk combination
    risk_mismatch = (
        ((client_risk == "Conservative") & (product_risk == "High"))
        | ((client_risk == "Moderate") & (product_risk == "High") & (client_horizon <= 5.5))
    )
    risk_score += np.where(risk_mismatch, 1.6, 0.0)

    # 5. Near-threshold notional structuring pressure
    risk_score += np.where((notional_usd >= 220_000) & (notional_usd < 250_000), 0.7, 0.0)

    # 6. Realistic label noise (~5% ambiguity to mimic human Controls judgment)
    logit = risk_score - 1.9 + rng.normal(0.0, 0.55, size=n_samples)
    prob = 1.0 / (1.0 + np.exp(-logit))
    y = pd.Series((prob >= 0.50).astype(int), name="horizon_anomaly")

    X = pd.DataFrame(
        {
            "product_type": product_type,
            "client_risk_profile": client_risk,
            "product_risk_rating": product_risk,
            "notional_usd": notional_usd,
            "client_investment_horizon_years": client_horizon,
            "product_recommended_horizon_years": observed_product_horizon,
            "horizon_gap_years": horizon_gap,
            "product_horizon_missing": missing_mask.astype(int),
            "available_cash_usd": available_cash_usd,
            "cash_coverage_ratio": cash_coverage_ratio,
        }
    )[FEATURE_COLUMNS]

    return X, y
