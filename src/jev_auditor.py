"""Stage 2: TypeSafe Jev System-One shadow-audit gate for brokerage pre-trade checks.

Inspects ``GREEN`` (and ``AMBER``) orders against unstructured context (Fund Fact Sheets,
Client Mandate summaries, term sheets, advisor notes) to detect silent false-``GREEN`` breaches across
the **Suitability**, **Regulatory**, and **Operations** packages.

Short-circuits on deterministic ``RED`` orders because the pre-trade engine already
blocked the breach prior to OMS routing.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import re
import urllib.error
import urllib.request
from typing import Any, Literal


def _load_dotenv(env_path: Path | None = None) -> None:
    """Minimal zero-dependency .env loader (does not overwrite existing env vars)."""
    path = env_path or Path(__file__).resolve().parent.parent / ".env"
    if not path.is_file():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and value:
            os.environ.setdefault(key, value)


_load_dotenv()

from src.deterministic_rules import (
    SUPERVISORY_NOTIONAL_LIMIT_USD,
    evaluate_brokerage_pretrade_rules,
)
from src.schemas import (
    AuditDecision,
    ChallengeOutcomeEnum,
    ChoiceResult,
    JevAuditOutput,
    MissReasonEnum,
    NoulResult,
    OrderPayload,
    PreTradeTrafficLight,
    RulePackageEnum,
    UnstructuredContext,
)


def _extract_horizon_years(text: str) -> float | None:
    """Extract a minimum horizon in years from unstructured product memo text."""
    match = re.search(r"(\d+(?:\.\d+)?)\s*\+?\s*(?:year|yr)", text.lower())
    if match:
        return float(match.group(1))
    return None


def _extract_months_as_years(text: str) -> float | None:
    """Extract a short-term horizon stated in months and convert to years."""
    match = re.search(r"(\d+(?:\.\d+)?)\s*months?", text.lower())
    if match:
        return float(match.group(1)) / 12.0
    return None


def _match_count(text: str, keywords: tuple[str, ...]) -> int:
    lowered = text.lower()
    return sum(1 for kw in keywords if kw in lowered)


class PreTradeJevAuditor:
    """Shadow-audits brokerage orders using TypeSafe Jev ``Noul``/``Choice``/``Score``."""

    def __init__(
        self,
        miss_prob_cutoff: float = 0.25,
        severity_cutoff: float = 0.60,
        mode: str | None = None,
    ) -> None:
        self.miss_prob_cutoff = miss_prob_cutoff
        self.severity_cutoff = severity_cutoff
        resolved_mode = (mode or os.getenv("JEV_MODE", "mock")).strip().lower()
        if resolved_mode not in {"mock", "live", "openrouter"}:
            raise ValueError(
                f"Unsupported JEV_MODE={resolved_mode!r}. "
                "Expected 'mock', 'openrouter', or 'live'."
            )
        self.mode: Literal["mock", "live", "openrouter"] = resolved_mode  # type: ignore[assignment]
        self.openrouter_api_key: str | None = None
        self.openrouter_model: str | None = None

    def audit_order(
        self,
        order: OrderPayload,
        context: UnstructuredContext,
    ) -> AuditDecision:
        """Evaluate deterministic packages first; short-circuit RED or run Jev gate."""
        baseline = evaluate_brokerage_pretrade_rules(order)
        overall_status = str(baseline["overall_status"])
        has_unstructured_feed = any(
            (
                context.ips_summary.strip(),
                context.product_memo.strip(),
                context.advisor_note.strip(),
                context.investor_challenge_note.strip(),
            )
        )

        # Option B: Whenever ANY unstructured feed is provided, reconsider RED or AMBER
        # via Jev against the active working thresholds. Fail-closed: Jev NEVER
        # auto-approves a RED/AMBER override—supported cases route to human Controls
        # for sign-off; weak/unsubstantiated notes uphold the block.
        if (
            overall_status
            in {PreTradeTrafficLight.RED.value, PreTradeTrafficLight.AMBER.value}
            and has_unstructured_feed
        ):
            if self.mode == "openrouter":
                jev_output = self._run_openrouter_jev(
                    order, context, baseline, challenge_mode=True
                )
            elif self.mode == "live":
                jev_output = self._run_live_jev(order, context, baseline)
            else:
                jev_output = self._run_mock_challenge(order, context, baseline)

            outcome = (
                jev_output.challenge_outcome.selected
                if jev_output.challenge_outcome is not None
                else ChallengeOutcomeEnum.CHALLENGE_INSUFFICIENT_MAINTAIN_BLOCK
            )
            within_support_threshold = (
                jev_output.unstructured_risk_signal.probability >= self.miss_prob_cutoff
            )
            if (
                outcome
                in {
                    ChallengeOutcomeEnum.OVERRIDE_SUPPORTED_FOR_REVIEW,
                    ChallengeOutcomeEnum.DATA_CORRECTION_REQUIRED,
                }
                and within_support_threshold
            ):
                action: Literal[
                    "ARCHIVE",
                    "ESCALATE_TO_CONTROLS",
                    "ALREADY_BLOCKED_RED",
                    "ROUTE_CHALLENGE_TO_CONTROLS",
                    "UPHOLD_BLOCK_RED",
                ] = "ROUTE_CHALLENGE_TO_CONTROLS"
                summary = (
                    f"Supplementary unstructured feed on {overall_status} [{outcome.value}]: "
                    "Evidence warrants human Controls review before any override or data "
                    f"update (P(support)={jev_output.unstructured_risk_signal.probability:.2f}, "
                    f"severity={jev_output.severity_rank:.2f}). Never auto-approved."
                )
            else:
                action = "UPHOLD_BLOCK_RED"
                summary = (
                    f"Supplementary unstructured feed on {overall_status} [{outcome.value}]: "
                    "Provided notes do not substantiate an override or data correction "
                    f"under active thresholds (P(support)={jev_output.unstructured_risk_signal.probability:.2f}, "
                    f"severity={jev_output.severity_rank:.2f}); maintaining pre-trade block."
                )

            return AuditDecision(
                order_id=order.order_id,
                baseline_oms_status=overall_status,
                jev_output=jev_output,
                action=action,
                applied_cutoffs={
                    "miss_prob_cutoff": self.miss_prob_cutoff,
                    "severity_cutoff": self.severity_cutoff,
                },
                root_cause_summary=summary,
            )

        # Short-circuit on RED only when NO unstructured feed is provided.
        if overall_status == PreTradeTrafficLight.RED.value:
            red_rules = [
                f"{r['rule_id']} ({r['reason']})"
                for r in baseline["triggered_rules"]
                if r["status"] == PreTradeTrafficLight.RED.value
            ]
            return AuditDecision(
                order_id=order.order_id,
                baseline_oms_status=overall_status,
                jev_output=JevAuditOutput(
                    unstructured_risk_signal=NoulResult(value=False, probability=0.0),
                    missed_package=ChoiceResult[RulePackageEnum](
                        selected=RulePackageEnum.NONE,
                        confidence=1.0,
                    ),
                    probable_miss_reason=ChoiceResult[MissReasonEnum](
                        selected=MissReasonEnum.NO_ANOMALY,
                        confidence=1.0,
                    ),
                    severity_rank=0.0,
                ),
                action="ALREADY_BLOCKED_RED",
                applied_cutoffs={
                    "miss_prob_cutoff": self.miss_prob_cutoff,
                    "severity_cutoff": self.severity_cutoff,
                },
                root_cause_summary=(
                    "Deterministic control already blocked this order as RED prior to OMS "
                    f"routing ({'; '.join(red_rules)}). Jev shadow audit skipped."
                ),
            )

        if self.mode == "live":
            jev_output = self._run_live_jev(order, context, baseline)
        elif self.mode == "openrouter":
            jev_output = self._run_openrouter_jev(order, context, baseline)
        else:
            jev_output = self._run_mock_jev(order, context, baseline)

        escalate = (
            jev_output.unstructured_risk_signal.probability >= self.miss_prob_cutoff
            or jev_output.severity_rank >= self.severity_cutoff
        )
        action: Literal["ARCHIVE", "ESCALATE_TO_CONTROLS"] = (
            "ESCALATE_TO_CONTROLS" if escalate else "ARCHIVE"
        )
        root_cause_summary = self._build_root_cause_summary(
            order=order,
            baseline=baseline,
            jev_output=jev_output,
            action=action,
        )

        return AuditDecision(
            order_id=order.order_id,
            baseline_oms_status=overall_status,
            jev_output=jev_output,
            action=action,
            applied_cutoffs={
                "miss_prob_cutoff": self.miss_prob_cutoff,
                "severity_cutoff": self.severity_cutoff,
            },
            root_cause_summary=root_cause_summary,
        )

    def _run_mock_challenge(
        self,
        order: OrderPayload,
        context: UnstructuredContext,
        baseline: dict[str, Any],
    ) -> JevAuditOutput:
        """Evaluate any unstructured feed on a RED/AMBER block using offline heuristics."""
        challenge_lower = " ".join(
            (
                context.ips_summary,
                context.product_memo,
                context.advisor_note,
                context.investor_challenge_note,
            )
        ).lower()
        data_fix_hits = _match_count(
            challenge_lower,
            (
                "typo",
                "incorrect",
                "outdated",
                "updated kyc",
                "corrected",
                "wrong horizon",
                "data error",
                "crm error",
                "product master error",
            ),
        )
        strong_evidence_hits = _match_count(
            challenge_lower,
            (
                "ring-fenced",
                "ring fenced",
                "separate liquidity",
                "separate cash",
                "signed waiver",
                "acknowledgment",
                "acknowledgement",
                "attestation",
                "written confirmation",
                "treasury reserve",
                "surplus cash",
                "emergency reserve",
                "documented",
                "attached",
            ),
        )
        weak_pushback_hits = _match_count(
            challenge_lower,
            (
                "ignore",
                "just execute",
                "push it through",
                "skip the check",
                "override anyway",
                "don't care",
                "dont care",
            ),
        )

        if data_fix_hits >= 1 and weak_pushback_hits == 0:
            outcome = ChallengeOutcomeEnum.DATA_CORRECTION_REQUIRED
            prob = 0.88
            sev = 0.65
            reason = MissReasonEnum.STALE_CLIENT_ATTRIBUTE
            conf = 0.90
        elif strong_evidence_hits >= 2 and weak_pushback_hits == 0:
            outcome = ChallengeOutcomeEnum.OVERRIDE_SUPPORTED_FOR_REVIEW
            prob = 0.84
            sev = 0.72
            reason = MissReasonEnum.STALE_CLIENT_ATTRIBUTE
            conf = 0.89
        else:
            outcome = ChallengeOutcomeEnum.CHALLENGE_INSUFFICIENT_MAINTAIN_BLOCK
            prob = 0.18
            sev = 0.91
            reason = MissReasonEnum.NO_ANOMALY
            conf = 0.88

        return JevAuditOutput(
            unstructured_risk_signal=NoulResult(
                value=prob >= self.miss_prob_cutoff,
                probability=prob,
            ),
            missed_package=ChoiceResult[RulePackageEnum](
                selected=RulePackageEnum.SUITABILITY,
                confidence=0.92,
            ),
            probable_miss_reason=ChoiceResult[MissReasonEnum](
                selected=reason,
                confidence=conf,
            ),
            severity_rank=sev,
            challenge_outcome=ChoiceResult[ChallengeOutcomeEnum](
                selected=outcome,
                confidence=conf,
            ),
        )

    def _run_mock_jev(
        self,
        order: OrderPayload,
        context: UnstructuredContext,
        baseline: dict[str, Any],
    ) -> JevAuditOutput:
        """Calibrated offline semantic heuristics mimicking TypeSafe Jev primitives."""
        advisor_lower = context.advisor_note.lower()
        memo_lower = context.product_memo.lower()
        ips_lower = context.ips_summary.lower()
        full_lower = f"{ips_lower} {memo_lower} {advisor_lower}"

        # 1. Suitability / Missing_Product_Metadata
        memo_horizon = _extract_horizon_years(context.product_memo)
        if (
            order.product_recommended_horizon_years is None
            and memo_horizon is not None
            and order.client_investment_horizon_years < memo_horizon
        ):
            prob = 0.91
            return JevAuditOutput(
                unstructured_risk_signal=NoulResult(
                    value=prob >= self.miss_prob_cutoff,
                    probability=prob,
                ),
                missed_package=ChoiceResult[RulePackageEnum](
                    selected=RulePackageEnum.SUITABILITY,
                    confidence=0.95,
                ),
                probable_miss_reason=ChoiceResult[MissReasonEnum](
                    selected=MissReasonEnum.MISSING_PRODUCT_METADATA,
                    confidence=0.94,
                ),
                severity_rank=0.85,
            )

        # 2. Suitability / Stale_Client_Attribute
        stated_short_term_years = _extract_months_as_years(context.advisor_note)
        liquidity_cues = _match_count(
            advisor_lower,
            (
                "withdraw",
                "capital preserved",
                "capital preservation",
                "liquidity",
                "not been updated",
                "not yet updated",
                "stale",
                "downgrade",
                "property purchase",
                "home closing",
                "tax obligation",
            ),
        )
        horizon_contradiction = (
            order.product_recommended_horizon_years is not None
            and stated_short_term_years is not None
            and stated_short_term_years < order.product_recommended_horizon_years
        )
        profile_contradiction = (
            order.client_risk_profile in {"Aggressive", "Moderate"}
            and liquidity_cues >= 2
        )
        if horizon_contradiction or profile_contradiction:
            prob = 0.94 if (horizon_contradiction and liquidity_cues >= 1) else 0.92
            return JevAuditOutput(
                unstructured_risk_signal=NoulResult(
                    value=prob >= self.miss_prob_cutoff,
                    probability=prob,
                ),
                missed_package=ChoiceResult[RulePackageEnum](
                    selected=RulePackageEnum.SUITABILITY,
                    confidence=0.96,
                ),
                probable_miss_reason=ChoiceResult[MissReasonEnum](
                    selected=MissReasonEnum.STALE_CLIENT_ATTRIBUTE,
                    confidence=0.93,
                ),
                severity_rank=0.88 if not horizon_contradiction else 0.89,
            )

        # 3. Regulatory / Semantic_Mandate_Drift (cross-border or ESG/sector exclusion)
        reg_cross_border_conflict = order.cross_border_eligible and _match_count(
            advisor_lower,
            (
                "relocated",
                "restricted cross-border",
                "restricted jurisdiction",
                "not permitted",
                "kyc domicile",
                "prior approved country",
            ),
        ) >= 1
        ips_exclusion = _match_count(
            ips_lower, ("prohibit", "exclusion", "exclude", "fossil-fuel", "thermal-coal")
        ) >= 1
        memo_restricted_exposure = _match_count(
            full_lower,
            ("fossil-fuel", "fossil fuel", "thermal-coal", "thermal coal", "oil and gas"),
        ) >= 1
        if (not order.is_restricted_issuer and ips_exclusion and memo_restricted_exposure) or reg_cross_border_conflict:
            prob = 0.89
            return JevAuditOutput(
                unstructured_risk_signal=NoulResult(
                    value=prob >= self.miss_prob_cutoff,
                    probability=prob,
                ),
                missed_package=ChoiceResult[RulePackageEnum](
                    selected=RulePackageEnum.REGULATORY,
                    confidence=0.94,
                ),
                probable_miss_reason=ChoiceResult[MissReasonEnum](
                    selected=MissReasonEnum.SEMANTIC_MANDATE_DRIFT,
                    confidence=0.91,
                ),
                severity_rank=0.86,
            )

        # 4. Operations / Split_Order_Structuring
        near_cutoff = 220_000.0 <= order.notional_usd < SUPERVISORY_NOTIONAL_LIMIT_USD
        split_cues = _match_count(
            advisor_lower,
            (
                "splitting",
                "split",
                "two",
                "tickets",
                "just below",
                "stay below",
                "avoid",
                "desk review",
                "supervisory cutoff",
            ),
        )
        if near_cutoff and split_cues >= 2:
            prob = 0.87
            return JevAuditOutput(
                unstructured_risk_signal=NoulResult(
                    value=prob >= self.miss_prob_cutoff,
                    probability=prob,
                ),
                missed_package=ChoiceResult[RulePackageEnum](
                    selected=RulePackageEnum.OPERATIONS,
                    confidence=0.92,
                ),
                probable_miss_reason=ChoiceResult[MissReasonEnum](
                    selected=MissReasonEnum.SPLIT_ORDER_STRUCTURING,
                    confidence=0.90,
                ),
                severity_rank=0.80,
            )

        # 5. Clean verified GREEN order
        clean_prob = 0.06
        return JevAuditOutput(
            unstructured_risk_signal=NoulResult(
                value=clean_prob >= self.miss_prob_cutoff,
                probability=clean_prob,
            ),
            missed_package=ChoiceResult[RulePackageEnum](
                selected=RulePackageEnum.NONE,
                confidence=0.94,
            ),
            probable_miss_reason=ChoiceResult[MissReasonEnum](
                selected=MissReasonEnum.NO_ANOMALY,
                confidence=0.94,
            ),
            severity_rank=0.08,
        )

    def _run_openrouter_jev(
        self,
        order: OrderPayload,
        context: UnstructuredContext,
        baseline: dict[str, Any],
        challenge_mode: bool = False,
    ) -> JevAuditOutput:
        """Evaluate via OpenRouter chat completions using typed Noul/Choice/Score JSON."""
        api_key = (
            self.openrouter_api_key
            or os.getenv("OPENROUTER_API_KEY", "")
            or os.getenv("LLM_API_KEY", "")
        ).strip()
        if not api_key:
            raise RuntimeError(
                "JEV_MODE=openrouter requires OPENROUTER_API_KEY (or LLM_API_KEY) to be "
                "set in the environment / .env (or entered in the Streamlit sidebar)."
            )

        llm_base_url = os.getenv("LLM_BASE_URL", "").strip().rstrip("/")
        default_endpoint = (
            f"{llm_base_url}/chat/completions"
            if llm_base_url
            else "https://openrouter.ai/api/v1/chat/completions"
        )
        endpoint = os.getenv("OPENROUTER_API_URL", default_endpoint)
        model = (
            self.openrouter_model
            or os.getenv("LLM_MODEL_NAME", "")
            or os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini")
        ).strip()

        structured_state = {
            "order_id": order.order_id,
            "instrument_name": order.instrument_name,
            "product_type": order.product_type,
            "notional_usd": order.notional_usd,
            "client_investment_horizon_years": order.client_investment_horizon_years,
            "product_recommended_horizon_years": order.product_recommended_horizon_years,
            "client_risk_profile": order.client_risk_profile,
            "product_risk_rating": order.product_risk_rating,
            "cross_border_eligible": order.cross_border_eligible,
            "is_restricted_issuer": order.is_restricted_issuer,
            "available_cash_usd": order.available_cash_usd,
            "package_statuses": baseline["package_statuses"],
            "overall_status": baseline["overall_status"],
            "unstructured_context": context.model_dump(),
        }

        if challenge_mode:
            system_prompt = (
                "You are a TypeSafe Jev System-One control gate evaluating an INVESTOR "
                "CHALLENGE to a deterministic RED or AMBER pre-trade block. NEVER auto-approve "
                "a trade. Assess whether the unstructured challenge provides substantiated "
                "evidence for human Controls review or a data correction, versus weak pushback "
                "that must uphold the block. Respond with ONLY valid JSON matching this schema:\n"
                "{\n"
                '  "unstructured_risk_signal": {"probability": <float 0.0-1.0>},\n'
                '  "missed_package": {"selected": "Suitability"|"Regulatory"|"Operations"|"None", "confidence": <float 0.0-1.0>},\n'
                '  "probable_miss_reason": {"selected": "No_Anomaly"|"Stale_Client_Attribute"|"Missing_Product_Metadata"|"Semantic_Mandate_Drift"|"Split_Order_Structuring", "confidence": <float 0.0-1.0>},\n'
                '  "challenge_outcome": {"selected": "Override_Supported_For_Review"|"Challenge_Insufficient_Maintain_Block"|"Data_Correction_Required", "confidence": <float 0.0-1.0>},\n'
                '  "severity_rank": <float 0.0-1.0>\n'
                "}"
            )
        else:
            system_prompt = (
                "You are a TypeSafe Jev System-One semantic reconciliation gate for "
                "brokerage pre-trade controls. Compare the structured fields against "
                "the unstructured context (Client Mandate, product memo/fact sheet, advisor note) "
                "and detect silent false-GREEN misses. Respond with ONLY valid JSON "
                "matching this exact schema:\n"
                "{\n"
                '  "unstructured_risk_signal": {"probability": <float 0.0-1.0>},\n'
                '  "missed_package": {"selected": "Suitability"|"Regulatory"|"Operations"|"None", "confidence": <float 0.0-1.0>},\n'
                '  "probable_miss_reason": {"selected": "No_Anomaly"|"Stale_Client_Attribute"|"Missing_Product_Metadata"|"Semantic_Mandate_Drift"|"Split_Order_Structuring", "confidence": <float 0.0-1.0>},\n'
                '  "severity_rank": <float 0.0-1.0>\n'
                "}"
            )

        payload = {
            "model": model,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": json.dumps(structured_state)},
            ],
        }

        request = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
                "HTTP-Referer": "https://github.com/wealth-management-pretrade-jev-audit",
                "X-Title": "WealthManagementDivision Pre-Trade Jev Shadow Audit",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=20) as response:
                raw = json.loads(response.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise RuntimeError(f"OpenRouter request failed: {exc}") from exc

        content = str(raw["choices"][0]["message"]["content"]).strip()
        if content.startswith("```"):
            content = re.sub(r"^```(?:json)?\s*|\s*```$", "", content, flags=re.I)

        try:
            data = json.loads(content)
        except json.JSONDecodeError as exc:
            raise RuntimeError(
                f"OpenRouter returned invalid JSON for Jev schema: {content!r}"
            ) from exc

        noul_prob = max(
            0.0, min(1.0, float(data["unstructured_risk_signal"]["probability"]))
        )
        pkg_choice = RulePackageEnum(data["missed_package"]["selected"])
        pkg_conf = max(0.0, min(1.0, float(data["missed_package"]["confidence"])))
        reason_choice = MissReasonEnum(data["probable_miss_reason"]["selected"])
        reason_conf = max(
            0.0, min(1.0, float(data["probable_miss_reason"]["confidence"]))
        )
        severity_val = max(0.0, min(1.0, float(data["severity_rank"])))

        challenge_choice_obj = None
        if challenge_mode and "challenge_outcome" in data:
            challenge_choice_obj = ChoiceResult[ChallengeOutcomeEnum](
                selected=ChallengeOutcomeEnum(data["challenge_outcome"]["selected"]),
                confidence=round(
                    max(0.0, min(1.0, float(data["challenge_outcome"]["confidence"]))),
                    3,
                ),
            )

        return JevAuditOutput(
            unstructured_risk_signal=NoulResult(
                value=noul_prob >= self.miss_prob_cutoff,
                probability=round(noul_prob, 3),
            ),
            missed_package=ChoiceResult[RulePackageEnum](
                selected=pkg_choice,
                confidence=round(pkg_conf, 3),
            ),
            probable_miss_reason=ChoiceResult[MissReasonEnum](
                selected=reason_choice,
                confidence=round(reason_conf, 3),
            ),
            severity_rank=round(severity_val, 3),
            challenge_outcome=challenge_choice_obj,
        )

    def _run_live_jev(
        self,
        order: OrderPayload,
        context: UnstructuredContext,
        baseline: dict[str, Any],
    ) -> JevAuditOutput:
        """Call a live TypeSafe Jev endpoint using structured Noul/Choice/Score questions."""
        api_key = os.getenv("TYPESAFE_API_KEY")
        endpoint = os.getenv("JEV_API_URL", "https://api.typesafe.ai/v1/jev/evaluate")
        if not api_key:
            raise RuntimeError(
                "JEV_MODE=live requires TYPESAFE_API_KEY to be set in the environment. "
                "Use JEV_MODE=openrouter with OPENROUTER_API_KEY, or JEV_MODE=mock for offline execution."
            )

        structured_state = {
            "order_id": order.order_id,
            "instrument_name": order.instrument_name,
            "product_type": order.product_type,
            "notional_usd": order.notional_usd,
            "client_investment_horizon_years": order.client_investment_horizon_years,
            "product_recommended_horizon_years": order.product_recommended_horizon_years,
            "client_risk_profile": order.client_risk_profile,
            "product_risk_rating": order.product_risk_rating,
            "cross_border_eligible": order.cross_border_eligible,
            "is_restricted_issuer": order.is_restricted_issuer,
            "available_cash_usd": order.available_cash_usd,
            "package_statuses": baseline["package_statuses"],
            "overall_status": baseline["overall_status"],
            "unstructured_context": context.model_dump(),
        }

        payload = {
            "state": structured_state,
            "questions": {
                "unstructured_risk_signal": {
                    "type": "noul",
                    "prompt": (
                        "Does the unstructured context (Client Mandate, product memo, advisor note) "
                        "contradict the structured GREEN/AMBER pre-trade fields in a way "
                        "that indicates a silent false-GREEN control miss?"
                    ),
                },
                "missed_package": {
                    "type": "choice",
                    "options": [pkg.value for pkg in RulePackageEnum],
                    "prompt": "Which pre-trade control package missed the issue?",
                },
                "probable_miss_reason": {
                    "type": "choice",
                    "options": [reason.value for reason in MissReasonEnum],
                    "prompt": "Select the most probable silent-miss root cause.",
                },
                "severity_rank": {
                    "type": "score",
                    "levels": [
                        "Clean / aligned with mandate",
                        "Minor documentation lag",
                        "Material policy or suitability discrepancy",
                        "High-severity false GREEN that should have triggered RED",
                    ],
                    "prompt": "Rate the supervisory severity of this pre-trade discrepancy.",
                },
            },
        }

        request = urllib.request.Request(
            endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Live TypeSafe Jev request failed: {exc}") from exc

        noul_prob = float(data["unstructured_risk_signal"]["noul"])
        pkg_choice = RulePackageEnum(data["missed_package"]["choice"])
        pkg_conf = float(data["missed_package"]["confidence"])
        reason_choice = MissReasonEnum(data["probable_miss_reason"]["choice"])
        reason_conf = float(data["probable_miss_reason"]["confidence"])
        severity_val = max(0.0, min(1.0, float(data["severity_rank"]["score"])))

        challenge_choice_obj = None
        if challenge_mode and "challenge_outcome" in data:
            challenge_choice_obj = ChoiceResult[ChallengeOutcomeEnum](
                selected=ChallengeOutcomeEnum(data["challenge_outcome"]["selected"]),
                confidence=round(
                    max(0.0, min(1.0, float(data["challenge_outcome"]["confidence"]))),
                    3,
                ),
            )

        return JevAuditOutput(
            unstructured_risk_signal=NoulResult(
                value=noul_prob >= self.miss_prob_cutoff,
                probability=round(noul_prob, 3),
            ),
            missed_package=ChoiceResult[RulePackageEnum](
                selected=pkg_choice,
                confidence=round(pkg_conf, 3),
            ),
            probable_miss_reason=ChoiceResult[MissReasonEnum](
                selected=reason_choice,
                confidence=round(reason_conf, 3),
            ),
            severity_rank=round(severity_val, 3),
            challenge_outcome=challenge_choice_obj,
        )

    def _build_root_cause_summary(
        self,
        order: OrderPayload,
        baseline: dict[str, Any],
        jev_output: JevAuditOutput,
        action: Literal["ARCHIVE", "ESCALATE_TO_CONTROLS"],
    ) -> str:
        pkg = jev_output.missed_package.selected
        reason = jev_output.probable_miss_reason.selected
        prob = jev_output.unstructured_risk_signal.probability
        sev = jev_output.severity_rank

        if action == "ARCHIVE":
            return (
                f"Verified {baseline['overall_status']}: Jev found no material semantic "
                f"contradiction across Suitability, Regulatory, or Operations "
                f"(P(miss)={prob:.2f}, severity={sev:.2f}). Order archived."
            )

        pkg_status = baseline["package_statuses"].get(pkg.value, baseline["overall_status"])

        if reason == MissReasonEnum.STALE_CLIENT_ATTRIBUTE:
            horizon_detail = (
                f"client_investment_horizon_years={order.client_investment_horizon_years} "
                f"(vs. product={order.product_recommended_horizon_years})"
            )
            evidence = (
                "advisor note documents an updated short-term liquidity/capital-preservation "
                "need not yet reflected in CRM"
            )
        elif reason == MissReasonEnum.MISSING_PRODUCT_METADATA:
            horizon_detail = "product_recommended_horizon_years=None"
            evidence = (
                "product memo / Fund Fact Sheet mandates a longer minimum holding period "
                f"than the client's {order.client_investment_horizon_years}-year horizon"
            )
        elif reason == MissReasonEnum.SEMANTIC_MANDATE_DRIFT:
            horizon_detail = (
                f"cross_border_eligible={order.cross_border_eligible}, "
                f"is_restricted_issuer={order.is_restricted_issuer}"
            )
            evidence = (
                "Client Mandate / advisor note reveals restricted cross-border relocation or "
                "prohibited fossil-fuel/thermal-coal underlying exposure"
            )
        elif reason == MissReasonEnum.SPLIT_ORDER_STRUCTURING:
            horizon_detail = (
                f"notional_usd=${order.notional_usd:,.0f} "
                f"(< ${SUPERVISORY_NOTIONAL_LIMIT_USD:,.0f} cutoff)"
            )
            evidence = (
                "advisor note indicates intentional ticket splitting across household "
                "accounts to stay below the Operations supervisory threshold"
            )
        else:
            horizon_detail = f"overall_status={baseline['overall_status']}"
            evidence = "unstructured context exceeded configured risk cutoffs"

        return (
            f"Escalated [{pkg.value} passed as {pkg_status} → {reason.value}]: "
            f"Structured field [{horizon_detail}] cleared the deterministic rule, but "
            f"{evidence} (P(miss)={prob:.2f}, severity={sev:.2f})."
        )
