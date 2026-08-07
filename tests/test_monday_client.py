from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from business_intelligence_agent.config import Settings
from business_intelligence_agent.monday_client import (
    MissingBoardConfiguration,
    MondayAuthError,
    MondayClient,
    MondayRateLimitError,
)


def test_missing_board_configuration_when_boards_unset() -> None:
    settings = Settings(
        monday_api_token="valid_token",
        monday_api_url="https://api.monday.com/v2",
        deals_board_id=None,
        workorder_board_id=None,
        monday_item_page_limit=250,
        cache_ttl_seconds=300,
        openai_api_key=None,
        openai_model="gpt-4o-mini",
        anthropic_api_key=None,
        anthropic_model="claude-3-5-sonnet-latest",
        groq_api_key=None,
        groq_model="llama-3.3-70b-versatile",
        llm_provider="auto",
        secret_key="test-secret",
        flask_debug=False,
        allowed_origins=["http://localhost:5000"],
    )
    client = MondayClient(settings)
    with pytest.raises(MissingBoardConfiguration) as exc_info:
        client.fetch_business_boards()
    assert "DEALS_BOARD_ID" in exc_info.value.missing_keys
    assert "WORKORDER_BOARD_ID" in exc_info.value.missing_keys


def test_monday_auth_error_on_401_403() -> None:
    settings = Settings(
        monday_api_token="bad_token",
        monday_api_url="https://api.monday.com/v2",
        deals_board_id="123",
        workorder_board_id="456",
        monday_item_page_limit=250,
        cache_ttl_seconds=300,
        openai_api_key=None,
        openai_model="gpt-4o-mini",
        anthropic_api_key=None,
        anthropic_model="claude-3-5-sonnet-latest",
        groq_api_key=None,
        groq_model="llama-3.3-70b-versatile",
        llm_provider="auto",
        secret_key="test-secret",
        flask_debug=False,
        allowed_origins=["http://localhost:5000"],
    )
    client = MondayClient(settings)
    mock_resp = MagicMock()
    mock_resp.status_code = 401
    client.session.post = MagicMock(return_value=mock_resp)

    with pytest.raises(MondayAuthError):
        client.execute("query { me { id } }")


def test_monday_rate_limit_error_on_429() -> None:
    settings = Settings(
        monday_api_token="valid_token",
        monday_api_url="https://api.monday.com/v2",
        deals_board_id="123",
        workorder_board_id="456",
        monday_item_page_limit=250,
        cache_ttl_seconds=300,
        openai_api_key=None,
        openai_model="gpt-4o-mini",
        anthropic_api_key=None,
        anthropic_model="claude-3-5-sonnet-latest",
        groq_api_key=None,
        groq_model="llama-3.3-70b-versatile",
        llm_provider="auto",
        secret_key="test-secret",
        flask_debug=False,
        allowed_origins=["http://localhost:5000"],
    )
    client = MondayClient(settings)
    mock_resp = MagicMock()
    mock_resp.status_code = 429
    client.session.post = MagicMock(return_value=mock_resp)

    with pytest.raises(MondayRateLimitError):
        client.execute("query { me { id } }")


def test_pagination_across_multiple_cursor_pages() -> None:
    settings = Settings(
        monday_api_token="valid_token",
        monday_api_url="https://api.monday.com/v2",
        deals_board_id="123",
        workorder_board_id="456",
        monday_item_page_limit=2,
        cache_ttl_seconds=300,
        openai_api_key=None,
        openai_model="gpt-4o-mini",
        anthropic_api_key=None,
        anthropic_model="claude-3-5-sonnet-latest",
        groq_api_key=None,
        groq_model="llama-3.3-70b-versatile",
        llm_provider="auto",
        secret_key="test-secret",
        flask_debug=False,
        allowed_origins=["http://localhost:5000"],
    )
    client = MondayClient(settings)

    page1_resp = MagicMock()
    page1_resp.status_code = 200
    page1_resp.json.return_value = {
        "data": {
            "boards": [
                {
                    "id": "123",
                    "name": "Deals Board",
                    "columns": [{"id": "name", "title": "Deal Name"}],
                    "items_page": {
                        "cursor": "cursor_page_2",
                        "items": [
                            {"id": "1", "name": "Deal 1", "created_at": "2026-01-01", "updated_at": "2026-01-01", "group": {"id": "g1", "title": "G1"}, "column_values": []}
                        ],
                    },
                }
            ]
        }
    }

    page2_resp = MagicMock()
    page2_resp.status_code = 200
    page2_resp.json.return_value = {
        "data": {
            "next_items_page": {
                "cursor": None,
                "items": [
                    {"id": "2", "name": "Deal 2", "created_at": "2026-01-02", "updated_at": "2026-01-02", "group": {"id": "g1", "title": "G1"}, "column_values": []}
                ],
            }
        }
    }

    client.session.post = MagicMock(side_effect=[page1_resp, page2_resp])
    board = client.fetch_board("123", "Deals")

    assert board.board_id == "123"
    assert len(board.dataframe) == 2
    assert list(board.dataframe["item_name"]) == ["Deal 1", "Deal 2"]
