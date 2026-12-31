# VISION.md — WealthManagementDivision Brokerage Pre-Trade Controls & TypeSafe Jev Shadow Audit

> **Thesis:** Deterministic pre-trade rule engines are essential for exact numeric, statutory, and operational enforcement—and they must **never** be replaced by probabilistic models. Yet they share a structural blind spot: they only evaluate what is structured, populated, and current in the OMS/CRM. **TypeSafe Jev** (`Noul`, `Choice`, `Score`) closes that gap as a sub-second, **System-One semantic shadow-audit layer** that inspects `GREEN` orders for silent false negatives before risk turns into breach.

---

## 1. Real-World Brokerage Pre-Trade Architecture (3 Core Rule Packages)

In Wealth Management Division brokerage workflows, every staged order passes through three deterministic pre-trade control packages prior to Order Management System (OMS) routing. Each package operates over structured data from the Product Master, CRM/KYC Profile, Account Ledger, and Restricted Lists.

> **Current Implementation Scope:** This repository currently implements only the **Investment Time Horizon (`SUIT-01`)** check inside the **Suitability Package**. The remaining Suitability checks, along with the **Regulatory** and **Operations** packages below, represent the full target brokerage architecture to be introduced incrementally in future iterations.

| Rule Package | Implementation Status | Primary Mandate | Representative Checks |
| :--- | :---: | :--- | :--- |
| **Suitability Package** | **Implemented: `SUIT-01` (Time Horizon only)** *(others planned)* | Evaluates client-to-product fit before execution | • **Investment Time Horizon (`SUIT-01` — Implemented):** Compares mutual fund / structured product recommended holding horizon against the client's recorded investment time horizon<br>• *Planned:* **Risk Tolerance / Profile Alignment**, **Liquidity Needs**, **Product Complexity / Sophistication**, **Concentration Limits** |
| **Regulatory Package** | *Planned (future)* | Enforces statutory, cross-border, and fiduciary rules | • *Planned:* **Cross-Border Eligibility**, **Investor Classification**, **Restricted / Watch Lists**, **MNPI / Information Barriers**, **Wash-Sale / Tax-Lot Rules** |
| **Operations Package** | *Planned (future)* | Validates execution and settlement readiness | • *Planned:* **Cash / Margin Buying Power**, **Cut-Off Times**, **Minimum Investment / Lot Sizes**, **Standing Settlement Instructions (SSI)**, **Signatory / Account Authority** |

---

## 2. Traffic-Light Pre-Trade Outcomes (`GREEN` / `AMBER` / `RED`)

Every rule package emits a deterministic outcome, and the aggregated pre-trade verdict governs order routing:

| Outcome | Control Meaning | Operational Workflow | Example |
| :---: | :--- | :--- | :--- |
| **`GREEN`** | All Suitability, Regulatory, and Operations rules pass | **Straight-Through Processing (STP):** Order routes automatically to execution | Standard index ETF rebalance inside IPS band with valid cash balance and eligible domicile |
| **`AMBER`** | Soft warning or borderline exception | **Attestation / Override Required:** Order pauses until the Advisor or Client Service Associate (CSA) documents justification or supervisory acknowledgement | Minor concentration drift or approaching fund cut-off window requiring explicit confirmation |
| **`RED`** | Hard control breach | **Order Blocked Prior to OMS Routing:** Cannot execute without remediation or formal Compliance/Controls escalation | Client Investment Horizon (`3 years`) < Mutual Fund Recommended Holding Horizon (`5 years`), restricted issuer hit, or insufficient buying power |

---

## 3. The Problem: Silent False-Negatives ("False `GREEN`s")

Deterministic engines are highly accurate **given accurate structured inputs**. Their failure mode is not bad arithmetic—it is **silent data drift and unstructured contradiction**, producing orders marked **`GREEN`** that *should* have triggered **`AMBER`** or **`RED`**:

1. **Missing or Defaulted Product Metadata**
   * A mutual fund or structured note is booked before taxonomy enrichment completes.
   * Example: The Product Master horizon field is `NULL` or defaulted to `0` years, causing `client_horizon >= product_horizon` to evaluate to `True` (`GREEN`) even though the fund prospectus specifies a **5-to-7 year recommended holding period**. Similarly, `is_complex_product=False` may mask a worst-of barrier autocallable note.

2. **Stale CRM Client Attributes**
   * Rule engines read the last formally attested KYC/CRM snapshot—not yesterday's client email or call note.
   * Example: CRM still records a **7-year Aggressive horizon**, so the pre-trade check returns `GREEN`. Meanwhile, a recent advisor note documents that the client needs the cash in **12 months** for a home closing or tax payment and requested immediate capital preservation.

3. **Qualitative / Unstructured Mandate Conflicts**
   * Structured boolean flags cannot parse nuanced prose inside term sheets, fund fact sheets, or Investment Policy Statements (IPS).
   * Example: An issuer is not on the restricted ticker list (`is_restricted_issuer=False`), so the **Regulatory** or **Suitability** package returns `GREEN`—yet the client's IPS strictly prohibits fossil-fuel credit and the fund prospectus discloses a **32% energy-sector pipeline basket**.

4. **Threshold Avoidance / Split Structuring**
   * Individual orders pass numeric cutoffs (e.g., `$242,000` < `$250,000` manual supervisory review threshold) while unstructured advisor notes reveal the allocation was split across household tickets specifically to stay below the review gate.

---

## 4. How TypeSafe Jev (`Noul`, `Choice`, `Score`) Solves This

**Jev does not replace `RED` / `AMBER` / `GREEN` rule math.** All deterministic checks remain authoritative, transparent, and auditable in their respective packages.

Instead, Jev operates as a **sub-second System-One semantic reconciliation gate** positioned immediately after a `GREEN` outcome:

```mermaid
flowchart LR
    Order["Staged Order + Structured Tags"] --> Rules["Deterministic Rule Engine\n(Suitability | Regulatory | Operations)"]
    Rules -->|RED| Block["Order Blocked"]
    Rules -->|AMBER| Override["Advisor / CSA Attestation"]
    Rules -->|GREEN| STP["STP Routing\n(Shadow-Audit Copy)"]
    STP --> Jev["TypeSafe Jev Gate\n(Noul · Choice · Score)"]
    Context["Unstructured Context\n(Fact Sheet | Prospectus | IPS | Notes)"] --> Jev
    Jev -->|"Low Risk (Verified GREEN)"| Archive["ARCHIVE\n(Clean Audit Snapshot)"]
    Jev -->|"False GREEN Suspected"| Escalate["ESCALATE_TO_CONTROLS\n(Package + Root-Cause Brief)"]
```

### Typed System-One Primitives

| Jev Primitive | Output Field | Role in Shadow Audit |
| :--- | :--- | :--- |
| **`Noul`** *(boolean + probability)* | `silent_miss_suspected` (`bool`, `0.0–1.0`) | Estimates the calibrated probability that unstructured context contradicts the structured `GREEN` pass flags (a potential false `GREEN`). |
| **`Choice`** *(strict categorical enum)* | `missed_package` / `probable_miss_reason` + `confidence` | Attributes the silent miss to the affected control package—**`Suitability`**, **`Regulatory`**, **`Operations`**, or **`None`**—and selects a strict root-cause enum: `No_Anomaly`, `Stale_Client_Attribute`, `Missing_Product_Metadata`, `Semantic_Mandate_Drift`, or `Split_Order_Structuring`. |
| **`Score`** *(ordered rubric, normalized)* | `severity_rank` (`0.0–1.0`) | Ranks supervisory urgency so Wealth Management Division Controls and Risk teams can triage high-severity false `GREEN`s first without prompt changes or retraining. |

### Why This Architecture Fits Regulated Wealth Management Division Controls
* **Fail-Closed & Human-in-the-Loop:** Jev never approves or overrides a trade autonomously. Unchallenged `GREEN` orders are shadow-audited for false `GREEN`s, unchallenged `RED` orders short-circuit (`ALREADY_BLOCKED_RED`), and `RED`/`AMBER` orders with an **`investor_challenge_note`** are evaluated via `ChallengeOutcomeEnum`—routing substantiated challenges to **`ROUTE_CHALLENGE_TO_CONTROLS`** (human sign-off required) and upholding weak pushback as **`UPHOLD_BLOCK_RED`**.
* **Sub-Second & Strictly Typed:** Eliminates free-form LLM parsing fragility by emitting schema-enforced primitives (`Noul`, `Choice`, `Score`) with calibrated probabilities.
* **Configurable Risk Appetite:** Compliance adjusts escalation cutoffs (`miss_prob_cutoff`, `severity_cutoff`) directly in configuration, producing reproducible audit snapshots aligned with Model Risk Management (MRM) expectations.
