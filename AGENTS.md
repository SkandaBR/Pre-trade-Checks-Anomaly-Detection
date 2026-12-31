---
description: Project guardrails for WealthManagementDivision pre-trade Jev shadow-audit repository.
---

# Project Rules

## 1. Public GitHub Anonymity
- Never introduce `AWM`, `Asset & Wealth Management`, `JPMC`, `JPMorgan`, `Chase`, `LUMA`, `LLM Suite`, `Connect Coach`, or `AI For Tech` in code, docs, UI labels, comments, or mock data.
- Use `WealthManagementDivision` / `Wealth Management Division`, account prefix `WMD-ACCT-*`, and repo slug `wealth-management-pretrade-jev-audit`.

## 2. Scope Honesty
- Only **Investment Time Horizon (`SUIT-01`)** under the **Suitability** package is currently implemented as a deterministic rule.
- Always mark other Suitability checks, **Regulatory**, and **Operations** as planned future extensions in docs and UI.

## 3. Analyst-Facing Streamlit UI
- Keep the Streamlit sidebar free of technical plumbing (`JEV_MODE` selectors, `OPENROUTER_API_KEY` inputs, model names, or "LLM connected" banners).
- Load `LLM_BASE_URL`, `LLM_MODEL_NAME`, and `OPENROUTER_API_KEY` silently from `.env` via `_load_dotenv()`; default `app.py` to OpenRouter when a key is present and fall back to `mock` when absent.
- Keep `.env.example` strictly to the 3-line template (`LLM_BASE_URL`, `LLM_MODEL_NAME`, blank `OPENROUTER_API_KEY=`).

## 4. Fail-Closed Pre-Trade Control Flow
- `GREEN` (no challenge) -> retain silent-miss shadow audit (`ESCALATE_TO_CONTROLS` or `ARCHIVE`).
- `RED` (no challenge) -> short-circuit as `ALREADY_BLOCKED_RED`.
- `RED` / `AMBER` (with `investor_challenge_note`) -> evaluate challenge via Jev: route substantiated challenges to `ROUTE_CHALLENGE_TO_CONTROLS` (human sign-off required; **never** auto-approve), uphold weak pushback as `UPHOLD_BLOCK_RED`.

## 5. Git & Secret Safety
- Never commit `.env`, `.agents/`, or `.claude/`. Avoid `git add .`; stage project files explicitly.
- Never echo or log API key values.

## 6. Documentation & Wiki Alignment
- After behavioral code changes, remind the user (or run the `sync-docs-and-wiki` skill when requested) to update affected `.md` files (`README.md`, `PLAN.md`, `VISION.md`, `ILLUSTRATION.md`, `Analyst_steps.md`) and publish them to the GitHub Wiki.
