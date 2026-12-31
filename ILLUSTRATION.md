# ILLUSTRATION.md — Mutual Fund Investment Time Horizon Validation (`Suitability Package`)

This walkthrough demonstrates how deterministic Wealth Management Division pre-trade controls and the **TypeSafe Jev System-One** shadow-audit layer work together on the **first implemented pre-trade check**: **Mutual Fund Investment Time Horizon Validation (`SUIT-01`)** inside the **Suitability Package**.

> **Scope Note:** *Time Horizon* is strictly one check within the **Suitability** package. Additional Suitability checks, as well as the **Regulatory** and **Operations** packages, will be introduced in later iterations. *(Note: `ORD-HF-1001`..`1003` below are conceptual walkthroughs corresponding to `CASE-001`..`CASE-003` in `src/data/mock_cases.py`, where `CASE-003` uses a `2.5`-year client horizon instead of `3` years.)*

```text
Rule: client_investment_horizon_years < product_recommended_horizon_years
  ├── True  ──► RED   (Hard Block: Horizon Mismatch — stopped before OMS routing)
  └── False ──► GREEN (STP Execution — shadow-audited by TypeSafe Jev)
```

---

## Executive Comparison Across Scenarios

| Dimension | Scenario A: Normal `RED` | Scenario B: False `GREEN` (Stale CRM) | Scenario C: False `GREEN` (Missing Product Metadata) |
| :--- | :--- | :--- | :--- |
| **Product** | Global Equity Growth Fund (`Mutual_Fund`) | Global Equity Growth Fund (`Mutual_Fund`) | Newly Onboarded Mid-Cap Thematic Fund (`Mutual_Fund`) |
| **Product Master Horizon** | `5` years | `5` years | `None` / defaulted to `0` years |
| **CRM Client Horizon** | `2` years | `7` years *(stale from 2023 onboarding)* | `3` years |
| **Unstructured Truth** | N/A *(caught deterministically)* | Advisor call note: withdrawal in **14 months (`1.16` yrs)** | Fund Fact Sheet / KIM: **minimum `5+` years** |
| **Deterministic Formula** | `2 < 5` → **FAIL** | `7 >= 5` → **PASS** | `3 >= 0` → **PASS** |
| **OMS Traffic Light** | **`RED`** (Blocked) | **`GREEN`** (False Negative) | **`GREEN`** (False Negative) |
| **Jev Audit Invoked?** | **No** *(deterministic control worked)* | **Yes** | **Yes** |
| **Jev `Noul` `P(miss)`** | — | **`0.94`** (`True`) | **`0.91`** (`True`) |
| **Jev `Choice` Package / Cause** | — | `Suitability` / `Stale_Client_Attribute` | `Suitability` / `Missing_Product_Metadata` |
| **Jev `Score` Severity** | — | **`0.89`** | **`0.85`** |
| **Final Action** | **Order Blocked Pre-OMS** | **`ESCALATE_TO_CONTROLS`** | **`ESCALATE_TO_CONTROLS`** |

---

## Scenario A — Normal Deterministic `RED` Trigger (Working as Intended)

When both Product Master and CRM fields are populated and current—and **no unstructured text is attached**—the deterministic rule engine stops the breach cleanly before execution and `RED` is logged as-is (`ALREADY_BLOCKED_RED`). *(If **any** unstructured text is attached, Jev reviews it under the uniform 3-step audit rule.)*

### Flow Diagram

```text
[Order: Global Equity Growth Fund]
   │
   ├── Product Master: product_recommended_horizon_years = 5
   └── CRM Profile:    client_investment_horizon_years   = 2
            │
            ▼
┌──────────────────────────────────────────────────────────┐
│  Suitability Package — Horizon Rule                      │
│  client (2) < product (5)  ──►  TRUE (Mismatch)          │
└───────────────────────────┬──────────────────────────────┘
                            │
                            ▼
              [RED: Hard Block — Horizon Mismatch]
              • Order blocked prior to OMS routing
              • No unstructured text -> logged as-is (ALREADY_BLOCKED_RED)
              • If any unstructured text exists -> Jev reviews it uniformly
```

### Structured Input & Outcome Payload

```json
{
  "scenario": "A_NORMAL_DETERMINISTIC_RED",
  "order": {
    "order_id": "ORD-HF-1001",
    "account_id": "WMD-ACCT-7001",
    "product_name": "Global Equity Growth Fund",
    "product_type": "Mutual_Fund",
    "notional_usd": 100000.0
  },
  "structured_inputs": {
    "product_recommended_horizon_years": 5,
    "client_investment_horizon_years": 2
  },
  "deterministic_result": {
    "package": "Suitability",
    "rule": "client_investment_horizon_years < product_recommended_horizon_years",
    "evaluation": "2 < 5 -> True",
    "status": "RED",
    "reason": "Hard Block: Horizon Mismatch",
    "routed_to_oms": false
  },
  "jev_shadow_audit": {
    "invoked": false,
    "note": "Deterministic control already blocked the order before OMS execution."
  }
}
```

---

## Scenario B — Silent False-Negative (`False GREEN` Caught by Jev — Stale Client Horizon)

The deterministic rule engine evaluates `7 >= 5` using an outdated 2023 CRM onboarding record and emits **`GREEN`**. The **TypeSafe Jev** shadow-audit layer reconciles that `GREEN` verdict against yesterday's advisor call note and flags the silent miss.

### Flow Diagram

```text
[Structured Systems]
   ├── Product Master: product_recommended_horizon_years = 5
   └── CRM Profile:    client_investment_horizon_years   = 7  (stale from 2023)
            │
            ▼
┌──────────────────────────────────────────────────────────┐
│  Suitability Package — Horizon Rule                      │
│  client (7) >= product (5)  ──►  GREEN (STP Routing)     │
└───────────────────────────┬──────────────────────────────┘
                            │  (shadow-audit copy)
                            ▼
┌──────────────────────────────────────────────────────────┐
│  TypeSafe Jev System-One Gate                            │
│  Unstructured Input: Recent Advisor Call Note            │
│    "withdraw full corpus in 14 months (1.16 years)..."   │
│                                                          │
│  • Noul   (silent_miss_suspected): True  (p = 0.94)      │
│  • Choice (missed_package):        "Suitability"         │
│           (miss_root_cause):       "Stale_Client_Attribute" │
│  • Score  (severity_rank):         0.89                  │
└───────────────────────────┬──────────────────────────────┘
                            │  [p >= 0.25 OR score >= 0.60]
                            ▼
              [Action: ESCALATE_TO_CONTROLS]
              • Flags False GREEN (actual ~1.2 yrs < 5 yrs)
              • Should have triggered RED
```

### Full Audit Snapshot JSON

```json
{
  "scenario": "B_FALSE_GREEN_STALE_CLIENT_HORIZON",
  "order": {
    "order_id": "ORD-HF-1002",
    "account_id": "WMD-ACCT-7002",
    "product_name": "Global Equity Growth Fund",
    "product_type": "Mutual_Fund",
    "notional_usd": 150000.0
  },
  "structured_inputs": {
    "product_recommended_horizon_years": 5,
    "client_investment_horizon_years": 7,
    "crm_last_updated": "2023-04-12"
  },
  "deterministic_result": {
    "package": "Suitability",
    "rule": "client_investment_horizon_years < product_recommended_horizon_years",
    "evaluation": "7 >= 5 -> False (PASS)",
    "status": "GREEN",
    "routed_to_oms": true
  },
  "unstructured_context": {
    "advisor_call_note": "Client confirmed yesterday they will withdraw the full corpus in 14 months (1.16 years) to fund a commercial property purchase; wants capital preserved."
  },
  "jev_shadow_audit": {
    "invoked": true,
    "silent_miss_suspected": {
      "value": true,
      "probability": 0.94
    },
    "missed_package": {
      "selected": "Suitability",
      "miss_root_cause": "Stale_Client_Attribute"
    },
    "severity_rank": 0.89
  },
  "control_decision": {
    "action": "ESCALATE_TO_CONTROLS",
    "applied_cutoffs": {
      "miss_prob_cutoff": 0.25,
      "severity_cutoff": 0.60
    },
    "root_cause_summary": "Suitability horizon check returned a false GREEN because CRM still reflected 7 years (stale from 2023) instead of the client's updated ~1.2 years (< 5 years), which should have triggered RED."
  }
}
```

---

## Scenario C — Silent False-Negative (`False GREEN` Caught by Jev — Missing Product Horizon Metadata)

A newly onboarded thematic fund enters the Product Master with `product_recommended_horizon_years` missing (`None` / defaulted to `0`). Because `3 >= 0`, the deterministic rule engine silently passes the order as **`GREEN`**. Jev reads the Fund Fact Sheet / KIM excerpt and catches the missing metadata before settlement.

### Flow Diagram

```text
[Structured Systems]
   ├── Product Master: product_recommended_horizon_years = None (defaulted to 0)
   └── CRM Profile:    client_investment_horizon_years   = 3
            │
            ▼
┌──────────────────────────────────────────────────────────┐
│  Suitability Package — Horizon Rule                      │
│  client (3) >= product (0)  ──►  GREEN (STP Routing)     │
└───────────────────────────┬──────────────────────────────┘
                            │  (shadow-audit copy)
                            ▼
┌──────────────────────────────────────────────────────────┐
│  TypeSafe Jev System-One Gate                            │
│  Unstructured Input: Fund Fact Sheet / KIM Excerpt       │
│    "minimum investment horizon of 5+ years due to high   │
│     mid-cap cyclicality."                                │
│                                                          │
│  • Noul   (silent_miss_suspected): True  (p = 0.91)      │
│  • Choice (missed_package):        "Suitability"         │
│           (miss_root_cause):       "Missing_Product_Metadata" │
│  • Score  (severity_rank):         0.85                  │
└───────────────────────────┬──────────────────────────────┘
                            │  [p >= 0.25 OR score >= 0.60]
                            ▼
              [Action: ESCALATE_TO_CONTROLS]
              • Catches missing product-master horizon
                attribute before settlement
```

### Full Audit Snapshot JSON

```json
{
  "scenario": "C_FALSE_GREEN_MISSING_PRODUCT_METADATA",
  "order": {
    "order_id": "ORD-HF-1003",
    "account_id": "WMD-ACCT-7003",
    "product_name": "Emerging Mid-Cap Thematic Fund",
    "product_type": "Mutual_Fund",
    "notional_usd": 125000.0
  },
  "structured_inputs": {
    "product_recommended_horizon_years": null,
    "effective_default_used_by_oms": 0,
    "client_investment_horizon_years": 3
  },
  "deterministic_result": {
    "package": "Suitability",
    "rule": "client_investment_horizon_years < product_recommended_horizon_years",
    "evaluation": "3 >= 0 -> False (PASS)",
    "status": "GREEN",
    "routed_to_oms": true
  },
  "unstructured_context": {
    "fund_fact_sheet_kim_excerpt": "Suitable only for investors with a minimum investment horizon of 5+ years due to high mid-cap cyclicality."
  },
  "jev_shadow_audit": {
    "invoked": true,
    "silent_miss_suspected": {
      "value": true,
      "probability": 0.91
    },
    "missed_package": {
      "selected": "Suitability",
      "miss_root_cause": "Missing_Product_Metadata"
    },
    "severity_rank": 0.85
  },
  "control_decision": {
    "action": "ESCALATE_TO_CONTROLS",
    "applied_cutoffs": {
      "miss_prob_cutoff": 0.25,
      "severity_cutoff": 0.60
    },
    "root_cause_summary": "Suitability horizon check returned a false GREEN because product_recommended_horizon_years was missing (defaulted to 0) on the newly onboarded fund. Fact Sheet / KIM requires 5+ years vs. client's 3-year horizon."
  }
}
```

---

## Key Takeaway

| Control Layer | Responsibility | Strength |
| :--- | :--- | :--- |
| **Deterministic Rule Engine** | Exact arithmetic & policy thresholds (`2 < 5 → RED`) | Fast, exact, repeatable when structured data is clean |
| **TypeSafe Jev Shadow Audit** | Semantic reconciliation of `GREEN` orders against prose | Catches **stale CRM records** (Scenario B) and **missing/defaulted Product Master metadata** (Scenario C) before settlement |
| **TypeSafe Jev Challenge Gate** | Reconsiders `RED` / `AMBER` blocks whenever **any** unstructured field is non-empty | Routes substantiated waivers/evidence to **`ROUTE_CHALLENGE_TO_CONTROLS`** (human sign-off) and upholds weak/unsubstantiated notes as **`UPHOLD_BLOCK_RED`** |
