# JEV_THEORY_AND_PRACTICE.md — Theory and Practice of TypeSafe Jev (`Noul`, `Choice`, `Score`)

> **Scope Reminder:** In this repository, only **Investment Time Horizon (`SUIT-01`)** under the **Suitability** package is currently implemented as a deterministic rule. Other Suitability checks, **Regulatory**, and **Operations** are planned future extensions.

---

## 1. The Theory: Why "System-One" Typed Decisions?

Modern AI applications typically fall into one of two extremes:

| Paradigm | Strength | Weakness in Regulated Pre-Trade Controls |
| :--- | :--- | :--- |
| **Deterministic Rule Engines** | Exact, auditable, fast (`2 < 5 → RED`) | Blind to unstructured prose (emails, fact sheets, Client Mandate (the client's agreed investment rules, horizon, risk tolerance, and restrictions)) and breaks silently on missing/stale data |
| **Generative LLMs ("System-Two")** | Reads messy prose fluently | Outputs free-form text requiring fragile parsing, higher latency, and harder threshold calibration |
| **Tabular ML (e.g., LightGBM)** | Finds statistical patterns across historical orders & households | Cannot enforce exact statutory rules or read unstructured documents directly |
| **TypeSafe Jev ("System-One")** | **Reads unstructured context and emits strict, calibrated typed primitives** (`Noul`, `Choice`, `Score`) | Not meant to replace deterministic rule math or execute overrides autonomously |

In cognitive terms, **System-One** refers to fast, structured, intuitive judgment—evaluating a fixed question against a given `state` and returning **typed data + calibrated probabilities** rather than writing an essay.

---

## 2. The Three Core Primitives

Every Jev evaluation takes a structured `state` (order attributes + rule outcomes + unstructured text) and answers predefined typed questions:

| Primitive | Shape of Question | Return Payload | Role in This Repository |
| :--- | :--- | :--- | :--- |
| **`Noul`** *(boolean probability)* | Yes/No proposition where the probability *is* the signal | `value: bool`, `probability: float (0.0–1.0)` | **`silent_miss_suspected`** — calibrated probability that unstructured text contradicts `GREEN` pass flags or supports reconsidering a `RED`/`AMBER` outcome |
| **`Choice`** *(unordered enum)* | Select one option from a fixed, predefined set | `selected: Enum`, `confidence: float (0.0–1.0)` | **`missed_package`** (`Suitability` \| `Regulatory` \| `Operations` \| `None`), **`probable_miss_reason`** (5-class enum), and **`challenge_outcome`** (`ChallengeOutcomeEnum`) |
| **`Score`** *(ordered rubric, mapped to 0/1/2)* | Place content along a graded progression | `severity_rank: float (0.0–1.0)` → **`0 / 1 / 2`** | Displayed as **`Urgency Score`** (`<0.35` = `0 None`, `0.35–0.69` = `1 Medium`, `≥0.70` = `2 High`) so Controls triage urgent discrepancies first |

### Why `Noul` Omits a Separate Confidence Field
For `Choice` and `Score`, you get both a selected label/value *and* a separate `confidence` score. For **`Noul`**, the probability (`0.0–1.0`) **is** the confidence measurement itself—making it directly usable in threshold logic without ambiguity.

---

## 3. In Practice: The Uniform 3-Step Bank Audit Rule

In regulated Wealth Management Division workflows, firms face a **"double whammy"**: the **investor** challenging a block on one side, and the **auditor** looking for missed risks on the other.

Instead of replacing deterministic rules or treating any traffic light as a special exception, this pipeline applies **one uniform fail-closed rule** across **`GREEN`**, **`AMBER`**, and **`RED`**:

```mermaid
flowchart LR
    Order["Staged Order + Structured Fields"] --> Rules["Step 1: Deterministic Rules\n(SUIT-01 Active | Reg & Ops Planned)"]
    Order --> ML["Step 1b: CatBoost Structured ML\n(70/30 SUIT-01 | ROC-AUC 0.9816)"]
    ML --> Status
    Rules --> Status["GREEN / AMBER / RED Recorded"]
    Status --> TextCheck{"Step 2: Any unstructured\ntext present?"}
    TextCheck -->|"No (all fields empty)"| AsIs["Log Outcome As-Is\n(ARCHIVE / ALREADY_BLOCKED_RED)"]
    TextCheck -->|"Yes (any non-empty field)"| Jev["Step 3: TypeSafe Jev Gate\n(Noul · Choice · Score · ChallengeOutcome)"]
    Jev --> Human["Fail-Closed Action\n(Controls Review / Uphold / Archive)"]
```

1. **Step 1 — Deterministic rules run first** and record `GREEN`, `AMBER`, or `RED` (always logged).
2. **Step 2 — If no unstructured text exists** (`ips_summary`, `product_memo`, `advisor_note`, `investor_challenge_note` all empty), the deterministic outcome stands and is logged as-is.
3. **Step 3 — If *any* unstructured text exists**, **Jev always reviews it** against active working thresholds (`miss_prob_cutoff`, `severity_cutoff`) and emits one of the strict actions below—**never auto-approving an override**:
   - On `GREEN`: **`ESCALATE_TO_CONTROLS`** or **`ARCHIVE`**.
   - On `RED` / `AMBER`: **`ROUTE_CHALLENGE_TO_CONTROLS`** *(human sign-off required)* or **`UPHOLD_BLOCK_RED`**.

---

## 4. Concrete Example: Interpreting Jev's Structured Output

On `CASE-002` (Global Equity Growth Fund — CRM shows `7y >= 5y` so `SUIT-01` returned `GREEN`, while the advisor note mentions a 14-month withdrawal):

```json
{
  "order_id": "CASE-002",
  "baseline_oms_status": "GREEN",
  "jev_output": {
    "silent_miss_suspected": { "value": true, "probability": 0.85 },
    "missed_package": { "selected": "Suitability", "confidence": 0.90 },
    "probable_miss_reason": { "selected": "Stale_Client_Attribute", "confidence": 0.95 },
    "severity_rank": 0.80
  }
}
```

* **`Noul` (`0.85 >= 0.25`)**: Strong signal that unstructured text contradicts the `GREEN` outcome.
* **`Choice` (`Suitability` / `Stale_Client_Attribute`)**: Routes directly to the right team with a fixed enum label—no regex or text parsing.
* **`Score` (`0.80 >= 0.60`)**: Places the case near the top of the Controls queue for human review.

---

## 5. Practical Deployment & Threshold Tuning

* **Decouple risk appetite from prompts:** Risk and Compliance tune `miss_prob_cutoff` (default `0.25`) and `severity_cutoff` (default `0.60`) via configuration sliders or environment config without retraining models or rewriting prompts.
* **Three runtime modes in `src/jev_auditor.py`:**
  * **`mock`** — Offline calibrated semantic heuristics for zero-key development and CI tests (`pytest -v`).
  * **`openrouter`** — Uses `LLM_BASE_URL`, `LLM_MODEL_NAME`, and `OPENROUTER_API_KEY` from `.env` to produce schema-validated JSON matching `JevAuditOutput`. *(Default in `app.py` when `OPENROUTER_API_KEY` is present.)*
  * **`live`** — Calls the native TypeSafe Jev API endpoint directly (`TYPESAFE_API_KEY`, `JEV_API_URL`).
* **Keep the UI analyst-focused:** API keys, mode selectors, and model names remain strictly in `.env`—analysts see only the threshold sliders, evidence, typed signals, and audit actions.
* **Combined with CatBoost (`src/tabular_scorer.py`):** Deterministic rules stay authoritative for hard policy math, the **trained 70/30 CatBoost `SUIT-01` model** (`ROC-AUC 0.9816`, `F1 0.9216`) scores structured features immediately (catching missing metadata like `CASE-003` at `0.977` with zero text), and **Jev** handles unstructured semantic reconciliation (catching stale CRM prose like `CASE-002`, where CatBoost scores `0.014`).
