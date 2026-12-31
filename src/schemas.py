"""Pydantic v2 data contracts aligned with Wealth Management Division Brokerage Pre-Trade Control Packages."""

from __future__ import annotations

from enum import Enum
from typing import Generic, Literal, Optional, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class RulePackageEnum(str, Enum):
    """The three real-world Wealth Management Division brokerage pre-trade control packages (plus None)."""

    SUITABILITY = "Suitability"
    REGULATORY = "Regulatory"
    OPERATIONS = "Operations"
    NONE = "None"


class PreTradeTrafficLight(str, Enum):
    """Traffic-light outcomes emitted by deterministic pre-trade packages."""

    GREEN = "GREEN"
    AMBER = "AMBER"
    RED = "RED"


class MissReasonEnum(str, Enum):
    """Strict 5-class Jev Choice enum for silent-miss root causes."""

    NO_ANOMALY = "No_Anomaly"
    STALE_CLIENT_ATTRIBUTE = "Stale_Client_Attribute"
    MISSING_PRODUCT_METADATA = "Missing_Product_Metadata"
    SEMANTIC_MANDATE_DRIFT = "Semantic_Mandate_Drift"
    SPLIT_ORDER_STRUCTURING = "Split_Order_Structuring"


class ChallengeOutcomeEnum(str, Enum):
    """Jev Choice enum for evaluating investor challenges against RED/AMBER blocks."""

    NO_CHALLENGE = "No_Challenge"
    OVERRIDE_SUPPORTED_FOR_REVIEW = "Override_Supported_For_Review"
    CHALLENGE_INSUFFICIENT_MAINTAIN_BLOCK = "Challenge_Insufficient_Maintain_Block"
    DATA_CORRECTION_REQUIRED = "Data_Correction_Required"


class OrderPayload(BaseModel):
    """Structured brokerage order fields evaluated by deterministic rule packages."""

    order_id: str
    account_id: str
    instrument_name: str
    ticker: str
    product_type: Literal[
        "Mutual_Fund", "Structured_Note", "Equity", "Private_Credit", "Treasury"
    ]
    notional_usd: float = Field(..., gt=0)
    client_investment_horizon_years: float = Field(..., ge=0)
    product_recommended_horizon_years: Optional[float] = Field(default=None, ge=0)
    client_risk_profile: Literal["Conservative", "Moderate", "Aggressive"]
    product_risk_rating: Literal["Low", "Medium", "High"]
    cross_border_eligible: bool
    is_restricted_issuer: bool
    available_cash_usd: float = Field(..., ge=0)
    package_statuses: dict[str, PreTradeTrafficLight]
    overall_pretrade_status: PreTradeTrafficLight


class UnstructuredContext(BaseModel):
    """Unstructured documents accompanying an order for semantic reconciliation."""

    ips_summary: str
    product_memo: str
    advisor_note: str
    investor_challenge_note: str = ""


class NoulResult(BaseModel):
    """Jev Noul primitive: boolean judgment paired with its calibrated probability."""

    value: bool
    probability: float = Field(..., ge=0.0, le=1.0)


class ChoiceResult(BaseModel, Generic[T]):
    """Jev Choice primitive: selected enum class and confidence."""

    selected: T
    confidence: float = Field(..., ge=0.0, le=1.0)


class JevAuditOutput(BaseModel):
    """Combined typed output from the TypeSafe Jev System-One gate."""

    unstructured_risk_signal: NoulResult
    missed_package: ChoiceResult[RulePackageEnum]
    probable_miss_reason: ChoiceResult[MissReasonEnum]
    severity_rank: float = Field(..., ge=0.0, le=1.0)
    challenge_outcome: Optional[ChoiceResult[ChallengeOutcomeEnum]] = None


class AuditDecision(BaseModel):
    """Final shadow-audit routing decision and explainability snapshot."""

    order_id: str
    baseline_oms_status: str
    jev_output: JevAuditOutput
    action: Literal[
        "ARCHIVE",
        "ESCALATE_TO_CONTROLS",
        "ALREADY_BLOCKED_RED",
        "ROUTE_CHALLENGE_TO_CONTROLS",
        "UPHOLD_BLOCK_RED",
    ]
    applied_cutoffs: dict[str, float]
    root_cause_summary: str


class AuditCase(BaseModel):
    """Helper container bundling a brokerage order, context, and expected outcome."""

    case_id: str
    title: str
    expected_package: RulePackageEnum
    expected_reason: MissReasonEnum
    order: OrderPayload
    context: UnstructuredContext
