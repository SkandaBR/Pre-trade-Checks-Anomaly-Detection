# WealthManagementDivision Pre-Trade Silent-Miss Anomaly Detector (`wealth-management-pretrade-jev-audit`)

A lightweight, auditable **neuro-symbolic shadow-audit pipeline** for Wealth Management Division brokerage pre-trade controls powered by **TypeSafe Jev** (`Noul`, `Choice`, `Score`).

> **What does "neuro-symbolic shadow-audit pipeline" mean?**
> - **Symbolic** = exact, written rules (`SUIT-01`: `client_horizon < product_horizon → RED`).
> - **Neuro** = AI/ML models (**CatBoost** for structured fact data + **TypeSafe Jev** for unstructured notes, fact sheets, and Client Mandates).
> - **Shadow-audit** = runs alongside the rule engine without replacing it or auto-approving trades—flagging discrepancies so **humans stay in charge**.
>
> *In one line: "Rules give you certainty, AI gives you awareness beyond the obvious, and humans make the final call."*

## Current Scope vs. Future Packages

> **Scope Note:** This repository currently implements **one** deterministic pre-trade check: **Investment Time Horizon (`SUIT-01`)** inside the **Suitability** package. All other checks across **Suitability**, **Regulatory**, and **Operations** are planned roadmap extensions to be introduced later.

Deterministic brokerage pre-trade rule engines evaluate orders across three core control packages and emit traffic-light outcomes (`GREEN`, `AMBER`, `RED`):

- **Suitability** — **Implemented:** Investment time horizon (`SUIT-01`). *Planned later:* risk profile alignment, product complexity, liquidity, and concentration limits.
- **Regulatory** *(Planned later)* — Restricted issuer lists, cross-border solicitation eligibility, investor classification, MNPI walls, and mandate exclusions.
- **Operations** *(Planned later)* — Buying power/cash readiness, cut-off times, minimum lot sizes, SSI, signatory authority, and split-order controls.

When structured data is clean, `SUIT-01` blocks horizon breaches reliably (e.g., Mutual Fund horizon `2 < 5` years → **`RED`**). However, the rule emits **false `GREEN`s** when Product Master fields are missing/defaulted (`None` / `0`), CRM client attributes are stale, or unstructured prose (Fund Fact Sheets, Client Mandate (the client's agreed investment rules, horizon, risk tolerance, and restrictions), advisor notes) contradicts structured flags.

## Neuro-Symbolic Architecture

> **In plain English:** *Neuro-Symbolic* means combining **strict, exact rules ("Symbolic")** with **AI/ML pattern recognition and language reading ("Neuro")**—instead of trusting only one or the other. *"Rules give you certainty, AI gives you awareness beyond the obvious, and humans stay in charge."*

| Layer | Type | What It Does | Why It's Needed |
| :--- | :---: | :--- | :--- |
| **Stage 1 — Deterministic Rules** (`src/deterministic_rules.py`) | **Symbolic** | Exact policy math (`SUIT-01`: `client_horizon < product_horizon → RED`). `Regulatory` and `Operations` are `GREEN` stubs marked `planned`. | Auditors require 100% deterministic, repeatable math for hard policy rules—not probabilities. |
| **Stage 2 — CatBoost Structured ML** (`src/tabular_scorer.py`) | **Neuro (Tabular ML)** | Trained on a **70% / 30%** stratified synthetic `SUIT-01` dataset (`2,000` orders; test **ROC-AUC `0.9816`**, **Accuracy `93.33%`**, **F1 `0.9216`**). | Scores **structured enrichment fact data only**—catches explicit breaches (`CASE-001: 0.996`) and **missing metadata** (`CASE-003: 0.977`) before any text arrives, while leaving text-only stale CRM cases (`CASE-002: 0.014`) for Jev. |
| **Stage 3 — TypeSafe Jev System-One Gate** (`src/jev_auditor.py`) | **Neuro (Semantic)** | Applies one uniform fail-closed rule to **every** outcome (`GREEN`, `AMBER`, and `RED`)—covering both sides of the banking "double whammy" (the **investor** challenging a block and the **auditor** looking for missed risks). | Reads unstructured prose (Client Mandate, fact sheets, advisor notes, challenges) into strict typed signals (`Noul`, `Choice`, `Score`). |
   - **No unstructured text at all:** The deterministic outcome stands and is logged as-is (no wasted call with nothing extra to read).
   - **Any unstructured text present** (`ips_summary`, `product_memo`, `advisor_note`, or `investor_challenge_note`): **Jev always reviews it** against active working thresholds:
     - On **`GREEN`** → `ESCALATE_TO_CONTROLS` or `ARCHIVE` (catches silent false `GREEN`s).
     - On **`RED` / `AMBER`** → `ROUTE_CHALLENGE_TO_CONTROLS` *(human sign-off required — **never** auto-approved)* or `UPHOLD_BLOCK_RED`.
   - Primitives:
     - **`Noul`**: `silent_miss_suspected` (`bool` + calibrated probability)
     - **`Choice`**: `missed_package` (`Suitability` | `Regulatory` | `Operations` | `None`)
     - **`Choice`**: `probable_miss_reason` (`No_Anomaly` | `Stale_Client_Attribute` | `Missing_Product_Metadata` | `Semantic_Mandate_Drift` | `Split_Order_Structuring`)
     - **`Choice`**: `challenge_outcome` (`No_Challenge` | `Override_Supported_For_Review` | `Challenge_Insufficient_Maintain_Block` | `Data_Correction_Required`)
     - **`Score`**: `severity_rank` (`0.0` – `1.0`)
3. **Configurable Control Gate:** For `GREEN` audits, escalates to `ESCALATE_TO_CONTROLS` when `P(miss) >= miss_prob_cutoff` (default `0.25`) **or** `severity_rank >= severity_cutoff` (default `0.60`); otherwise archives as `ARCHIVE`.
4. **Controls Audit Copilot (`src/chat_assistant.py`):** Embedded chat tab (`Tab 3`) grounded in the live audit queue snapshot (`SUIT-01` outcomes, active cutoffs, and Jev's `Noul`/`Choice`/`Score` verdicts).

## Project Structure

```text
wealth-management-pretrade-jev-audit/
├── VISION.md                  # Real-world Wealth Management Division brokerage control vision
├── ILLUSTRATION.md            # Mutual Fund horizon walkthroughs (Scenarios A/B/C)
├── PLAN.md                    # Architecture, schemas, milestones & acceptance criteria
├── Analyst_steps.md           # Concise step-by-step analyst playbook (Tabs 1–3)
├── .env.example               # Template for local API configuration (copy to .env)
├── app.py                     # Streamlit Controls Dashboard, Sandbox & Audit Copilot Chat
├── requirements.txt           # pydantic>=2.0, pytest, streamlit, catboost, scikit-learn, pandas, numpy
├── models/
│   ├── catboost_suit01.cbm    # Trained 70/30 CatBoost SUIT-01 model artifact
│   └── catboost_suit01_metrics.json # Holdout test metrics (ROC-AUC 0.9816, F1 0.9216)
├── src/
│   ├── schemas.py             # Pydantic v2 models, enums & traffic-light contracts
│   ├── deterministic_rules.py # SUIT-01 Time Horizon rule + planned package stubs
│   ├── tabular_scorer.py      # CatBoost 70/30 trainer & offline inference scorer
│   ├── jev_auditor.py         # Jev shadow-audit gate (mock, openrouter, live) + .env loader
│   ├── chat_assistant.py      # OpenAI-compatible chat helper for Tab 3 Audit Copilot
│   └── data/
│       ├── mock_cases.py      # 6 brokerage scenarios (1 RED, 4 false GREENs, 1 true GREEN)
│       └── synthetic_horizon.py # Deterministic synthetic SUIT-01 dataset generator
├── tests/
│   └── test_pipeline.py       # Pytest verification suite (9 tests incl. CatBoost + Option B)
```

## Quickstart

```bash
# 1. Install dependencies
pip install -r requirements.txt

# 2. (Optional) Configure .env for OpenRouter — gitignored automatically
cp .env.example .env

# 3. Run offline pytest suite (uses JEV_MODE=mock + trained CatBoost model)
pytest -v

# (Optional) Re-train the 70/30 CatBoost SUIT-01 model from synthetic data
python -m src.tabular_scorer

# 4. Launch the interactive Streamlit Controls Dashboard
streamlit run app.py
```

### Runtime Modes (Configured via `.env` / Environment)

`src/jev_auditor.py` automatically loads `.env` using a zero-dependency helper (existing environment variables take precedence). The Streamlit UI intentionally hides API keys and mode selectors from analysts.

| Mode | Trigger | Behavior |
| :--- | :--- | :--- |
| **`openrouter`** *(app default when key is set)* | `OPENROUTER_API_KEY` (or `LLM_API_KEY`) in `.env` | Uses `LLM_BASE_URL` (default `https://openrouter.ai/api/v1`) and `LLM_MODEL_NAME` (default `openai/gpt-4o-mini`) for both the Jev JSON gate and Tab 3 Audit Copilot chat. |
| **`mock`** *(offline fallback)* | No `OPENROUTER_API_KEY` and no `JEV_MODE` set | Runs calibrated local semantic heuristics offline with zero API calls. |
| **`live`** | `JEV_MODE=live` + `TYPESAFE_API_KEY` | Calls the direct TypeSafe Jev endpoint (`JEV_API_URL`, default `https://api.typesafe.ai/v1/jev/evaluate`). |
