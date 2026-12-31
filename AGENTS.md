---
description: Project guardrails for WealthManagementDivision pre-trade Jev shadow-audit repository.
---

# Project Rules

## 1. Institution-Agnostic Public Anonymity
- Keep all code, docs, UI labels, comments, and mock data strictly **institution-agnostic**.
- Never include any real bank, financial institution, brokerage, proprietary platform, internal program, or employee identifiers.
- Use only the generic labels `WealthManagementDivision` / `Wealth Management Division`, account prefix `WMD-ACCT-*`, and repo slug `wealth-management-pretrade-jev-audit`.
- Keep any concrete term blocklist strictly **local and gitignored** (e.g., `.agents/anonymity_blocklist.txt`, never committed to git or written into tracked files).

## 2. Scope Honesty
- Only **Investment Time Horizon (`SUIT-01`)** under the **Suitability** package is currently implemented as a deterministic rule.
- Always mark other Suitability checks, **Regulatory**, and **Operations** as planned future extensions in docs and UI.

## 3. Analyst-Facing Streamlit UI
- Keep the Streamlit sidebar free of technical plumbing (`JEV_MODE` selectors, `OPENROUTER_API_KEY` inputs, model names, or "LLM connected" banners).
- Load `LLM_BASE_URL`, `LLM_MODEL_NAME`, and `OPENROUTER_API_KEY` silently from `.env` via `_load_dotenv()`; default `app.py` to OpenRouter when a key is present and fall back to `mock` when absent.
- Keep `.env.example` strictly to the 3-line template (`LLM_BASE_URL`, `LLM_MODEL_NAME`, blank `OPENROUTER_API_KEY=`).

## 4. Uniform Fail-Closed Pre-Trade Audit Rule
- Every order—**`GREEN`**, **`AMBER`**, or **`RED`**—follows one uniform 3-step audit rule (no special exceptions):
  1. Deterministic rules run first and record `GREEN`, `AMBER`, or `RED`.
  2. If **no** unstructured text exists (`ips_summary`, `product_memo`, `advisor_note`, `investor_challenge_note` all empty), the deterministic outcome stands and is logged as-is (e.g., `ARCHIVE` / `ALREADY_BLOCKED_RED`).
  3. If **any** unstructured text exists, **Jev always reviews it** against active working thresholds (`ESCALATE_TO_CONTROLS` / `ARCHIVE` for `GREEN`; `ROUTE_CHALLENGE_TO_CONTROLS` for human sign-off or `UPHOLD_BLOCK_RED` for `RED`/`AMBER`). Never auto-approve an override.

## 5. Git & Secret Safety
- Never commit `.env`, `.agents/`, or `.claude/`. Avoid `git add .`; stage project files explicitly.
- Never echo or log API key values.

## 6. Documentation & Wiki Alignment
- After behavioral code changes, remind the user (or run the `sync-docs-and-wiki` skill when requested) to update affected `.md` files (`README.md`, `PLAN.md`, `VISION.md`, `ILLUSTRATION.md`, `Analyst_steps.md`) and publish them to the GitHub Wiki.
