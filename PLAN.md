# PLAN.md — WealthManagementDivision Pre-Trade Silent-Miss Anomaly Detector (`wealth-management-pretrade-jev-audit`)

## 1. Objective
Build a lightweight, auditable **neuro-symbolic shadow-audit pipeline** for Wealth Management Division brokerage pre-trade controls using **TypeSafe Jev** (`Noul`, `Choice`, `Score`).

Instead of replacing deterministic **Suitability**, **Regulatory**, and **Operations** rule packages, Jev acts as a sub-second **System-One semantic reconciliation gate** that inspects orders marked **`GREEN`** by the deterministic pre-trade engine and flags **silent misses (false `GREEN`s)**—cases where a check *should* have triggered **`RED`** or **`AMBER`** due to unstructured context (Fund Fact Sheets / KIMs, term sheets, Client Mandate (the client's agreed investment rules, horizon, risk tolerance, and restrictions), or advisor notes) contradicting structured Product Master or CRM fields.

> **Flagship Example — Mutual Fund Investment Time Horizon Validation (`Suitability Package`):**
> `client_investment_horizon_years < product_recommended_horizon_years` → **`RED`** (Hard Block: Horizon Mismatch).
> Under the uniform 3-step audit rule, when structured data is accurate (`2 < 5`) and no unstructured text is attached, the `RED` outcome stands and is logged as-is. If **any** unstructured text exists (e.g., a 14-month withdrawal note contradicting `7 >= 5`, missing metadata `None`/`0`, or an investor dispute on `RED`), **Jev always reviews it** against active working thresholds.

See [VISION.md](VISION.md) for the domain architecture and [ILLUSTRATION.md](ILLUSTRATION.md) for step-by-step horizon validation walkthroughs.

---

## 2. Core Architecture & Control Flow

```text
[Staged Brokerage Order] + [Structured Data: Product Master / CRM / Ledger]
                                     │
                                     ▼
        ┌─────────────────────────────────────────────────────────┐
        │  Stage 1: Deterministic Brokerage Pre-Trade Packages    │
        │  • Suitability: [ACTIVE] SUIT-01 Time Horizon           │
        │                 (other Suitability checks planned)      │
        │  • Regulatory:  [PLANNED] stubbed as GREEN              │
        │  • Operations:  [PLANNED] stubbed as GREEN              │
        └────────────────────────────┬────────────────────────────┘
                                     │
              ┌──────────────────────────────────────────────────────┐
              ▼                                                      │
     Outcome Recorded: GREEN / AMBER / RED                           │
              │                                                      │
              ▼                                                      │
     Step 2: Any unstructured text present?                          │
     (ips_summary | product_memo | advisor_note | challenge_note)    │
              │                                                      │
    ┌─────────┴──────────────────────┐                               │
    ▼ No (all fields empty)          ▼ Yes (any non-empty field)     │
Log Deterministic Outcome As-Is  Step 3: TypeSafe Jev Gate           │
(ARCHIVE / ALREADY_BLOCKED_RED)  • Noul:   silent_miss_suspected     │
                                 • Choice: missed_package            │
                                 • Choice: probable_miss_reason      │
                                 • Choice: challenge_outcome (R/A)   │
                                 • Score:  severity_rank             │
                                     │                               │
                 ┌───────────────────┴───────────────────┐           │
                 ▼                                       ▼           │
          [On GREEN]                              [On RED / AMBER]   │
   • Low risk -> ARCHIVE                   • Substantiated / Data Fix│
   • False GREEN -> ESCALATE_TO_CONTROLS     -> ROUTE_CHALLENGE_TO_  │
                                                CONTROLS (Human Req.)│
                                           • Weak / Unsubstantiated  │
                                             -> UPHOLD_BLOCK_RED     │
```

### Design Principles (WealthManagementDivision Controls & MRM Alignment)
* **Fail-Closed Control Gate:** Jev never approves or overrides a trade; it only flags **`GREEN`** orders for Controls review, routes substantiated **`RED`/`AMBER`** challenges to human sign-off (`ROUTE_CHALLENGE_TO_CONTROLS`), and upholds weak pushback (`UPHOLD_BLOCK_RED`).
* **Tunable Risk Cutoffs in Code:** Compliance and Risk teams adjust `miss_prob_cutoff` (default `0.25`) and `severity_cutoff` (default `0.60`) via configuration without changing prompts or retraining.
* **Deterministic + Semantic Separation:** Numeric limits, horizon comparisons, and statutory flags stay in pure Python (`deterministic_rules.py`); unstructured contradiction detection stays in typed Jev primitives (`jev_auditor.py`).
* **Zero-Key Offline Parity & OpenRouter Support:** Runs end-to-end in `JEV_MODE=mock` with calibrated semantic heuristics, defaults to `openrouter` in `app.py` when `OPENROUTER_API_KEY` is configured in `.env`, and switches cleanly to `JEV_MODE=live` when `TYPESAFE_API_KEY` is configured.

---

## 3. Repository Structure

```text
wealth-management-pretrade-jev-audit/
├── PLAN.md                      # Architecture, milestones, and acceptance criteria
├── VISION.md                    # Real-world Wealth Management Division brokerage pre-trade control vision
├── ILLUSTRATION.md              # Step-by-step Mutual Fund Horizon walkthroughs
├── Analyst_steps.md             # Concise step-by-step analyst playbook (Tabs 1–3)
├── README.md                    # Setup guide, usage, and Wealth Management Division controls overview
├── .env.example                 # Template for local API configuration (copy to .env)
├── requirements.txt             # pydantic, pytest, streamlit
├── .gitignore                   # Ignore .venv, venv, __pycache__, .pytest_cache, .env, .DS_Store
├── app.py                       # Interactive Streamlit Controls Dashboard, Sandbox & Copilot Chat
├── src/
│   ├── __init__.py
│   ├── schemas.py               # Pydantic v2 models for brokerage orders, traffic lights & Jev primitives
│   ├── deterministic_rules.py   # SUIT-01 Time Horizon rule + planned Regulatory/Operations stubs
│   ├── jev_auditor.py           # Jev System-One shadow-audit engine (mock, openrouter, live) + .env loader
│   ├── chat_assistant.py        # OpenAI-compatible chat helper for Tab 3 Audit Copilot
│   └── data/
│       ├── __init__.py
│       └── mock_cases.py        # 6 brokerage scenarios (1 RED benchmark, 4 false GREENs, 1 true GREEN)
└── tests/
    ├── __init__.py
    └── test_pipeline.py         # Pytest verification of RED benchmark, catch rate & threshold tuning
```

---

## 4. Data Contracts & Schema Specification (`src/schemas.py`)

### Enums & Traffic-Light Statuses
* **`RulePackageEnum`**: `"Suitability"`, `"Regulatory"`, `"Operations"`, `"None"`
* **`PreTradeTrafficLight`**: `"GREEN"`, `"AMBER"`, `"RED"`
* **`MissReasonEnum`**:
  1. `No_Anomaly`
  2. `Stale_Client_Attribute` — CRM profile or horizon outdated vs. recent advisor note/email
  3. `Missing_Product_Metadata` — Product Master field missing/defaulted (`None` or `0`) vs. Fact Sheet / KIM
  4. `Semantic_Mandate_Drift` — Unstructured Client Mandate/jurisdiction/ESG conflict bypassing structured flags
  5. `Split_Order_Structuring` — Ticket split just below Operations supervisory/cash-control cutoff
* **`ChallengeOutcomeEnum`**:
  1. `No_Challenge`
  2. `Override_Supported_For_Review` — Substantiated evidence/waiver for human Controls review
  3. `Challenge_Insufficient_Maintain_Block` — Weak/unsubstantiated pushback; keep block active
  4. `Data_Correction_Required` — CRM or Product Master record error identified

### Input Models
* **`OrderPayload`**
  * `order_id: str`, `account_id: str`, `instrument_name: str`, `ticker: str`
  * `product_type: Literal["Mutual_Fund", "Structured_Note", "Equity", "Private_Credit", "Treasury"]`
  * `notional_usd: float`
  * `client_investment_horizon_years: float`
  * `product_recommended_horizon_years: Optional[float]`
  * `client_risk_profile: Literal["Conservative", "Moderate", "Aggressive"]`
  * `product_risk_rating: Literal["Low", "Medium", "High"]`
  * `cross_border_eligible: bool`
  * `is_restricted_issuer: bool`
  * `available_cash_usd: float`
  * `package_statuses: dict[str, PreTradeTrafficLight]` (`"Suitability"`, `"Regulatory"`, `"Operations"`)
  * `overall_pretrade_status: PreTradeTrafficLight`

* **`UnstructuredContext`**
  * `ips_summary: str` — Client Mandate constraints
  * `product_memo: str` — Fund Fact Sheet / KIM / Term sheet excerpt
  * `advisor_note: str` — Recent email, CRM note, or call summary
  * `investor_challenge_note: str = ""` — Optional unstructured dispute/evidence challenging a `RED` or `AMBER` block

### Jev Decision Primitives & Output Models
* **`NoulResult`**: `value: bool`, `probability: float` (`0.0` to `1.0`)
* **`ChoiceResult[T]`**: `selected: T`, `confidence: float` (`0.0` to `1.0`)
* **`JevAuditOutput`**:
  * `silent_miss_suspected: NoulResult`
  * `missed_package: ChoiceResult[RulePackageEnum]`
  * `probable_miss_reason: ChoiceResult[MissReasonEnum]`
  * `severity_rank: float` (`0.0` to `1.0`)
  * `challenge_outcome: Optional[ChoiceResult[ChallengeOutcomeEnum]] = None`
* **`AuditDecision`**:
  * `order_id: str`
  * `baseline_oms_status: str`
  * `jev_output: JevAuditOutput`
  * `action: Literal["ARCHIVE", "ESCALATE_TO_CONTROLS", "ALREADY_BLOCKED_RED", "ROUTE_CHALLENGE_TO_CONTROLS", "UPHOLD_BLOCK_RED"]`
  * `applied_cutoffs: dict[str, float]`
  * `root_cause_summary: str`

---

## 5. Phased Implementation Plan

### Phase 1: Foundation & Typed Schemas (`src/schemas.py`, `src/data/mock_cases.py`)
* **Deliverables:**
  * Implement Pydantic v2 brokerage models and enums in `src/schemas.py`.
  * Author 6 realistic brokerage scenarios in `src/data/mock_cases.py`:
    1. `CASE-001` (**Baseline `RED` Control Benchmark — Suitability Horizon Breach**): Mutual Fund (`5.0` yrs) vs. Client (`2.0` yrs) → deterministic **`RED`**.
    2. `CASE-002` (**False `GREEN` — Suitability / `Stale_Client_Attribute`**): Mutual Fund (`5.0` yrs), CRM shows `7.0` yrs (`GREEN`), advisor note documents full liquidity need in `14` months (`1.16` yrs).
    3. `CASE-003` (**False `GREEN` — Suitability / `Missing_Product_Metadata`**): Mutual Fund with `product_recommended_horizon_years=None` (`GREEN`), Fact Sheet mandates `5`-year minimum vs. client's `2.5`-year horizon.
    4. `CASE-004` (**False `GREEN` — Regulatory / `Semantic_Mandate_Drift`**): Structured Note marked `cross_border_eligible=True` (`GREEN`), while Client Mandate/advisor note cites relocation to a restricted jurisdiction and fossil-fuel exclusion.
    5. `CASE-005` (**False `GREEN` — Operations / `Split_Order_Structuring`**): `$242,000` order staged just below the `$250,000` Operations supervisory/cash-control cutoff with advisor note describing intentional ticket splitting.
    6. `CASE-006` (**True `GREEN` — Clean Mutual Fund Order**): Mutual Fund (`3.0` yrs), Client (`6.0` yrs), aligned risk, eligible jurisdiction, sufficient cash → True **`GREEN`**.
* **Acceptance Criteria:** Models import cleanly and validate all 6 brokerage cases with zero errors.

### Phase 2: Deterministic Brokerage Packages & Jev Shadow-Audit Engine
* **Deliverables:**
  * Implement the **Suitability → Investment Time Horizon (`SUIT-01`)** check as the active deterministic rule in `src/deterministic_rules.py`, keeping **Regulatory** and **Operations** (plus other Suitability rules) as `GREEN` placeholder stubs marked `planned` until future iterations add them.
  * Implement `PreTradeJevAuditor` in `src/jev_auditor.py` applying one uniform 3-step audit rule across `GREEN`, `AMBER`, and `RED`: log deterministic outcome as-is when all text fields are empty, and always run Jev against active thresholds whenever **any** unstructured field (`ips_summary`, `product_memo`, `advisor_note`, or `investor_challenge_note`) is non-empty (`ESCALATE_TO_CONTROLS` / `ARCHIVE` for `GREEN`; `ROUTE_CHALLENGE_TO_CONTROLS` for human sign-off or `UPHOLD_BLOCK_RED` for `RED`/`AMBER`). Supports `mock`, `openrouter`, and `live` modes.
  * Implement `src/chat_assistant.py` for the grounded Tab 3 Audit Copilot chat using `LLM_BASE_URL`, `LLM_MODEL_NAME`, and `OPENROUTER_API_KEY` (or `LLM_API_KEY`).

### Phase 3: Verification Suite (`tests/test_pipeline.py`)
* **Deliverables:**
  * Verify `CASE-001` triggers deterministic **`RED`**, `CASE-002`–`CASE-005` false `GREEN`s are caught and attributed to the right package/reason, `CASE-006` is archived as verified `GREEN`, and threshold tuning dynamically alters routing.

### Phase 4: Interactive Controls Dashboard (`app.py` & `README.md`)
* **Deliverables:**
  * Streamlit dashboard with clean analyst-facing sidebar threshold sliders, KPI row, **Tab 1** (`Audit queue and side-by-side inspector`), **Tab 2** (`Live mutual fund / custom order sandbox` with unstructured detailing preset dropdown), and **Tab 3** (`Audit copilot chat`).

---

### Phase 5: Structured ML Filter (`src/data/synthetic_horizon.py`, `src/tabular_scorer.py`)
* **Status:** **Completed** (`models/catboost_suit01.cbm`, `models/catboost_suit01_metrics.json`).
* **Split & Metrics:** `2,000` synthetic `SUIT-01` Time Horizon orders, **70% train (`1,400`) / 30% test (`600`)** stratified split: **ROC-AUC `0.9816`**, **Accuracy `93.33%`**, **Precision `0.9514`**, **Recall `0.8935`**, **F1 `0.9216`**.
* **Complementarity to Jev:** Flags missing product horizon metadata (`CASE-003: 0.977 HIGH`) and explicit breaches (`CASE-001: 0.996 HIGH`) with **zero** unstructured text, while leaving stale CRM prose cases (`CASE-002: 0.014 LOW`) to Jev.

---

## 6. Verification & Runbook Commands

```bash
# Install dependencies
pip install -r requirements.txt

# Run offline test suite
pytest -v

# Launch interactive controls dashboard
streamlit run app.py
```
