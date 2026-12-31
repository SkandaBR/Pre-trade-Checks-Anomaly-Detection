# WealthManagementDivision Pre-Trade Silent-Miss Anomaly Detector (`wealth-management-pretrade-jev-audit`)

A lightweight, auditable **neuro-symbolic shadow-audit pipeline** for Wealth Management Division brokerage pre-trade controls powered by **TypeSafe Jev** (`Noul`, `Choice`, `Score`).

> **What does "neuro-symbolic shadow-audit pipeline" mean?**
> - **Symbolic** = exact, written rules (`SUIT-01`: `client_horizon < product_horizon → RED`).
> - **Neuro** = AI/ML models (**CatBoost** on structured fact data + **TypeSafe Jev** on unstructured notes, fact sheets, and Client Mandates).
> - **Shadow-audit** = runs alongside the rule engine without replacing it or auto-approving trades—flagging discrepancies so **humans stay in charge**.
>
> *In one line: "Rules give you certainty, AI gives you awareness beyond the obvious, and humans make the final call."*

> **Scope:** Only **Investment Time Horizon (`SUIT-01`)** under **Suitability** is implemented today; other Suitability, **Regulatory**, and **Operations** checks are planned.

---

## Documentation Index

| Page | Read This For |
| :--- | :--- |
| **[VISION](VISION)** | 3-package brokerage architecture, traffic lights, false `GREEN`s, and the uniform 3-step audit diagram |
| **[JEV_THEORY_AND_PRACTICE](JEV_THEORY_AND_PRACTICE)** | System-One theory, `Noul` / `Choice` / `Score` (`0`/`1`/`2`), and runtime tuning |
| **[ILLUSTRATION](ILLUSTRATION)** | Step-by-step `SUIT-01` horizon walkthroughs (Scenarios A / B / C) with JSON payloads |
| **[PLAN](PLAN)** | Data contracts (`src/schemas.py`), phases, 70/30 CatBoost metrics, and runbook |
| **[Analyst_steps](Analyst_steps)** | Concise playbook for using Tabs 1–3 in the Streamlit dashboard |

---

## Quick Architecture Snapshot

| Layer | Type | Module | Key Fact |
| :--- | :---: | :--- | :--- |
| **1. Deterministic Rules** | Symbolic | `src/deterministic_rules.py` | Active: `SUIT-01` Time Horizon (`Regulatory`/`Operations` planned stubs) |
| **2. CatBoost Structured ML** | Neuro (Tabular) | `src/tabular_scorer.py` | 70/30 synthetic split (`ROC-AUC 0.9816`, `F1 0.9216`); flags missing metadata (`CASE-003: 0.977`) |
| **3. TypeSafe Jev Gate** | Neuro (Semantic) | `src/jev_auditor.py` | Reviews **any** unstructured text on `GREEN`/`AMBER`/`RED` (`Noul`, `Choice`, `Score`) |
| **4. Audit Copilot Chat** | Assistant | `src/chat_assistant.py` | Tab 3 Q&A grounded in the live audit queue and Jev outputs |

---

## Quickstart

```bash
pip install -r requirements.txt
cp .env.example .env       # optional: add OPENROUTER_API_KEY for live LLM mode
pytest -v                  # 9 offline tests (JEV_MODE=mock + trained CatBoost model)
python -m src.tabular_scorer  # optional: re-train 70/30 CatBoost model
streamlit run app.py
```

| Mode | Trigger (`.env`) | Behavior |
| :--- | :--- | :--- |
| **`openrouter`** *(default with key)* | `OPENROUTER_API_KEY` set | Uses `LLM_BASE_URL` & `LLM_MODEL_NAME` for Jev JSON + Tab 3 chat |
| **`mock`** *(offline fallback)* | No key set | Calibrated local heuristics, zero API calls |
| **`live`** | `JEV_MODE=live` + `TYPESAFE_API_KEY` | Direct TypeSafe Jev API endpoint |
