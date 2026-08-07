from __future__ import annotations

from unittest.mock import MagicMock, patch

import pandas as pd
from fastapi.testclient import TestClient

from business_intelligence_agent.api import app as fastapi_app
from business_intelligence_agent.app import create_app
from business_intelligence_agent.data_cleaner import clean_all
from business_intelligence_agent.data_service import CachedAnalytics, data_service
from business_intelligence_agent.monday_client import MissingBoardConfiguration


def test_flask_and_fastapi_happy_path() -> None:
    raw_deals = pd.DataFrame(
        [
            {
                "Deal Name": "Deal 1",
                "Deal Status": "Open",
                "Closure Probability": "High",
                "Masked Deal value": 5000,
                "Tentative Close Date": "2026-10-01",
                "Deal Stage": "Proposal",
                "Sector/service": "Mining",
            }
        ]
    )
    raw_wo = pd.DataFrame(
        [
            {
                "Deal name masked": "Deal 1",
                "Customer Name Code": "CUST001",
                "Execution Status": "Completed",
                "Sector": "Mining",
                "Amount in Rupees (Incl of GST) (Masked)": 5000,
                "Billed Value in Rupees (Incl of GST.) (Masked)": 5000,
                "Collected Amount in Rupees (Incl of GST.) (Masked)": 2500,
                "Amount to be billed in Rs. (Incl. of GST) (Masked)": 0,
                "Amount Receivable (Masked)": 2500,
            }
        ]
    )
    cleaned = clean_all(raw_deals, raw_wo)
    bundle = {
        "leadership_summary": {"headline": "Healthy Pipeline"},
        "pipeline": {"open_deals": 1, "open_pipeline_value": 5000},
        "revenue": {"billed_value": 5000, "collected_value": 2500},
        "projects": {"total_work_orders": 1},
        "sectors": {},
        "customers": {},
        "quality_report": {},
    }
    mock_cache = CachedAnalytics(loaded_at=9999999999.0, cleaned=cleaned, bundle=bundle)

    with patch.object(data_service, "load", return_value=mock_cache):
        # 1. Flask happy path
        flask_app = create_app()
        flask_app.config["TESTING"] = True
        flask_client = flask_app.test_client()

        res_dashboard = flask_client.get("/")
        assert res_dashboard.status_code == 200
        assert b"Business Intelligence Dashboard" in res_dashboard.data

        res_summary = flask_client.get("/api/summary")
        assert res_summary.status_code == 200
        assert res_summary.json["headline"] == "Healthy Pipeline"

        # 2. FastAPI happy path
        api_client = TestClient(fastapi_app)
        res_fastapi_summary = api_client.get("/summary")
        assert res_fastapi_summary.status_code == 200
        assert res_fastapi_summary.json()["headline"] == "Healthy Pipeline"


def test_flask_and_fastapi_missing_board_configuration() -> None:
    with patch.object(data_service, "load", side_effect=MissingBoardConfiguration(["DEALS_BOARD_ID"])):
        # 1. Flask redirects to /config
        flask_app = create_app()
        flask_app.config["TESTING"] = True
        flask_client = flask_app.test_client()

        res = flask_client.get("/")
        assert res.status_code == 302
        assert "/config" in res.headers["Location"]

        # 2. FastAPI returns HTTP 400 with board_discovery_query
        api_client = TestClient(fastapi_app)
        res_api = api_client.get("/summary")
        assert res_api.status_code == 400
        assert "board_discovery_query" in res_api.json()["detail"]
