"""Stage 1: Deterministic Wealth Management Division brokerage pre-trade rule packages.

Current implementation scope:
- **Suitability** — **Active:** ``SUIT-01`` (Investment Time Horizon validation only).
  Other Suitability checks (risk profile, liquidity, complexity, concentration) are
  planned for future iterations.
- **Regulatory** — *Planned placeholder* (returns ``GREEN`` until future checks are added).
- **Operations** — *Planned placeholder* (returns ``GREEN`` until future checks are added).

Returns per-package traffic lights (``GREEN`` / ``AMBER`` / ``RED``), triggered
rule IDs with explanations, package coverage metadata, and rolled-up ``overall_status``.
"""

from __future__ import annotations

from typing import Any

from src.schemas import OrderPayload, PreTradeTrafficLight

SUPERVISORY_NOTIONAL_LIMIT_USD = 250_000.0

_SEVERITY_RANK: dict[str, int] = {
    PreTradeTrafficLight.GREEN.value: 0,
    PreTradeTrafficLight.AMBER.value: 1,
    PreTradeTrafficLight.RED.value: 2,
}


def _worst_status(*statuses: str) -> str:
    return max(statuses, key=lambda s: _SEVERITY_RANK[s])


def evaluate_brokerage_pretrade_rules(order: OrderPayload) -> dict[str, Any]:
    """Run active deterministic brokerage checks and return traffic-light outcomes.

    Only ``Suitability -> SUIT-01 (Investment Time Horizon)`` is currently enforced.
    Additional Suitability, Regulatory, and Operations rules will be plugged into
    their respective sections below in future iterations.
    """
    package_statuses: dict[str, str] = {
        "Suitability": PreTradeTrafficLight.GREEN.value,
        "Regulatory": PreTradeTrafficLight.GREEN.value,
        "Operations": PreTradeTrafficLight.GREEN.value,
    }
    package_coverage: dict[str, str] = {
        "Suitability": "active: SUIT-01 Time Horizon only (other checks planned)",
        "Regulatory": "planned (not yet implemented)",
        "Operations": "planned (not yet implemented)",
    }
    triggered_rules: list[dict[str, str]] = []

    # ── Suitability Package — Active: SUIT-01 (Investment Time Horizon) ──────
    # If product_recommended_horizon_years is None, SUIT-01 cannot fire and
    # passes as GREEN (demonstrating the missing-metadata blind spot).
    if (
        order.product_recommended_horizon_years is not None
        and order.client_investment_horizon_years
        < order.product_recommended_horizon_years
    ):
        package_statuses["Suitability"] = _worst_status(
            package_statuses["Suitability"], PreTradeTrafficLight.RED.value
        )
        triggered_rules.append(
            {
                "rule_id": "SUIT-01",
                "package": "Suitability",
                "status": PreTradeTrafficLight.RED.value,
                "reason": (
                    f"Horizon mismatch: client horizon "
                    f"({order.client_investment_horizon_years}y) < product recommended "
                    f"horizon ({order.product_recommended_horizon_years}y)"
                ),
            }
        )

    # ── Suitability Package — Planned (risk profile, liquidity, complexity) ──
    # Future checks will plug in here.

    # ── Regulatory Package — Planned (restricted issuer, cross-border, MNPI) ─
    # Future checks will plug in here.

    # ── Operations Package — Planned (buying power, cut-off, lot sizes, SSI) ─
    # Future checks will plug in here.

    overall_status = _worst_status(*package_statuses.values())
    return {
        "order_id": order.order_id,
        "package_statuses": package_statuses,
        "package_coverage": package_coverage,
        "triggered_rules": triggered_rules,
        "overall_status": overall_status,
    }
