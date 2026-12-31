# Analyst_steps.md — How to Use the Pre-Trade Jev Shadow Audit App

A concise, end-to-end analyst playbook covering all three tabs in sequence.

> **Scope Reminder:** Only **Investment Time Horizon (`SUIT-01`)** under the **Suitability** package is active today. Other Suitability checks, **Regulatory**, and **Operations** are planned extensions. *(In `src/data/mock_cases.py`, `CASE-004` and `CASE-005` illustrate future Regulatory/Operations scenarios.)*

---

## Step 0 — Set Your Risk Appetite (Sidebar)
1. Adjust **`Noul miss_prob_cutoff`** *(default `0.25`)* — lower catches more potential false `GREEN`s; higher reduces alerts.
2. Adjust **`Score severity_cutoff`** *(default `0.60`)* — controls when high-severity mismatches escalate automatically.

---

## Step 1 — Tab 1: Audit Queue & Side-by-Side Inspector *(Triage & Decide)*
1. Scan the **KPI row** for counts of deterministic `RED` blocks, false `GREEN`s caught by Jev, and verified true `GREEN`s.
2. Open the **Audit Queue** table—note **`Risk attributed from Enrichment Fact Data`** *(structured CatBoost ML score, catches missing metadata like `CASE-003` even without text)*, **`Risk probability value from unstructured data feed`** *(Jev `Noul` probability, catches text-only contradictions like `CASE-002`)*, and **`Urgency Score`** *(`0` None / `1` Medium / `2` High)*—and focus on rows marked **`ESCALATE_TO_CONTROLS`**.
3. Use the dropdown to open each escalated case in the **Side-by-Side Inspector**:
   - **Left (`What brokerage rule packages saw`):** Verify why structured fields returned `GREEN` (e.g., stale 7-year CRM horizon or missing `None` product horizon).
   - **Right (`What Jev System-One found`):** Read the **unstructured context**, check `Noul` `P(miss)`, `Choice` (`Missed Package` + `Root Cause`), `Score`, and the **Root-cause audit brief**.
4. Make the human-in-the-loop call: **confirm escalation / remediate data** (update CRM or Product Master) or **dismiss as clean**.

---

## Step 2 — Tab 2: Live Mutual Fund / Custom Order Sandbox *(Test "What-If" & Challenge Cases)*
1. Pick a scenario from **`Simulate unstructured detailing preset`**—including the two **`RED` investor challenge** presets (*supported ring-fenced cash/waiver* vs. *weak pushback*)—or type your own order numbers, fact sheet excerpt, advisor note, and optional **`Investor challenge note`**.
2. Click **`Run Suitability SUIT-01 + Jev shadow audit`**.
3. Every outcome (`GREEN`, `AMBER`, `RED`) follows the same uniform audit rule:
   - **No unstructured text at all** → deterministic outcome stands and is logged (`ARCHIVE` / `ALREADY_BLOCKED_RED`).
   - **Any unstructured text present** → Jev reviews it against active cutoffs: **`ESCALATE_TO_CONTROLS` / `ARCHIVE`** on `GREEN`, or **`ROUTE_CHALLENGE_TO_CONTROLS`** *(human sign-off — never auto-approved)* / **`UPHOLD_BLOCK_RED`** on `RED`/`AMBER`.

---

## Step 3 — Tab 3: Audit Copilot Chat *(Investigate & Document)*
1. Ask plain-English follow-up questions about the current **Audit Queue** (the copilot already has the active cutoffs, `SUIT-01` statuses, and Jev's `Noul` / `Choice` / `Score` outputs in context).
   - *"Why did `CASE-002` pass as `GREEN` and get escalated?"*
   - *"Summarize all escalated Suitability cases in 3 bullets for my review note."*
   - *"What changes if I raise `miss_prob_cutoff` to `0.90`?"*
2. Paste any custom **Sandbox** output into chat if you want the copilot to explain or draft a supervisory summary for it.
3. Click **`Clear chat`** before starting a fresh review session. *(If the copilot reports a missing API key, ask your admin to verify `OPENROUTER_API_KEY` is set in `.env`.)*
