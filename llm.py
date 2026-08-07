"""Question routing and optional LLM summarization over aggregated analytics."""

from __future__ import annotations

import json
from typing import Any

try:
    from .config import Settings, get_settings
    from .utils import format_money, format_percent, json_safe
except ImportError:  # pragma: no cover
    from config import Settings, get_settings
    from utils import format_money, format_percent, json_safe


ROUTE_KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("pipeline", ("pipeline", "funnel", "deal", "stage", "close", "probability")),
    ("revenue", ("revenue", "collection", "collected", "receivable", "billing", "billed", "invoice")),
    ("projects", ("project", "work order", "execution", "completion", "delayed", "delay", "attention")),
    ("sectors", ("sector", "service", "industry", "vertical")),
    ("customers", ("customer", "client", "top account", "account")),
    ("leadership_summary", ("leadership", "founder", "summary", "update", "health")),
]


def answer_question(
    question: str,
    analytics_bundle: dict[str, Any],
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Answer a founder-style question using Groq LLM over live monday.com analytics."""
    active_settings = settings or get_settings()

    # --- Clarification gate: detect named entities not in the data ---
    clarification = _check_entity_clarification(question, analytics_bundle)
    if clarification:
        return clarification

    route = route_question(question)

    if route:
        section_data = analytics_bundle.get(route, {})
        payload = _enrich_formatted_values(json_safe(section_data))
    else:
        route = "general"
        payload = _enrich_formatted_values(_safe_analytics_payload(analytics_bundle))

    llm_answer = _call_llm(question, payload, active_settings)

    if llm_answer and not llm_answer.startswith("LLM summarization was unavailable"):
        return {
            "question": question,
            "route": route,
            "used_llm": True,
            "answer": llm_answer,
            "data": payload,
        }

    # Deterministic fallback if LLM call fails
    fallback_text = (
        _format_rule_based_answer(route, section_data)
        if route != "general"
        else _format_rule_based_answer("leadership_summary", analytics_bundle.get("leadership_summary", {}))
    )
    return {
        "question": question,
        "route": route,
        "used_llm": False,
        "answer": fallback_text,
        "data": payload,
    }


def route_question(question: str) -> str | None:
    """Map question text to an analytics section."""
    text = question.lower()
    for route, keywords in ROUTE_KEYWORDS:
        if any(keyword in text for keyword in keywords):
            return route
    return None


def _check_entity_clarification(
    question: str, bundle: dict[str, Any]
) -> dict[str, Any] | None:
    """Return a clarification response if the question names a specific sector that does not
    exist in the current analytics bundle. Only fires when a capitalized entity name directly
    adjacent to a sector-trigger word is not found in the data. Returns None otherwise."""
    import re

    # Collect all known sector names (case-preserved)
    known_sectors: list[str] = []
    for entry in bundle.get("sectors", {}).get("top_revenue_sectors", []):
        s = entry.get("sector") or entry.get("sector_service")
        if s:
            known_sectors.append(str(s))
    for entry in bundle.get("sectors", {}).get("top_pipeline_sectors", []):
        s = entry.get("sector")
        if s and s not in known_sectors:
            known_sectors.append(str(s))
    for entry in bundle.get("pipeline", {}).get("sector_pipeline", []):
        s = entry.get("sector")
        if s and s not in known_sectors:
            known_sectors.append(str(s))

    if not known_sectors:
        return None

    known_lower = {s.lower() for s in known_sectors}

    # Only look for named entities when 'sector' is explicitly in the question
    if "sector" not in question.lower():
        return None

    # Generic words that look like entity names but are not
    _generic = {
        "this", "our", "the", "a", "an", "that", "which", "what", "how",
        "best", "top", "worst", "overall", "specific", "each", "any", "some",
        "all", "performing", "perform", "performs", "sector", "sectors",
    }

    # Pattern: a capitalized word (or Title Case multi-word) adjacent to "sector"
    # Matches: "Aerospace sector", "sector Aerospace", "Aerospace Drones sector"
    pattern = re.compile(
        r"\b([A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+)*)\s+sector\b"
        r"|\bsector\s+([A-Z][A-Za-z]+(?:\s+[A-Z][A-Za-z]+)*)\b",
        re.IGNORECASE,
    )
    for match in pattern.finditer(question):
        candidate = (match.group(1) or match.group(2) or "").strip()
        if not candidate:
            continue
        if candidate.lower() in _generic:
            continue
        # Only fire if the candidate starts with an uppercase letter (proper noun)
        if not candidate[0].isupper():
            continue
        if candidate.lower() not in known_lower:
            sectors_display = ", ".join(sorted(known_sectors))
            return {
                "question": question,
                "route": "needs_clarification",
                "used_llm": False,
                "answer": (
                    f"I don't see a **'{candidate}'** sector in the current data.\n\n"
                    f"Available sectors are: **{sectors_display}**.\n\n"
                    f"Did you mean one of these?"
                ),
                "data": {},
            }

    return None


def _format_rule_based_answer(route: str, section: dict[str, Any]) -> str:
    if route == "pipeline":
        return (
            f"Pipeline has {section.get('open_deals', 0)} open deals worth "
            f"{format_money(section.get('open_pipeline_value', 0))}. Weighted expected pipeline is "
            f"{format_money(section.get('weighted_pipeline_value', 0))}, with "
            f"{section.get('stale_open_deals', 0)} stale open deals and a closed-deal win rate of "
            f"{format_percent(section.get('win_rate_on_closed_deals', 0))}."
        )
    if route == "revenue":
        return (
            f"Work orders total {format_money(section.get('contracted_value', 0))}. "
            f"Billed value is {format_money(section.get('billed_value', 0))}, collections are "
            f"{format_money(section.get('collected_value', 0))}, and the collection rate is "
            f"{format_percent(section.get('collection_rate', 0))}. Receivables are "
            f"{format_money(section.get('receivable_value', 0))}."
        )
    if route == "projects":
        return (
            f"There are {section.get('total_work_orders', 0)} work orders, "
            f"{section.get('completed_work_orders', 0)} completed, "
            f"{section.get('active_work_orders', 0)} active, and "
            f"{section.get('blocked_work_orders', 0)} blocked or paused. Completion rate is "
            f"{format_percent(section.get('completion_rate', 0))}."
        )
    if route == "sectors":
        top_pipeline = section.get("top_pipeline_sectors", [])
        top_revenue = section.get("top_revenue_sectors", [])
        pipeline_text = (
            f"{top_pipeline[0].get('sector')} leads pipeline at {format_money(top_pipeline[0].get('open_pipeline', 0))}"
            if top_pipeline
            else "No sector pipeline ranking is available"
        )
        revenue_text = (
            f"{top_revenue[0].get('sector')} leads executed value at {format_money(top_revenue[0].get('contracted_value', 0))}"
            if top_revenue
            else "no sector revenue ranking is available"
        )
        return f"{pipeline_text}; {revenue_text}."
    if route == "customers":
        customers = section.get("top_work_order_customers", [])
        clients = section.get("top_deal_clients", [])
        customer_text = (
            f"{customers[0].get('customer_code')} leads work-order value at "
            f"{format_money(customers[0].get('contracted_value', 0))}"
            if customers
            else "No work-order customer ranking is available"
        )
        client_text = (
            f"{clients[0].get('client_code')} leads weighted deal pipeline at "
            f"{format_money(clients[0].get('weighted_pipeline', 0))}"
            if clients
            else "no deal-client ranking is available"
        )
        return f"{customer_text}; {client_text}."

    snapshot = section.get("snapshot", {})
    watchouts = section.get("watchouts", [])
    watchout_text = " ".join(watchouts[:3]) if watchouts else "No major watchouts were detected."
    return (
        f"{section.get('headline', 'Leadership summary is available.')} "
        f"Collection rate is {format_percent(snapshot.get('collection_rate', 0))}. {watchout_text}"
    )


def _enrich_formatted_values(data: Any) -> Any:
    """Recursively enrich numeric values with formatted_ human-readable strings for currency & percentage fields."""
    currency_suffixes = ("_value", "_receivable", "_billed", "_collected", "_pipeline", "_amount", "_rupees")
    rate_suffixes = ("_rate", "_ratio", "weight")
    if isinstance(data, dict):
        enriched = {}
        for key, val in data.items():
            enriched[key] = _enrich_formatted_values(val)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                is_currency = (
                    any(key.endswith(sfx) for sfx in currency_suffixes)
                    or key in {"open_pipeline", "weighted_pipeline", "amount_receivable", "to_be_billed_in_gst"}
                )
                is_rate = any(key.endswith(sfx) or key == sfx for sfx in rate_suffixes)
                if is_currency:
                    enriched[f"formatted_{key}"] = format_money(val)
                elif is_rate and 0 <= val <= 1:
                    enriched[f"formatted_{key}"] = format_percent(val)
        return enriched
    if isinstance(data, list):
        return [_enrich_formatted_values(item) for item in data]
    return data


def _safe_analytics_payload(bundle: dict[str, Any]) -> dict[str, Any]:
    """Return aggregate-only analytics suitable for LLM context."""
    return json_safe(
        {
            "leadership_summary": bundle.get("leadership_summary", {}),
            "pipeline": {
                key: bundle.get("pipeline", {}).get(key)
                for key in [
                    "open_deals",
                    "open_pipeline_value",
                    "weighted_pipeline_value",
                    "stale_open_deals",
                    "sector_pipeline",
                ]
            },
            "revenue": {
                key: bundle.get("revenue", {}).get(key)
                for key in [
                    "contracted_value",
                    "billed_value",
                    "collected_value",
                    "collection_rate",
                    "receivable_value",
                    "sector_revenue",
                ]
            },
            "projects": bundle.get("projects", {}),
            "delayed_projects": {
                key: bundle.get("delayed_projects", {}).get(key)
                for key in [
                    "projects_requiring_attention",
                    "schedule_delayed_projects",
                    "billing_attention_projects",
                    "priority_ar_projects",
                    "paused_or_blocked_projects",
                ]
            },
            "sectors": {
                "top_revenue_sectors": bundle.get("sectors", {}).get("top_revenue_sectors", []),
                "top_pipeline_sectors": bundle.get("sectors", {}).get("top_pipeline_sectors", []),
            },
        }
    )


def _call_llm(question: str, payload: dict[str, Any], settings: Settings) -> str | None:
    provider = settings.llm_provider
    if provider == "openai" or (provider == "auto" and settings.openai_api_key):
        return _call_openai(question, payload, settings)
    if provider == "groq" or (provider == "auto" and settings.groq_api_key):
        return _call_groq(question, payload, settings)
    if provider == "anthropic" or (provider == "auto" and settings.anthropic_api_key):
        return _call_anthropic(question, payload, settings)
    return None


def _call_openai(question: str, payload: dict[str, Any], settings: Settings) -> str | None:
    if not settings.openai_api_key:
        return None
    try:
        from openai import OpenAI

        client = OpenAI(api_key=settings.openai_api_key)
        response = client.chat.completions.create(
            model=settings.openai_model,
            temperature=0.2,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a concise business intelligence analyst for Skylark Drones. "
                        "Use only the aggregate JSON provided. Never claim to have seen raw rows."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Question: {question}\n\n"
                        f"Aggregate analytics JSON:\n{json.dumps(payload, ensure_ascii=True)}"
                    ),
                },
            ],
        )
        return response.choices[0].message.content
    except Exception as exc:
        return f"LLM summarization was unavailable, so here is the deterministic summary. Error: {exc}"


def _call_groq(question: str, payload: dict[str, Any], settings: Settings) -> str | None:
    """Call Groq's fast inference API using the openai-compatible endpoint."""
    if not settings.groq_api_key:
        return None
    try:
        from openai import OpenAI

        client = OpenAI(
            api_key=settings.groq_api_key,
            base_url="https://api.groq.com/openai/v1",
        )
        response = client.chat.completions.create(
            model=settings.groq_model,
            temperature=0.2,
            max_tokens=700,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are the Lead Business Intelligence Architect & Founder Advisor for Skylark Drones. "
                        "Provide a comprehensive, detailed, and highly insightful executive analysis grounded strictly in the provided analytics data. "
                        "CRITICAL FORMATTING & CONTENT RULES:\n"
                        "1. NO META-FLUFF: Never use robotic phrases like 'Based on the JSON data' or 'The data shows'. Start directly with headline metrics.\n"
                        "2. PERCENTAGE FORMATTING: Always convert decimal rates to clean percentage strings (e.g. convert 0.7136 to 71.4%, 0.5074 to 50.7%, 0.2864 to 28.6%). Never display raw decimals like 0.7136.\n"
                        "3. CURRENCY FORMATTING: Use clean Crore/Lakh notation (e.g. INR 12.67 Cr, INR 82.33 L).\n"
                        "4. DETAILED STRUCTURE: Always include multiple structured sections using Markdown headings (###):\n"
                        "   - ### Executive Summary & Key Financial Metrics\n"
                        "   - ### Breakdown & Sector Insights\n"
                        "   - ### Risks, Bottlenecks & Operational Watchouts\n"
                        "   - ### Strategic Recommendations for Leadership\n"
                        "5. Provide rich, actionable commentary explaining *why* the numbers matter to founders—do not just list numbers."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"Question: {question}\n\n"
                        f"Aggregate analytics JSON:\n{json.dumps(payload, ensure_ascii=True)}"
                    ),
                },
            ],
        )
        return response.choices[0].message.content
    except Exception as exc:
        return f"LLM summarization was unavailable. Error: {exc}"


def _call_anthropic(question: str, payload: dict[str, Any], settings: Settings) -> str | None:
    if not settings.anthropic_api_key:
        return None
    try:
        import anthropic

        client = anthropic.Anthropic(api_key=settings.anthropic_api_key)
        response = client.messages.create(
            model=settings.anthropic_model,
            max_tokens=700,
            temperature=0.2,
            system=(
                "You are a concise business intelligence analyst for Skylark Drones. "
                "Use only aggregate JSON and never ask for raw monday.com data."
            ),
            messages=[
                {
                    "role": "user",
                    "content": (
                        f"Question: {question}\n\n"
                        f"Aggregate analytics JSON:\n{json.dumps(payload, ensure_ascii=True)}"
                    ),
                }
            ],
        )
        return "".join(block.text for block in response.content if getattr(block, "text", None))
    except Exception as exc:
        return f"LLM summarization was unavailable, so here is the deterministic summary. Error: {exc}"

