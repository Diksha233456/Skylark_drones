from __future__ import annotations

import pandas as pd

from business_intelligence_agent.analytics import build_analytics_bundle
from business_intelligence_agent.data_cleaner import clean_all
from business_intelligence_agent.llm import answer_question


def test_cleaning_drops_duplicate_header_rows_and_normalizes_statuses() -> None:
    raw_deals = pd.DataFrame(
        [
            {
                "Deal Name": "Deal Name",
                "Deal Status": "Deal Status",
                "Closure Probability": "Closure Probability",
                "Masked Deal value": "Masked Deal value",
                "Tentative Close Date": "Tentative Close Date",
                "Deal Stage": "Deal Stage",
                "Sector/service": "Sector/service",
            },
            {
                "Deal Name": "Alpha",
                "Deal Status": "Open",
                "Closure Probability": "High",
                "Masked Deal value": "1,000",
                "Tentative Close Date": "2026-09-01",
                "Deal Stage": "E. Proposal/Commercials Sent",
                "Sector/service": "Mining",
            },
        ]
    )
    raw_work_orders = pd.DataFrame(
        [
            {
                "Deal name masked": "Alpha",
                "Customer Name Code": "WOCOMPANY_001",
                "Execution Status": "Completed",
                "Sector": "Mining",
                "Amount in Rupees (Incl of GST) (Masked)": "1180",
                "Billed Value in Rupees (Incl of GST.) (Masked)": "1180",
                "Collected Amount in Rupees (Incl of GST.) (Masked)": "590",
                "Amount to be billed in Rs. (Incl. of GST) (Masked)": "0",
                "Amount Receivable (Masked)": "590",
                "Billing Status": "BIlled",
                "Invoice Status": "Partially Billed",
                "Probable End Date": "2026-08-01",
            }
        ]
    )

    cleaned = clean_all(raw_deals, raw_work_orders)

    assert len(cleaned.deals) == 1
    assert cleaned.deals.loc[0, "deal_status"] == "Open"
    assert float(cleaned.deals.loc[0, "probability_weight"]) == 0.75
    assert cleaned.work_orders.loc[0, "billing_status"] == "Billed"


def test_analytics_and_question_routing_are_aggregate_only() -> None:
    raw_deals = pd.DataFrame(
        [
            {
                "Deal Name": "Alpha",
                "Deal Status": "Open",
                "Closure Probability": "High",
                "Masked Deal value": 1000,
                "Tentative Close Date": "2026-09-01",
                "Deal Stage": "E. Proposal/Commercials Sent",
                "Sector/service": "Mining",
            }
        ]
    )
    raw_work_orders = pd.DataFrame(
        [
            {
                "Deal name masked": "Alpha",
                "Customer Name Code": "WOCOMPANY_001",
                "Execution Status": "Completed",
                "Sector": "Mining",
                "Amount in Rupees (Incl of GST) (Masked)": 1180,
                "Billed Value in Rupees (Incl of GST.) (Masked)": 1180,
                "Collected Amount in Rupees (Incl of GST.) (Masked)": 590,
                "Amount to be billed in Rs. (Incl. of GST) (Masked)": 0,
                "Amount Receivable (Masked)": 590,
            }
        ]
    )
    cleaned = clean_all(raw_deals, raw_work_orders)
    bundle = build_analytics_bundle(cleaned.deals, cleaned.work_orders, cleaned.quality_report)
    answer = answer_question("How healthy is our pipeline?", bundle)

    assert bundle["pipeline"]["open_deals"] == 1
    assert bundle["revenue"]["collection_rate"] == 0.5
    assert answer["route"] == "pipeline"
    # With Groq configured, used_llm is True; without, fallback is False
    assert isinstance(answer["used_llm"], bool)
    assert "Alpha" not in answer["answer"]

