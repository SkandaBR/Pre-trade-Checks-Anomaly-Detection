"""Stage 2 (Structured ML): CatBoost Time Horizon anomaly scorer for SUIT-01.

Runs on structured order features **only** (no unstructured text required),
natively handling categorical columns and missing ``product_recommended_horizon_years``.
Trained on a reproducible 70% train / 30% test stratified split and saved to
``models/catboost_suit01.cbm`` for fast offline inference.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from catboost import CatBoostClassifier, Pool
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.model_selection import train_test_split

from src.data.synthetic_horizon import (
    CAT_FEATURES,
    FEATURE_COLUMNS,
    generate_synthetic_horizon_data,
)
from src.schemas import OrderPayload

DEFAULT_MODEL_PATH = Path(__file__).resolve().parent.parent / "models" / "catboost_suit01.cbm"
DEFAULT_METRICS_PATH = (
    Path(__file__).resolve().parent.parent / "models" / "catboost_suit01_metrics.json"
)


def order_to_features(order: OrderPayload) -> pd.DataFrame:
    """Convert an ``OrderPayload`` into a single-row DataFrame matching training schema."""
    prod_h = (
        float(order.product_recommended_horizon_years)
        if order.product_recommended_horizon_years is not None
        else np.nan
    )
    missing = 1 if order.product_recommended_horizon_years is None else 0
    gap = np.nan if missing else round(float(order.client_investment_horizon_years) - prod_h, 2)
    coverage = round(float(order.available_cash_usd) / float(order.notional_usd), 3)

    return pd.DataFrame(
        [
            {
                "product_type": order.product_type,
                "client_risk_profile": order.client_risk_profile,
                "product_risk_rating": order.product_risk_rating,
                "notional_usd": float(order.notional_usd),
                "client_investment_horizon_years": float(order.client_investment_horizon_years),
                "product_recommended_horizon_years": prod_h,
                "horizon_gap_years": gap,
                "product_horizon_missing": missing,
                "available_cash_usd": float(order.available_cash_usd),
                "cash_coverage_ratio": coverage,
            }
        ]
    )[FEATURE_COLUMNS]


def train_and_save_horizon_model(
    n_samples: int = 2000,
    test_size: float = 0.30,
    seed: int = 42,
    model_path: Path | None = None,
    metrics_path: Path | None = None,
) -> dict[str, Any]:
    """Train CatBoost on a 70/30 stratified split and persist model + test metrics."""
    out_model = model_path or DEFAULT_MODEL_PATH
    out_metrics = metrics_path or DEFAULT_METRICS_PATH
    out_model.parent.mkdir(parents=True, exist_ok=True)

    X, y = generate_synthetic_horizon_data(n_samples=n_samples, seed=seed)
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=test_size, random_state=seed, stratify=y
    )

    train_pool = Pool(X_train, y_train, cat_features=CAT_FEATURES)
    test_pool = Pool(X_test, y_test, cat_features=CAT_FEATURES)

    model = CatBoostClassifier(
        iterations=250,
        depth=5,
        learning_rate=0.06,
        loss_function="Logloss",
        eval_metric="AUC",
        random_seed=seed,
        verbose=False,
    )
    model.fit(train_pool, eval_set=test_pool, use_best_model=True)
    model.save_model(str(out_model))

    y_prob = model.predict_proba(test_pool)[:, 1]
    y_pred = (y_prob >= 0.50).astype(int)
    cm = confusion_matrix(y_test, y_pred).tolist()

    metrics: dict[str, Any] = {
        "model": "CatBoostClassifier",
        "scope": "Suitability SUIT-01 Time Horizon (structured features only)",
        "dataset": {
            "total_samples": int(len(X)),
            "train_samples": int(len(X_train)),
            "test_samples": int(len(X_test)),
            "train_ratio": round(1.0 - test_size, 2),
            "test_ratio": round(test_size, 2),
            "positive_rate_train": round(float(y_train.mean()), 4),
            "positive_rate_test": round(float(y_test.mean()), 4),
            "seed": seed,
        },
        "test_metrics": {
            "roc_auc": round(float(roc_auc_score(y_test, y_prob)), 4),
            "accuracy": round(float(accuracy_score(y_test, y_pred)), 4),
            "precision": round(float(precision_score(y_test, y_pred)), 4),
            "recall": round(float(recall_score(y_test, y_pred)), 4),
            "f1": round(float(f1_score(y_test, y_pred)), 4),
            "confusion_matrix": cm,
        },
        "model_path": str(out_model.name),
    }

    out_metrics.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


class CatBoostHorizonScorer:
    """Fast offline inference wrapper around the trained CatBoost SUIT-01 model."""

    def __init__(
        self,
        model_path: Path | None = None,
        flag_threshold: float = 0.50,
    ) -> None:
        self.model_path = model_path or DEFAULT_MODEL_PATH
        self.flag_threshold = flag_threshold
        self._model: CatBoostClassifier | None = None

    def _load(self) -> CatBoostClassifier:
        if self._model is None:
            if not self.model_path.is_file():
                raise FileNotFoundError(
                    f"Trained CatBoost model not found at {self.model_path}. "
                    "Run `python -m src.tabular_scorer` to train it."
                )
            model = CatBoostClassifier()
            model.load_model(str(self.model_path))
            self._model = model
        return self._model

    def score_order(self, order: OrderPayload) -> dict[str, Any]:
        """Return structured anomaly probability and risk band for an order."""
        model = self._load()
        features = order_to_features(order)
        pool = Pool(features, cat_features=CAT_FEATURES)
        prob = float(model.predict_proba(pool)[0, 1])

        if prob >= 0.70:
            risk_band = "HIGH"
        elif prob >= 0.40:
            risk_band = "MEDIUM"
        else:
            risk_band = "LOW"

        return {
            "anomaly_probability": round(prob, 3),
            "flagged": prob >= self.flag_threshold,
            "risk_band": risk_band,
            "threshold": self.flag_threshold,
            "model": "CatBoost SUIT-01",
        }


if __name__ == "__main__":
    summary = train_and_save_horizon_model()
    print(json.dumps(summary, indent=2))
