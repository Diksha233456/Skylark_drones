from __future__ import annotations

from business_intelligence_agent.llm import _enrich_formatted_values, answer_question, route_question


def test_llm_question_routing_for_all_sections() -> None:
    assert route_question("What is our open pipeline value?") == "pipeline"
    assert route_question("How much revenue was billed this quarter?") == "revenue"
    assert route_question("Which projects or work orders are delayed?") == "projects"
    assert route_question("Which sector performs best?") == "sectors"
    assert route_question("Who are our top customers?") == "customers"
    assert route_question("Prepare a founder leadership summary") == "leadership_summary"


def test_enrich_formatted_values_does_not_format_total_counts() -> None:
    payload = {
        "open_pipeline_value": 5000000.0,
        "total_deals": 42,
        "total_work_orders": 100,
        "won_deals": 10,
        "contracted_value": 2500000.0,
    }
    enriched = _enrich_formatted_values(payload)

    # Monetary fields get formatted_ counterpart
    assert "formatted_open_pipeline_value" in enriched
    assert "formatted_contracted_value" in enriched

    # Count fields must NOT get formatted_ currency counterpart
    assert "formatted_total_deals" not in enriched
    assert "formatted_total_work_orders" not in enriched
    assert "formatted_won_deals" not in enriched


# ---------------------------------------------------------------------------
# Clarification-path tests
# ---------------------------------------------------------------------------

_BUNDLE_WITH_SECTORS = {
    "pipeline": {
        "open_deals": 10,
        "open_pipeline_value": 5000000.0,
        "weighted_pipeline_value": 2000000.0,
        "stale_open_deals": 2,
        "win_rate_on_closed_deals": 0.6,
        "average_open_deal_size": 500000.0,
        "sector_pipeline": [{"sector": "Mining"}, {"sector": "Renewables"}],
    },
    "sectors": {
        "top_revenue_sectors": [{"sector": "Mining"}, {"sector": "Renewables"}],
        "top_pipeline_sectors": [{"sector": "Mining"}, {"sector": "Renewables"}],
    },
    "revenue": {
        "contracted_value": 5000000.0,
        "billed_value": 3000000.0,
        "collected_value": 2000000.0,
        "collection_rate": 0.67,
        "receivable_value": 1000000.0,
        "sector_revenue": [],
    },
    "projects": {"total_work_orders": 50, "completion_rate": 0.70},
    "customers": {"top_work_order_customers": [], "top_deal_clients": []},
    "leadership_summary": {
        "headline": "Healthy", "snapshot": {}, "watchouts": [], "opportunities": {}, "recommended_actions": []
    },
    "quality_report": {},
}


def test_clarification_returned_for_nonexistent_sector() -> None:
    """Asking about a sector that doesn't exist should return needs_clarification."""
    result = answer_question(
        "How is the Aerospace sector performing?",
        _BUNDLE_WITH_SECTORS,
        settings=None,
    )
    assert result["route"] == "needs_clarification", (
        f"Expected 'needs_clarification', got '{result['route']}'"
    )
    assert result["used_llm"] is False
    # The answer should name the missing sector and list real ones
    assert "Aerospace" in result["answer"] or "aerospace" in result["answer"].lower()
    assert "Mining" in result["answer"] or "Renewables" in result["answer"]


def test_open_ended_sector_question_routes_normally() -> None:
    """A non-specific sector question ('which sector performs best?') must NOT trigger clarification."""
    result = answer_question(
        "Which sector performs best overall?",
        _BUNDLE_WITH_SECTORS,
        settings=None,
    )
    assert result["route"] != "needs_clarification", (
        f"Open-ended question triggered clarification unexpectedly: route='{result['route']}'"
    )
    assert result["route"] in ("sectors", "pipeline", "revenue", "general")



def test_llm_question_routing_for_all_sections() -> None:
    assert route_question("What is our open pipeline value?") == "pipeline"
    assert route_question("How much revenue was billed this quarter?") == "revenue"
    assert route_question("Which projects or work orders are delayed?") == "projects"
    assert route_question("Which sector performs best?") == "sectors"
    assert route_question("Who are our top customers?") == "customers"
    assert route_question("Prepare a founder leadership summary") == "leadership_summary"


def test_enrich_formatted_values_does_not_format_total_counts() -> None:
    payload = {
        "open_pipeline_value": 5000000.0,
        "total_deals": 42,
        "total_work_orders": 100,
        "won_deals": 10,
        "contracted_value": 2500000.0,
    }
    enriched = _enrich_formatted_values(payload)

    # Monetary fields get formatted_ counterpart
    assert "formatted_open_pipeline_value" in enriched
    assert "formatted_contracted_value" in enriched

    # Count fields must NOT get formatted_ currency counterpart
    assert "formatted_total_deals" not in enriched
    assert "formatted_total_work_orders" not in enriched
    assert "formatted_won_deals" not in enriched
