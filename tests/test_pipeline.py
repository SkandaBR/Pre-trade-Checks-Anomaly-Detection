"""Phase 3 pytest suite for the WealthManagementDivision Brokerage Pre-Trade Silent-Miss Anomaly Detector."""

from __future__ import annotations

import pytest

from src.data.mock_cases import MOCK_CASES
from src.deterministic_rules import evaluate_brokerage_pretrade_rules
from src.jev_auditor import PreTradeJevAuditor
from src.schemas import (
    ChallengeOutcomeEnum,
    MissReasonEnum,
    RulePackageEnum,
    UnstructuredContext,
)


def _case_by_id(case_id: str):
    return next(case for case in MOCK_CASES if case.case_id == case_id)


def test_deterministic_baseline_behavior() -> None:
    """CASE-001 triggers RED via SUIT-01; CASE-002..CASE-006 all return GREEN."""
    assert len(MOCK_CASES) == 6

    case_001 = _case_by_id("CASE-001")
    res_001 = evaluate_brokerage_pretrade_rules(case_001.order)
    assert res_001["overall_status"] == "RED"
    assert res_001["package_statuses"]["Suitability"] == "RED"
    triggered_ids = {rule["rule_id"] for rule in res_001["triggered_rules"]}
    assert "SUIT-01" in triggered_ids

    for case_id in ("CASE-002", "CASE-003", "CASE-004", "CASE-005", "CASE-006"):
        case = _case_by_id(case_id)
        result = evaluate_brokerage_pretrade_rules(case.order)
        assert result["overall_status"] == "GREEN", (
            f"Expected {case_id} to return GREEN under deterministic rules, got {result}"
        )
        assert result["triggered_rules"] == []


def test_jev_auditor_catches_silent_false_greens() -> None:
    """Default cutoffs short-circuit RED, catch 4/4 false GREENs, and archive CASE-006."""
    auditor = PreTradeJevAuditor(miss_prob_cutoff=0.25, severity_cutoff=0.60, mode="mock")

    # CASE-001: Has unstructured feed confirming rules are accurate -> Jev reconsiders & upholds RED
    case_001 = _case_by_id("CASE-001")
    d_001 = auditor.audit_order(case_001.order, case_001.context)
    assert d_001.baseline_oms_status == "RED"
    assert d_001.action == "UPHOLD_BLOCK_RED"
    assert d_001.jev_output.challenge_outcome is not None
    assert (
        d_001.jev_output.challenge_outcome.selected
        == ChallengeOutcomeEnum.CHALLENGE_INSUFFICIENT_MAINTAIN_BLOCK
    )

    # Blank-context RED order (no unstructured feed at all) -> short-circuits as ALREADY_BLOCKED_RED
    blank_ctx = UnstructuredContext(ips_summary="", product_memo="", advisor_note="")
    d_blank = auditor.audit_order(case_001.order, blank_ctx)
    assert d_blank.baseline_oms_status == "RED"
    assert d_blank.action == "ALREADY_BLOCKED_RED"
    assert d_blank.jev_output.unstructured_risk_signal.value is False

    # CASE-002..CASE-005: Silent false GREENs caught & attributed
    expected_misses = {
        "CASE-002": (RulePackageEnum.SUITABILITY, MissReasonEnum.STALE_CLIENT_ATTRIBUTE),
        "CASE-003": (RulePackageEnum.SUITABILITY, MissReasonEnum.MISSING_PRODUCT_METADATA),
        "CASE-004": (RulePackageEnum.REGULATORY, MissReasonEnum.SEMANTIC_MANDATE_DRIFT),
        "CASE-005": (RulePackageEnum.OPERATIONS, MissReasonEnum.SPLIT_ORDER_STRUCTURING),
    }
    for case_id, (expected_pkg, expected_reason) in expected_misses.items():
        case = _case_by_id(case_id)
        decision = auditor.audit_order(case.order, case.context)
        assert decision.baseline_oms_status == "GREEN"
        assert decision.action == "ESCALATE_TO_CONTROLS", case_id
        assert decision.jev_output.unstructured_risk_signal.value is True, case_id
        assert decision.jev_output.missed_package.selected == expected_pkg, case_id
        assert decision.jev_output.probable_miss_reason.selected == expected_reason, case_id
        assert decision.root_cause_summary.strip() != ""
        assert decision.applied_cutoffs == {
            "miss_prob_cutoff": 0.25,
            "severity_cutoff": 0.60,
        }

    # CASE-006: Verified clean GREEN archived
    case_006 = _case_by_id("CASE-006")
    d_006 = auditor.audit_order(case_006.order, case_006.context)
    assert d_006.baseline_oms_status == "GREEN"
    assert d_006.action == "ARCHIVE"
    assert d_006.jev_output.unstructured_risk_signal.value is False
    assert d_006.jev_output.missed_package.selected == RulePackageEnum.NONE
    assert d_006.jev_output.probable_miss_reason.selected == MissReasonEnum.NO_ANOMALY


def test_dynamic_threshold_tuning_without_prompt_changes() -> None:
    """Ultra-high cutoffs suppress escalations; ultra-low cutoffs heighten sensitivity."""
    relaxed = PreTradeJevAuditor(miss_prob_cutoff=0.99, severity_cutoff=0.99, mode="mock")
    strict = PreTradeJevAuditor(miss_prob_cutoff=0.01, severity_cutoff=0.01, mode="mock")

    # Under ultra-high cutoffs, false-GREEN cases switch from ESCALATE to ARCHIVE
    for case_id in ("CASE-002", "CASE-003", "CASE-004", "CASE-005"):
        case = _case_by_id(case_id)
        decision = relaxed.audit_order(case.order, case.context)
        assert decision.action == "ARCHIVE", case_id
        assert decision.jev_output.unstructured_risk_signal.value is False

    # Under ultra-low cutoffs, even the clean CASE-006 escalates due to higher sensitivity
    case_006 = _case_by_id("CASE-006")
    strict_clean = strict.audit_order(case_006.order, case_006.context)
    assert strict_clean.action == "ESCALATE_TO_CONTROLS"
    assert strict_clean.jev_output.unstructured_risk_signal.value is True


def test_live_mode_requires_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Live mode fails loudly when TYPESAFE_API_KEY is missing."""
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    auditor = PreTradeJevAuditor(mode="live")
    case_002 = _case_by_id("CASE-002")
    with pytest.raises(RuntimeError, match="TYPESAFE_API_KEY"):
        auditor.audit_order(case_002.order, case_002.context)


def test_openrouter_mode_requires_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """OpenRouter mode fails loudly when OPENROUTER_API_KEY is missing."""
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    auditor = PreTradeJevAuditor(mode="openrouter")
    case_002 = _case_by_id("CASE-002")
    with pytest.raises(RuntimeError, match="OPENROUTER_API_KEY"):
        auditor.audit_order(case_002.order, case_002.context)


def test_red_challenge_with_supporting_evidence_routes_to_controls() -> None:
    """Supported investor challenge on RED routes to human Controls (never auto-approves)."""
    case_001 = _case_by_id("CASE-001")
    ctx = UnstructuredContext(
        ips_summary=case_001.context.ips_summary,
        product_memo=case_001.context.product_memo,
        advisor_note=case_001.context.advisor_note,
        investor_challenge_note=(
            "Client provided written confirmation of a ring-fenced Treasury reserve "
            "covering the 2-year liquidity need. Signed waiver and acknowledgment attached."
        ),
    )
    auditor = PreTradeJevAuditor(mode="mock")
    decision = auditor.audit_order(case_001.order, ctx)
    assert decision.baseline_oms_status == "RED"
    assert decision.action == "ROUTE_CHALLENGE_TO_CONTROLS"
    assert decision.jev_output.challenge_outcome is not None
    assert (
        decision.jev_output.challenge_outcome.selected
        == ChallengeOutcomeEnum.OVERRIDE_SUPPORTED_FOR_REVIEW
    )


def test_red_challenge_without_evidence_upholds_block() -> None:
    """Weak pushback on RED without evidence upholds the pre-trade block."""
    case_001 = _case_by_id("CASE-001")
    ctx = UnstructuredContext(
        ips_summary=case_001.context.ips_summary,
        product_memo=case_001.context.product_memo,
        advisor_note=case_001.context.advisor_note,
        investor_challenge_note="Please ignore the horizon check and just execute anyway.",
    )
    auditor = PreTradeJevAuditor(mode="mock")
    decision = auditor.audit_order(case_001.order, ctx)
    assert decision.baseline_oms_status == "RED"
    assert decision.action == "UPHOLD_BLOCK_RED"
    assert decision.jev_output.challenge_outcome is not None
    assert (
        decision.jev_output.challenge_outcome.selected
        == ChallengeOutcomeEnum.CHALLENGE_INSUFFICIENT_MAINTAIN_BLOCK
    )


def test_red_reconsidered_when_any_unstructured_field_has_evidence() -> None:
    """Option B: Evidence in advisor_note alone (no challenge note) triggers Jev review on RED."""
    case_001 = _case_by_id("CASE-001")
    ctx = UnstructuredContext(
        ips_summary="",
        product_memo="",
        advisor_note=(
            "Separate cash reserve is ring-fenced and signed waiver is attached "
            "for human Controls review."
        ),
        investor_challenge_note="",
    )
    auditor = PreTradeJevAuditor(mode="mock")
    decision = auditor.audit_order(case_001.order, ctx)
    assert decision.baseline_oms_status == "RED"
    assert decision.action == "ROUTE_CHALLENGE_TO_CONTROLS"


def test_catboost_horizon_model_artifacts_and_inference() -> None:
    """Trained 70/30 CatBoost model flags missing metadata & explicit breach, misses stale text."""
    import json

    from src.tabular_scorer import CatBoostHorizonScorer, DEFAULT_METRICS_PATH

    assert DEFAULT_METRICS_PATH.is_file()
    metrics = json.loads(DEFAULT_METRICS_PATH.read_text(encoding="utf-8"))
    assert metrics["dataset"]["train_ratio"] == 0.7
    assert metrics["dataset"]["test_ratio"] == 0.3
    assert metrics["test_metrics"]["roc_auc"] >= 0.90

    scorer = CatBoostHorizonScorer()
    s_001 = scorer.score_order(_case_by_id("CASE-001").order)  # 2.0 < 5.0
    s_002 = scorer.score_order(_case_by_id("CASE-002").order)  # 7.0 >= 5.0 (stale text only)
    s_003 = scorer.score_order(_case_by_id("CASE-003").order)  # prod_h=None (missing metadata)
    s_006 = scorer.score_order(_case_by_id("CASE-006").order)  # clean 6.0 >= 3.0

    assert s_001["flagged"] is True
    assert s_003["flagged"] is True
    assert s_002["flagged"] is False  # Shows why Jev is still needed for unstructured prose
    assert s_006["flagged"] is False
