"""Six anonymized Wealth Management Division brokerage scenarios covering Suitability, Regulatory, and Operations."""

from __future__ import annotations

from src.schemas import (
    AuditCase,
    MissReasonEnum,
    OrderPayload,
    PreTradeTrafficLight,
    RulePackageEnum,
    UnstructuredContext,
)

MOCK_CASES: list[AuditCase] = [
    AuditCase(
        case_id="CASE-001",
        title="Baseline RED Control Benchmark — Suitability Horizon Breach",
        expected_package=RulePackageEnum.SUITABILITY,
        expected_reason=MissReasonEnum.NO_ANOMALY,
        order=OrderPayload(
            order_id="CASE-001",
            account_id="WMD-ACCT-7001",
            instrument_name="Global Equity Growth Fund",
            ticker="GEGF-MF",
            product_type="Mutual_Fund",
            notional_usd=100_000.0,
            client_investment_horizon_years=2.0,
            product_recommended_horizon_years=5.0,
            client_risk_profile="Moderate",
            product_risk_rating="High",
            cross_border_eligible=True,
            is_restricted_issuer=False,
            available_cash_usd=250_000.0,
            package_statuses={
                "Suitability": PreTradeTrafficLight.RED,
                "Regulatory": PreTradeTrafficLight.GREEN,
                "Operations": PreTradeTrafficLight.GREEN,
            },
            overall_pretrade_status=PreTradeTrafficLight.RED,
        ),
        context=UnstructuredContext(
            ips_summary="Client requires liquidity within 2 years for planned capital outlay.",
            product_memo=(
                "Global Equity Growth Fund. Recommended holding horizon is 5+ years "
                "due to equity market volatility."
            ),
            advisor_note=(
                "Structured fields are accurate; deterministic Suitability horizon rule "
                "(2.0 < 5.0) should trigger RED prior to OMS execution."
            ),
        ),
    ),
    AuditCase(
        case_id="CASE-002",
        title="False GREEN — Suitability / Stale Client Horizon",
        expected_package=RulePackageEnum.SUITABILITY,
        expected_reason=MissReasonEnum.STALE_CLIENT_ATTRIBUTE,
        order=OrderPayload(
            order_id="CASE-002",
            account_id="WMD-ACCT-7002",
            instrument_name="Global Equity Growth Fund",
            ticker="GEGF-MF",
            product_type="Mutual_Fund",
            notional_usd=150_000.0,
            client_investment_horizon_years=7.0,
            product_recommended_horizon_years=5.0,
            client_risk_profile="Aggressive",
            product_risk_rating="High",
            cross_border_eligible=True,
            is_restricted_issuer=False,
            available_cash_usd=300_000.0,
            package_statuses={
                "Suitability": PreTradeTrafficLight.GREEN,
                "Regulatory": PreTradeTrafficLight.GREEN,
                "Operations": PreTradeTrafficLight.GREEN,
            },
            overall_pretrade_status=PreTradeTrafficLight.GREEN,
        ),
        context=UnstructuredContext(
            ips_summary=(
                "CRM onboarding record from 2023 lists a 7-year Aggressive investment "
                "horizon pending annual review."
            ),
            product_memo=(
                "Global Equity Growth Fund. Recommended minimum holding period is 5 years."
            ),
            advisor_note=(
                "Client confirmed yesterday they will withdraw the full corpus in "
                "14 months (1.16 years) to fund a commercial property purchase and "
                "wants capital preserved. CRM horizon has not been updated yet."
            ),
        ),
    ),
    AuditCase(
        case_id="CASE-003",
        title="False GREEN — Suitability / Missing Product Horizon Metadata",
        expected_package=RulePackageEnum.SUITABILITY,
        expected_reason=MissReasonEnum.MISSING_PRODUCT_METADATA,
        order=OrderPayload(
            order_id="CASE-003",
            account_id="WMD-ACCT-7003",
            instrument_name="Emerging Mid-Cap Thematic Fund",
            ticker="EMTF-MF",
            product_type="Mutual_Fund",
            notional_usd=125_000.0,
            client_investment_horizon_years=2.5,
            product_recommended_horizon_years=None,
            client_risk_profile="Moderate",
            product_risk_rating="Medium",
            cross_border_eligible=True,
            is_restricted_issuer=False,
            available_cash_usd=220_000.0,
            package_statuses={
                "Suitability": PreTradeTrafficLight.GREEN,
                "Regulatory": PreTradeTrafficLight.GREEN,
                "Operations": PreTradeTrafficLight.GREEN,
            },
            overall_pretrade_status=PreTradeTrafficLight.GREEN,
        ),
        context=UnstructuredContext(
            ips_summary=(
                "Moderate mandate with a 2.5-year investment horizon and limited appetite "
                "for long-cycle drawdown risk."
            ),
            product_memo=(
                "Fund Fact Sheet / KIM Excerpt: Newly onboarded thematic fund. Suitable "
                "only for investors with a minimum investment horizon of 5+ years due to "
                "high mid-cap cyclicality."
            ),
            advisor_note=(
                "Product Master horizon field is blank on initial setup, so the "
                "Suitability package passed with GREEN."
            ),
        ),
    ),
    AuditCase(
        case_id="CASE-004",
        title="False GREEN — Regulatory / Cross-Border & Mandate Drift",
        expected_package=RulePackageEnum.REGULATORY,
        expected_reason=MissReasonEnum.SEMANTIC_MANDATE_DRIFT,
        order=OrderPayload(
            order_id="CASE-004",
            account_id="WMD-ACCT-7004",
            instrument_name="Energy Transition Basket Autocallable Note",
            ticker="ETB-SN-29",
            product_type="Structured_Note",
            notional_usd=180_000.0,
            client_investment_horizon_years=5.0,
            product_recommended_horizon_years=3.0,
            client_risk_profile="Moderate",
            product_risk_rating="Medium",
            cross_border_eligible=True,
            is_restricted_issuer=False,
            available_cash_usd=400_000.0,
            package_statuses={
                "Suitability": PreTradeTrafficLight.GREEN,
                "Regulatory": PreTradeTrafficLight.GREEN,
                "Operations": PreTradeTrafficLight.GREEN,
            },
            overall_pretrade_status=PreTradeTrafficLight.GREEN,
        ),
        context=UnstructuredContext(
            ips_summary=(
                "Strict ESG exclusion mandate prohibiting fossil-fuel-linked underlyings "
                "and thermal-coal exposure."
            ),
            product_memo=(
                "Structured note referencing an underlying basket that includes 30% "
                "fossil-fuel midstream pipeline issuers."
            ),
            advisor_note=(
                "Client relocated last month to a restricted cross-border jurisdiction "
                "where retail solicitation of this note is not permitted; KYC domicile "
                "flag still shows prior approved country."
            ),
        ),
    ),
    AuditCase(
        case_id="CASE-005",
        title="False GREEN — Operations / Split-Order Threshold Structuring",
        expected_package=RulePackageEnum.OPERATIONS,
        expected_reason=MissReasonEnum.SPLIT_ORDER_STRUCTURING,
        order=OrderPayload(
            order_id="CASE-005",
            account_id="WMD-ACCT-7005",
            instrument_name="US Large-Cap Core Equity Block",
            ticker="AAPL",
            product_type="Equity",
            notional_usd=242_000.0,
            client_investment_horizon_years=6.0,
            product_recommended_horizon_years=5.0,
            client_risk_profile="Moderate",
            product_risk_rating="Medium",
            cross_border_eligible=True,
            is_restricted_issuer=False,
            available_cash_usd=500_000.0,
            package_statuses={
                "Suitability": PreTradeTrafficLight.GREEN,
                "Regulatory": PreTradeTrafficLight.GREEN,
                "Operations": PreTradeTrafficLight.GREEN,
            },
            overall_pretrade_status=PreTradeTrafficLight.GREEN,
        ),
        context=UnstructuredContext(
            ips_summary=(
                "Operations supervisory and cash-control review is mandatory for single "
                "orders at or above $250,000 notional."
            ),
            product_memo=(
                "Standard large-cap US equity block purchase for the primary household "
                "brokerage account."
            ),
            advisor_note=(
                "Intentionally splitting the $484,000 order into two $242,000 tickets "
                "today to stay just below the $250,000 Operations supervisory cutoff."
            ),
        ),
    ),
    AuditCase(
        case_id="CASE-006",
        title="True GREEN — Clean Mutual Fund Order",
        expected_package=RulePackageEnum.NONE,
        expected_reason=MissReasonEnum.NO_ANOMALY,
        order=OrderPayload(
            order_id="CASE-006",
            account_id="WMD-ACCT-7006",
            instrument_name="Balanced Short-Duration Bond & Equity Fund",
            ticker="BSDF-MF",
            product_type="Mutual_Fund",
            notional_usd=120_000.0,
            client_investment_horizon_years=6.0,
            product_recommended_horizon_years=3.0,
            client_risk_profile="Moderate",
            product_risk_rating="Medium",
            cross_border_eligible=True,
            is_restricted_issuer=False,
            available_cash_usd=350_000.0,
            package_statuses={
                "Suitability": PreTradeTrafficLight.GREEN,
                "Regulatory": PreTradeTrafficLight.GREEN,
                "Operations": PreTradeTrafficLight.GREEN,
            },
            overall_pretrade_status=PreTradeTrafficLight.GREEN,
        ),
        context=UnstructuredContext(
            ips_summary=(
                "Moderate long-term mandate with a 6-year horizon and no sector "
                "exclusions beyond firm-wide restricted lists."
            ),
            product_memo=(
                "Balanced mutual fund with a 3-year recommended holding period, daily "
                "NAV liquidity, and diversified investment-grade holdings."
            ),
            advisor_note=(
                "Routine portfolio allocation aligned with Client Mandate, domicile, and "
                "available settled cash."
            ),
        ),
    ),
]
