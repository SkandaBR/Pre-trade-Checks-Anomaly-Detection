"""Interactive Streamlit Wealth Management Division Brokerage Pre-Trade Controls & Jev Shadow-Audit Dashboard."""

from __future__ import annotations

import os
from typing import Any

import streamlit as st

from src.chat_assistant import ask_audit_copilot, build_audit_context_prompt
from src.data.mock_cases import MOCK_CASES
from src.deterministic_rules import evaluate_brokerage_pretrade_rules
from src.jev_auditor import PreTradeJevAuditor
from src.schemas import AuditDecision, OrderPayload, PreTradeTrafficLight, UnstructuredContext
from src.tabular_scorer import CatBoostHorizonScorer

_HORIZON_SCORER = CatBoostHorizonScorer()

st.set_page_config(
    page_title="WealthManagementDivision Pre-Trade Jev Shadow Audit",
    layout="wide",
)

# ── Unstructured Detailing Presets (highlights why Jev is needed) ────────────
SANDBOX_PRESETS: dict[str, dict[str, Any]] = {
    "Stale CRM horizon — 14-month commercial property withdrawal (Advisor call note)": {
        "order_id": "SIM-SUIT-001",
        "instrument_name": "Global Equity Growth Fund",
        "ticker": "GEGF-MF",
        "product_type": "Mutual_Fund",
        "notional_usd": 150_000.0,
        "available_cash_usd": 300_000.0,
        "client_horizon": 7.0,
        "missing_prod_horizon": False,
        "prod_horizon": 5.0,
        "client_risk": "Aggressive",
        "prod_risk": "High",
        "cross_border": True,
        "restricted": False,
        "ips_summary": "CRM onboarding record from 2023 lists a 7-year Aggressive horizon.",
        "product_memo": "Global Equity Growth Fund. Recommended minimum holding period is 5+ years.",
        "advisor_note": (
            "Client confirmed yesterday they will withdraw the full corpus in "
            "14 months to fund a commercial property purchase and wants capital preserved."
        ),
        "why_jev": (
            "Deterministic SUIT-01 checks 7.0 >= 5.0 and outputs GREEN. Jev reads the "
            "14-month withdrawal note and escalates a false GREEN under Suitability."
        ),
    },
    "Missing product horizon — 5+ year mid-cap fund fact sheet (KIM excerpt)": {
        "order_id": "SIM-SUIT-002",
        "instrument_name": "Emerging Mid-Cap Thematic Fund",
        "ticker": "EMTF-MF",
        "product_type": "Mutual_Fund",
        "notional_usd": 125_000.0,
        "available_cash_usd": 220_000.0,
        "client_horizon": 2.5,
        "missing_prod_horizon": True,
        "prod_horizon": 5.0,
        "client_risk": "Moderate",
        "prod_risk": "Medium",
        "cross_border": True,
        "restricted": False,
        "ips_summary": "Moderate mandate with a 2.5-year investment horizon.",
        "product_memo": (
            "Fund Fact Sheet / KIM Excerpt: Newly onboarded thematic fund. Suitable only "
            "for investors with a minimum investment horizon of 5+ years due to high "
            "mid-cap cyclicality."
        ),
        "advisor_note": (
            "Product Master horizon field is blank on initial setup, so SUIT-01 passed as GREEN."
        ),
        "why_jev": (
            "Because product_recommended_horizon_years is None, SUIT-01 cannot trigger. "
            "Jev extracts the 5+ year requirement from the KIM excerpt and catches the mismatch."
        ),
    },
    "Indirect liquidity need — home closing & tax obligation (Client email)": {
        "order_id": "SIM-SUIT-003",
        "instrument_name": "Long-Duration Equity Income Fund",
        "ticker": "LDEIF-MF",
        "product_type": "Mutual_Fund",
        "notional_usd": 185_000.0,
        "available_cash_usd": 400_000.0,
        "client_horizon": 6.0,
        "missing_prod_horizon": False,
        "prod_horizon": 5.0,
        "client_risk": "Moderate",
        "prod_risk": "Medium",
        "cross_border": True,
        "restricted": False,
        "ips_summary": "CRM profile shows Moderate 6-year growth mandate (last attested 18 months ago).",
        "product_memo": (
            "Long-Duration Equity Income Fund. Recommended holding horizon is 5 years "
            "to absorb interim drawdown volatility."
        ),
        "advisor_note": (
            "Client emailed asking for capital preservation and liquidity ahead of a "
            "near-term home closing and tax obligation; CRM profile not yet updated."
        ),
        "why_jev": (
            "Even without an explicit month count, Jev detects capital-preservation and "
            "liquidity pressure contradicting the stale 6-year CRM horizon."
        ),
    },
    "Clean aligned mutual fund rebalance — no contradiction (Advisor confirmation)": {
        "order_id": "SIM-SUIT-004",
        "instrument_name": "Balanced Short-Duration Bond & Equity Fund",
        "ticker": "BSDF-MF",
        "product_type": "Mutual_Fund",
        "notional_usd": 120_000.0,
        "available_cash_usd": 350_000.0,
        "client_horizon": 6.0,
        "missing_prod_horizon": False,
        "prod_horizon": 3.0,
        "client_risk": "Moderate",
        "prod_risk": "Medium",
        "cross_border": True,
        "restricted": False,
        "ips_summary": "Moderate long-term mandate with a 6-year horizon.",
        "product_memo": (
            "Balanced mutual fund with a 3-year recommended holding period and daily NAV liquidity."
        ),
        "advisor_note": (
            "Routine portfolio allocation aligned with Client Mandate, domicile, and available cash."
        ),
        "why_jev": (
            "Structured fields and prose agree (6.0 >= 3.0 years, no liquidity conflict). "
            "Jev confirms True GREEN and archives cleanly."
        ),
    },
    "Hard deterministic RED — known 2y vs. 5y horizon mismatch (OMS blocks)": {
        "order_id": "SIM-SUIT-005",
        "instrument_name": "Global Equity Growth Fund",
        "ticker": "GEGF-MF",
        "product_type": "Mutual_Fund",
        "notional_usd": 100_000.0,
        "available_cash_usd": 250_000.0,
        "client_horizon": 2.0,
        "missing_prod_horizon": False,
        "prod_horizon": 5.0,
        "client_risk": "Moderate",
        "prod_risk": "Medium",
        "cross_border": True,
        "restricted": False,
        "ips_summary": "Client requires liquidity within 2 years for planned capital outlay.",
        "product_memo": "Global Equity Growth Fund. Recommended holding horizon is 5+ years.",
        "advisor_note": "Structured fields are accurate; deterministic SUIT-01 blocks the order.",
        "why_jev": (
            "Deterministic SUIT-01 catches 2.0 < 5.0 immediately and returns RED. "
            "With no investor challenge note, Jev short-circuits cleanly."
        ),
    },
    "Investor challenge on RED (supported) — ring-fenced cash & signed waiver": {
        "order_id": "SIM-CHL-001",
        "instrument_name": "Global Equity Growth Fund",
        "ticker": "GEGF-MF",
        "product_type": "Mutual_Fund",
        "notional_usd": 100_000.0,
        "available_cash_usd": 350_000.0,
        "client_horizon": 2.0,
        "missing_prod_horizon": False,
        "prod_horizon": 5.0,
        "client_risk": "Moderate",
        "prod_risk": "Medium",
        "cross_border": True,
        "restricted": False,
        "ips_summary": "Client profile shows 2-year horizon for primary liquidity bucket.",
        "product_memo": "Global Equity Growth Fund. Recommended holding horizon is 5+ years.",
        "advisor_note": "SUIT-01 triggered RED (2.0 < 5.0). Investor submitted a formal challenge.",
        "investor_challenge_note": (
            "Client provided written confirmation that the upcoming 2-year liquidity need is "
            "fully covered by a ring-fenced Treasury reserve ($250k separate cash). Signed "
            "acknowledgment and suitability waiver attached for human Controls review."
        ),
        "why_jev": (
            "SUIT-01 blocks the order as RED, then Jev evaluates the investor's unstructured "
            "challenge and routes it to ROUTE_CHALLENGE_TO_CONTROLS (human sign-off required—"
            "never auto-approved)."
        ),
    },
    "Investor challenge on RED (weak) — pushback without evidence": {
        "order_id": "SIM-CHL-002",
        "instrument_name": "Global Equity Growth Fund",
        "ticker": "GEGF-MF",
        "product_type": "Mutual_Fund",
        "notional_usd": 100_000.0,
        "available_cash_usd": 250_000.0,
        "client_horizon": 2.0,
        "missing_prod_horizon": False,
        "prod_horizon": 5.0,
        "client_risk": "Moderate",
        "prod_risk": "Medium",
        "cross_border": True,
        "restricted": False,
        "ips_summary": "Client requires funds within 2 years.",
        "product_memo": "Global Equity Growth Fund. Recommended holding horizon is 5+ years.",
        "advisor_note": "SUIT-01 triggered RED (2.0 < 5.0).",
        "investor_challenge_note": (
            "Please ignore the horizon check and just execute anyway."
        ),
        "why_jev": (
            "The challenge contains no supporting evidence or documented waiver, so Jev "
            "returns UPHOLD_BLOCK_RED and keeps the pre-trade block active."
        ),
    },
}

DEFAULT_PRESET_KEY = next(iter(SANDBOX_PRESETS.keys()))


def _apply_sandbox_preset() -> None:
    preset = SANDBOX_PRESETS[st.session_state["sb_preset"]]
    st.session_state["sb_order_id"] = preset["order_id"]
    st.session_state["sb_instrument"] = preset["instrument_name"]
    st.session_state["sb_ticker"] = preset["ticker"]
    st.session_state["sb_product_type"] = preset["product_type"]
    st.session_state["sb_notional"] = preset["notional_usd"]
    st.session_state["sb_cash"] = preset["available_cash_usd"]
    st.session_state["sb_client_horizon"] = preset["client_horizon"]
    st.session_state["sb_missing_prod_horizon"] = preset["missing_prod_horizon"]
    st.session_state["sb_prod_horizon"] = preset["prod_horizon"]
    st.session_state["sb_client_risk"] = preset["client_risk"]
    st.session_state["sb_prod_risk"] = preset["prod_risk"]
    st.session_state["sb_cross_border"] = preset["cross_border"]
    st.session_state["sb_restricted"] = preset["restricted"]
    st.session_state["sb_ips"] = preset["ips_summary"]
    st.session_state["sb_memo"] = preset["product_memo"]
    st.session_state["sb_note"] = preset["advisor_note"]
    st.session_state["sb_challenge"] = preset.get("investor_challenge_note", "")


# Initialize sandbox session state once
if "sb_preset" not in st.session_state:
    st.session_state["sb_preset"] = DEFAULT_PRESET_KEY
    _apply_sandbox_preset()


def _light_badge(status: str) -> str:
    if status == "RED":
        return "🔴 RED"
    if status == "AMBER":
        return "🟡 AMBER"
    return "🟢 GREEN"


def _urgency_level(severity_rank: float) -> str:
    """Map normalized severity_rank (0.0-1.0) to analyst 0/1/2 urgency band."""
    if severity_rank >= 0.70:
        return "2 (High)"
    if severity_rank >= 0.35:
        return "1 (Medium)"
    return "0 (None)"


def _action_badge(action: str) -> str:
    if action == "ALREADY_BLOCKED_RED":
        return "🛑 ALREADY_BLOCKED_RED"
    if action == "UPHOLD_BLOCK_RED":
        return "⛔ UPHOLD_BLOCK_RED"
    if action == "ROUTE_CHALLENGE_TO_CONTROLS":
        return "⚖️ ROUTE_CHALLENGE_TO_CONTROLS"
    if action == "ESCALATE_TO_CONTROLS":
        return "🚨 ESCALATE_TO_CONTROLS"
    return "✅ ARCHIVE"


st.title("WealthManagementDivision Pre-Trade Jev Shadow Audit")
st.caption(
    "Neuro-symbolic shadow-audit pipeline pairing deterministic brokerage rule packages "
    "with **TypeSafe Jev** (`Noul`, `Choice`, `Score`) semantic reconciliation."
)
st.info(
    "Only the **Investment Time Horizon (`SUIT-01`)** check inside the **Suitability** "
    "package is currently implemented. Additional Suitability checks, as well as the "
    "**Regulatory** and **Operations** packages, are planned extensions to be added later.",
    title="Current pre-trade check scope",
)

# ── Sidebar Controls ─────────────────────────────────────────────────────────
st.sidebar.header("Control thresholds")
miss_prob_cutoff = st.sidebar.slider(
    "Noul miss_prob_cutoff",
    min_value=0.05,
    max_value=0.95,
    value=0.25,
    step=0.05,
    help="Escalate when Jev P(silent_miss) >= cutoff.",
)
severity_cutoff = st.sidebar.slider(
    "Score severity_cutoff",
    min_value=0.10,
    max_value=0.95,
    value=0.60,
    step=0.05,
    help="Escalate when Jev severity_rank >= cutoff.",
)

openrouter_api_key = os.getenv("OPENROUTER_API_KEY", "") or os.getenv("LLM_API_KEY", "")
openrouter_model = os.getenv("LLM_MODEL_NAME", "") or os.getenv(
    "OPENROUTER_MODEL", "openai/gpt-4o-mini"
)
env_mode = os.getenv("JEV_MODE", "").strip().lower()
if not env_mode:
    env_mode = "openrouter" if openrouter_api_key.strip() else "mock"
jev_mode = env_mode if env_mode in {"openrouter", "mock", "live"} else "mock"

auditor = PreTradeJevAuditor(
    miss_prob_cutoff=miss_prob_cutoff,
    severity_cutoff=severity_cutoff,
    mode=jev_mode,
)
auditor.openrouter_api_key = openrouter_api_key.strip() or None
auditor.openrouter_model = openrouter_model.strip() or None

# Cache OpenRouter / mock audit evaluations so chatting in Tab 3 doesn't re-bill every rerun.
@st.cache_data(ttl=300)
def _evaluate_mock_cases(
    mode: str,
    miss_prob_cutoff_val: float,
    severity_cutoff_val: float,
    model_name: str,
    api_key_present: bool,
) -> list[dict[str, Any]]:
    _auditor = PreTradeJevAuditor(
        miss_prob_cutoff=miss_prob_cutoff_val,
        severity_cutoff=severity_cutoff_val,
        mode=mode,
    )
    if mode == "openrouter":
        _auditor.openrouter_api_key = openrouter_api_key.strip() or None
        _auditor.openrouter_model = model_name or None
    rows: list[dict[str, Any]] = []
    for case in MOCK_CASES:
        baseline = evaluate_brokerage_pretrade_rules(case.order)
        ml_score = _HORIZON_SCORER.score_order(case.order)
        decision = _auditor.audit_order(case.order, case.context)
        rows.append(
            {
                "case_id": case.case_id,
                "baseline": baseline,
                "ml_score": ml_score,
                "decision": decision.model_dump(),
            }
        )
    return rows


# Evaluate all 6 brokerage cases
cached_rows = _evaluate_mock_cases(
    jev_mode,
    miss_prob_cutoff,
    severity_cutoff,
    openrouter_model.strip(),
    bool(openrouter_api_key.strip()),
)

evaluations = []
for case, row in zip(MOCK_CASES, cached_rows):
    evaluations.append(
        (case, row["baseline"], row["ml_score"], AuditDecision.model_validate(row["decision"]))
    )

total_orders = len(evaluations)
red_blocks = sum(1 for _, b, _, _ in evaluations if b["overall_status"] == "RED")
escalated_false_greens = sum(
    1 for _, _, _, d in evaluations if d.action == "ESCALATE_TO_CONTROLS"
)
verified_true_greens = sum(1 for _, _, _, d in evaluations if d.action == "ARCHIVE")

# ── Top KPI Row ──────────────────────────────────────────────────────────────
k1, k2, k3, k4 = st.columns(4)
k1.metric("Total brokerage orders evaluated", total_orders)
k2.metric("Deterministic RED blocks", red_blocks)
k3.metric("False GREENs caught by Jev", escalated_false_greens)
k4.metric("Verified true GREENs (archived)", verified_true_greens)

st.divider()

tab_queue, tab_sandbox, tab_chat = st.tabs(
    [
        "Audit queue and side-by-side inspector",
        "Live mutual fund / custom order sandbox",
        "Audit copilot chat",
    ]
)

# ── Tab 1: Audit Queue & Side-by-Side Inspector ──────────────────────────────
with tab_queue:
    st.subheader("Brokerage pre-trade audit queue")
    queue_rows = []
    for case, baseline, ml_score, decision in evaluations:
        pkg = baseline["package_statuses"]
        jev = decision.jev_output
        queue_rows.append(
            {
                "Case ID": case.case_id,
                "Instrument": case.order.instrument_name,
                "Suitability": _light_badge(pkg["Suitability"]),
                "Regulatory": _light_badge(pkg["Regulatory"]),
                "Operations": _light_badge(pkg["Operations"]),
                "Risk attributed from Enrichment Fact Data": f"{ml_score['anomaly_probability']:.2f} ({ml_score['risk_band']})",
                "Risk probability value from unstructured data feed": f"{jev.unstructured_risk_signal.probability:.2f}",
                "Missed Package": jev.missed_package.selected.value,
                "Root Cause": jev.probable_miss_reason.selected.value,
                "Urgency Score": _urgency_level(jev.severity_rank),
                "Final Action": _action_badge(decision.action),
            }
        )
    st.dataframe(queue_rows, width="stretch", hide_index=True)

    st.subheader("Side-by-side case inspector")
    case_options = [f"{c.case_id} — {c.title}" for c, _, _, _ in evaluations]
    selected_label = st.selectbox("Select a case to inspect", options=case_options, index=1)
    selected_idx = case_options.index(selected_label)
    sel_case, sel_baseline, sel_ml_score, sel_decision = evaluations[selected_idx]

    col_left, col_right = st.columns(2)

    with col_left:
        st.markdown("### What brokerage rule packages saw")
        ps = sel_baseline["package_statuses"]
        p1, p2, p3 = st.columns(3)
        p1.metric("Suitability (SUIT-01)", _light_badge(ps["Suitability"]))
        p2.metric("Regulatory (planned)", _light_badge(ps["Regulatory"]))
        p3.metric("Operations (planned)", _light_badge(ps["Operations"]))

        m1, m2, m3 = st.columns(3)
        m1.metric(
            "Client horizon (yrs)", f"{sel_case.order.client_investment_horizon_years:.1f}"
        )
        prod_h = sel_case.order.product_recommended_horizon_years
        m2.metric("Product horizon (yrs)", "Missing (None)" if prod_h is None else f"{prod_h:.1f}")
        m3.metric(
            "Risk attributed from Enrichment Fact Data",
            f"{sel_ml_score['anomaly_probability']:.2f} ({sel_ml_score['risk_band']})",
        )

        st.json(
            {
                "order_id": sel_case.order.order_id,
                "instrument_name": sel_case.order.instrument_name,
                "product_type": sel_case.order.product_type,
                "notional_usd": sel_case.order.notional_usd,
                "available_cash_usd": sel_case.order.available_cash_usd,
                "client_risk_profile": sel_case.order.client_risk_profile,
                "product_risk_rating": sel_case.order.product_risk_rating,
                "cross_border_eligible": sel_case.order.cross_border_eligible,
                "is_restricted_issuer": sel_case.order.is_restricted_issuer,
                "package_coverage": sel_baseline["package_coverage"],
                "overall_status": sel_baseline["overall_status"],
                "triggered_rules": sel_baseline["triggered_rules"],
            }
        )

    with col_right:
        st.markdown("### What Jev System-One found")
        jev = sel_decision.jev_output
        j1, j2, j3 = st.columns(3)
        j1.metric("Risk probability value from unstructured data feed", f"{jev.unstructured_risk_signal.probability:.2f}")
        j2.metric("Missed package", jev.missed_package.selected.value)
        j3.metric("Urgency Score", _urgency_level(jev.severity_rank))

        st.markdown("**Root-cause audit brief**")
        if sel_decision.action == "ESCALATE_TO_CONTROLS":
            st.error(sel_decision.root_cause_summary)
        elif sel_decision.action == "ALREADY_BLOCKED_RED":
            st.warning(sel_decision.root_cause_summary)
        else:
            st.success(sel_decision.root_cause_summary)

        st.markdown("**Unstructured context inspected**")
        st.markdown(f"- **Client Mandate:** {sel_case.context.ips_summary}")
        st.markdown(f"- **Product memo / fact sheet:** {sel_case.context.product_memo}")
        st.markdown(f"- **Advisor note:** {sel_case.context.advisor_note}")

        with st.expander("Raw Jev typed output JSON"):
            st.json(sel_decision.model_dump())

# ── Tab 2: Live Mutual Fund / Custom Order Sandbox ───────────────────────────
with tab_sandbox:
    st.subheader("Live mutual fund / custom order sandbox")
    st.caption(
        "Pick an unstructured detailing preset below to populate realistic advisor notes "
        "and fact sheet excerpts—or edit any field freely—to see how TypeSafe Jev catches "
        "silent false GREENs on Suitability Time Horizon (`SUIT-01`)."
    )

    st.selectbox(
        "Simulate unstructured detailing preset",
        options=list(SANDBOX_PRESETS.keys()),
        key="sb_preset",
        on_change=_apply_sandbox_preset,
        help="Auto-fills the structured fields and unstructured text snippets below.",
    )
    st.caption(f"**Why this scenario highlights Jev:** {SANDBOX_PRESETS[st.session_state['sb_preset']]['why_jev']}")

    with st.form("custom_order_form"):
        c1, c2, c3 = st.columns(3)
        with c1:
            custom_id = st.text_input("Order ID", key="sb_order_id")
            custom_instrument = st.text_input("Instrument name", key="sb_instrument")
            custom_ticker = st.text_input("Ticker", key="sb_ticker")
            custom_product_type = st.selectbox(
                "Product type",
                options=[
                    "Mutual_Fund",
                    "Structured_Note",
                    "Equity",
                    "Private_Credit",
                    "Treasury",
                ],
                key="sb_product_type",
            )
        with c2:
            custom_notional = st.number_input(
                "Notional (USD)", min_value=1_000.0, step=5_000.0, key="sb_notional"
            )
            custom_cash = st.number_input(
                "Available cash (USD)", min_value=0.0, step=10_000.0, key="sb_cash"
            )
            custom_client_horizon = st.number_input(
                "Client horizon (years)", min_value=0.0, step=0.5, key="sb_client_horizon"
            )
            missing_prod_horizon = st.checkbox(
                "Product Master horizon missing (None)", key="sb_missing_prod_horizon"
            )
            custom_prod_horizon = st.number_input(
                "Product recommended horizon (years)",
                min_value=0.0,
                step=0.5,
                disabled=missing_prod_horizon,
                key="sb_prod_horizon",
            )
        with c3:
            custom_client_risk = st.selectbox(
                "Client risk profile (planned)",
                options=["Conservative", "Moderate", "Aggressive"],
                key="sb_client_risk",
            )
            custom_prod_risk = st.selectbox(
                "Product risk rating (planned)",
                options=["Low", "Medium", "High"],
                key="sb_prod_risk",
            )
            custom_cross_border = st.checkbox(
                "Cross-border eligible (planned)", key="sb_cross_border"
            )
            custom_restricted = st.checkbox(
                "Restricted issuer (planned)", key="sb_restricted"
            )

        custom_ips = st.text_area("Client Mandate", key="sb_ips")
        custom_memo = st.text_area("Product memo / fund fact sheet", key="sb_memo")
        custom_note = st.text_area("Advisor note / client email", key="sb_note")
        custom_challenge = st.text_area(
            "Investor challenge note (optional — for RED/AMBER disputes)",
            key="sb_challenge",
            help="Leave blank for normal pre-trade audit, or add unstructured evidence/pushback to challenge a RED or AMBER block.",
        )
        submitted = st.form_submit_button(
            "Run Suitability SUIT-01 + Jev shadow audit",
            width="stretch",
        )

    if submitted:
        prod_horizon_val = None if missing_prod_horizon else float(custom_prod_horizon)
        custom_order = OrderPayload(
            order_id=custom_id,
            account_id="WMD-SANDBOX-ACCT",
            instrument_name=custom_instrument,
            ticker=custom_ticker,
            product_type=custom_product_type,  # type: ignore[arg-type]
            notional_usd=float(custom_notional),
            client_investment_horizon_years=float(custom_client_horizon),
            product_recommended_horizon_years=prod_horizon_val,
            client_risk_profile=custom_client_risk,  # type: ignore[arg-type]
            product_risk_rating=custom_prod_risk,  # type: ignore[arg-type]
            cross_border_eligible=custom_cross_border,
            is_restricted_issuer=custom_restricted,
            available_cash_usd=float(custom_cash),
            package_statuses={
                "Suitability": PreTradeTrafficLight.GREEN,
                "Regulatory": PreTradeTrafficLight.GREEN,
                "Operations": PreTradeTrafficLight.GREEN,
            },
            overall_pretrade_status=PreTradeTrafficLight.GREEN,
        )
        custom_context = UnstructuredContext(
            ips_summary=custom_ips,
            product_memo=custom_memo,
            advisor_note=custom_note,
            investor_challenge_note=custom_challenge,
        )
        baseline = evaluate_brokerage_pretrade_rules(custom_order)
        ml_score = _HORIZON_SCORER.score_order(custom_order)
        decision = auditor.audit_order(custom_order, custom_context)

        out_l, out_r = st.columns(2)
        with out_l:
            st.markdown(
                f"**Deterministic overall status:** {_light_badge(baseline['overall_status'])}"
            )
            st.metric(
                "Risk attributed from Enrichment Fact Data",
                f"{ml_score['anomaly_probability']:.2f} ({ml_score['risk_band']})",
            )
            st.json(baseline)
        with out_r:
            st.markdown(f"**Jev control action:** {_action_badge(decision.action)}")
            if decision.action in {"ESCALATE_TO_CONTROLS", "UPHOLD_BLOCK_RED"}:
                st.error(decision.root_cause_summary)
            elif decision.action in {"ALREADY_BLOCKED_RED", "ROUTE_CHALLENGE_TO_CONTROLS"}:
                st.warning(decision.root_cause_summary)
            else:
                st.success(decision.root_cause_summary)
            st.json(decision.jev_output.model_dump())

# ── Tab 3: Audit Copilot Chat (uses LLM_MODEL_NAME / LLM_BASE_URL) ───────────
with tab_chat:
    active_model = openrouter_model.strip() or os.getenv("LLM_MODEL_NAME", "openai/gpt-4o-mini")
    st.subheader("Audit copilot chat")
    st.caption(
        "Ask questions about the current audit queue, `SUIT-01` Time Horizon checks, "
        "or Jev `Noul` / `Choice` / `Score` decisions."
    )

    if "copilot_messages" not in st.session_state:
        st.session_state["copilot_messages"] = []

    if st.session_state["copilot_messages"]:
        if st.button("Clear chat", icon=":material/delete:"):
            st.session_state["copilot_messages"] = []
            st.rerun()

    for msg in st.session_state["copilot_messages"]:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    user_prompt = st.chat_input(
        "Ask about CASE-002, why SUIT-01 passed as GREEN, or threshold impact..."
    )
    if user_prompt:
        st.session_state["copilot_messages"].append(
            {"role": "user", "content": user_prompt}
        )
        with st.chat_message("user"):
            st.markdown(user_prompt)

        system_prompt = build_audit_context_prompt(
            evaluations=evaluations,
            miss_prob_cutoff=miss_prob_cutoff,
            severity_cutoff=severity_cutoff,
        )
        with st.chat_message("assistant"):
            try:
                reply = ask_audit_copilot(
                    messages=st.session_state["copilot_messages"],
                    system_prompt=system_prompt,
                    api_key_override=openrouter_api_key.strip() or None,
                    model_override=active_model,
                )
                st.markdown(reply)
                st.session_state["copilot_messages"].append(
                    {"role": "assistant", "content": reply}
                )
            except RuntimeError as exc:
                st.error(str(exc), title="Chat request failed")
