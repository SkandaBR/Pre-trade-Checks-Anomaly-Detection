"""Lightweight OpenRouter / OpenAI-compatible chat helper for the Controls Audit Copilot."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from src.jev_auditor import _load_dotenv

_load_dotenv()


def resolve_llm_config(
    api_key_override: str | None = None,
    model_override: str | None = None,
) -> dict[str, str]:
    """Resolve OpenRouter / OpenAI-compatible endpoint settings from env/.env."""
    api_key = (
        api_key_override
        or os.getenv("OPENROUTER_API_KEY", "")
        or os.getenv("LLM_API_KEY", "")
    ).strip()
    base_url = os.getenv("LLM_BASE_URL", "https://openrouter.ai/api/v1").strip().rstrip("/")
    model = (
        model_override
        or os.getenv("LLM_MODEL_NAME", "")
        or os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini")
    ).strip()
    return {
        "api_key": api_key,
        "endpoint": f"{base_url}/chat/completions",
        "model": model,
    }


def build_audit_context_prompt(
    evaluations: list[tuple[Any, dict[str, Any], Any]],
    miss_prob_cutoff: float,
    severity_cutoff: float,
) -> str:
    """Summarize the live audit queue into a grounded system prompt for the chatbot."""
    lines = [
        "You are a Controls Audit Copilot embedded in the WealthManagementDivision "
        "Pre-Trade Jev Shadow Audit dashboard.",
        "Scope note: Only the Investment Time Horizon check (SUIT-01) inside the Suitability "
        "package is currently implemented in deterministic_rules.py. Additional Suitability "
        "checks, Regulatory, and Operations checks are planned future extensions. "
        "When an investor challenges a RED or AMBER block with unstructured details, Jev "
        "routes substantiated challenges to ROUTE_CHALLENGE_TO_CONTROLS (human review, never "
        "auto-approved) and upholds weak challenges as UPHOLD_BLOCK_RED.",
        f"Active escalation cutoffs: miss_prob_cutoff={miss_prob_cutoff:.2f}, "
        f"severity_cutoff={severity_cutoff:.2f}.",
        "Explain clearly using the exact audit snapshot below. Be concise and accurate.",
        "",
        "Current Audit Queue:",
    ]
    for item in evaluations:
        if len(item) == 4:
            case, baseline, ml_score, decision = item
            ml_tag = f", CatBoost={ml_score['anomaly_probability']:.2f}({ml_score['risk_band']})"
        else:
            case, baseline, decision = item
            ml_tag = ""
        jev = decision.jev_output
        lines.append(
            f"- {case.case_id} ({case.order.instrument_name}, "
            f"client_h={case.order.client_investment_horizon_years}, "
            f"prod_h={case.order.product_recommended_horizon_years}): "
            f"OMS={baseline['overall_status']}{ml_tag}, "
            f"Noul P(risk)={jev.unstructured_risk_signal.probability:.2f}, "
            f"missed_package={jev.missed_package.selected.value}, "
            f"reason={jev.probable_miss_reason.selected.value}, "
            f"score={jev.severity_rank:.2f}, "
            f"action={decision.action} | {decision.root_cause_summary}"
        )
    return "\n".join(lines)


def ask_audit_copilot(
    messages: list[dict[str, str]],
    system_prompt: str,
    api_key_override: str | None = None,
    model_override: str | None = None,
) -> str:
    """Send conversation history to the configured LLM endpoint and return assistant text."""
    cfg = resolve_llm_config(
        api_key_override=api_key_override,
        model_override=model_override,
    )
    if not cfg["api_key"]:
        raise RuntimeError(
            "No API key found. Set OPENROUTER_API_KEY (or LLM_API_KEY) in .env "
            "or paste it in the sidebar."
        )

    payload = {
        "model": cfg["model"],
        "temperature": 0.2,
        "messages": [{"role": "system", "content": system_prompt}, *messages],
    }
    request = urllib.request.Request(
        cfg["endpoint"],
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {cfg['api_key']}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://github.com/wealth-management-pretrade-jev-audit",
            "X-Title": "WealthManagementDivision Pre-Trade Jev Shadow Audit",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Audit copilot request failed: {exc}") from exc

    return str(data["choices"][0]["message"]["content"]).strip()
