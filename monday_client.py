"""Read-only monday.com GraphQL client."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any

import pandas as pd
import requests

try:
    from .config import Settings, get_settings
except ImportError:  # pragma: no cover - allows running modules directly
    from config import Settings, get_settings


BOARD_DISCOVERY_QUERY = """
query ListBoards {
  boards(limit: 100) {
    id
    name
    description
    state
    board_kind
    columns {
      id
      title
      type
    }
  }
}
""".strip()


ITEM_FIELDS = """
id
name
created_at
updated_at
group {
  id
  title
}
column_values {
  id
  text
  value
  type
  column {
    id
    title
    type
  }
}
""".strip()


FETCH_BOARD_QUERY = f"""
query FetchBoard($boardIds: [ID!], $limit: Int!) {{
  boards(ids: $boardIds) {{
    id
    name
    columns {{
      id
      title
      type
    }}
    items_page(limit: $limit) {{
      cursor
      items {{
        {ITEM_FIELDS}
      }}
    }}
  }}
}}
""".strip()


NEXT_ITEMS_QUERY = f"""
query NextItemsPage($cursor: String!, $limit: Int!) {{
  next_items_page(cursor: $cursor, limit: $limit) {{
    cursor
    items {{
      {ITEM_FIELDS}
    }}
  }}
}}
""".strip()


class MondayAPIError(RuntimeError):
    """Base exception for monday.com API failures."""


class MondayAuthError(MondayAPIError):
    """Raised when monday.com authentication fails."""


class MondayRateLimitError(MondayAPIError):
    """Raised when monday.com asks the client to slow down."""


class MissingBoardConfiguration(MondayAPIError):
    """Raised when board IDs are not configured."""

    def __init__(self, missing_keys: list[str]) -> None:
        self.missing_keys = missing_keys
        super().__init__(
            "Missing monday.com board IDs: "
            + ", ".join(missing_keys)
            + ". Run the board discovery query and place the IDs in .env."
        )

    @property
    def discovery_query(self) -> str:
        return BOARD_DISCOVERY_QUERY


@dataclass(frozen=True)
class MondayBoard:
    """Flattened monday.com board payload."""

    board_id: str
    board_name: str
    dataframe: pd.DataFrame


class MondayClient:
    """Small read-only wrapper around the monday.com GraphQL API."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.page_limit = min(max(self.settings.monday_item_page_limit, 1), 500)
        self.session = requests.Session()

    def execute(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        """Execute a GraphQL query with retries and return the data object."""
        if not self.settings.monday_api_token:
            raise MondayAuthError("MONDAY_API_TOKEN is not configured.")

        max_attempts = 3
        backoff = 0.5
        for attempt in range(1, max_attempts + 1):
            response = self.session.post(
                self.settings.monday_api_url,
                json={"query": query, "variables": variables or {}},
                headers={
                    "Authorization": self.settings.monday_api_token,
                    "Content-Type": "application/json",
                },
                timeout=30,
            )

            if response.status_code in {401, 403}:
                raise MondayAuthError("monday.com rejected the API token.")
            if response.status_code in {429, 500, 502, 503, 504}:
                if attempt < max_attempts:
                    time.sleep(backoff)
                    backoff *= 2.0
                    continue
                if response.status_code == 429:
                    raise MondayRateLimitError("monday.com rate limit reached. Retry after a short pause.")
                raise MondayAPIError(f"monday.com API server error: HTTP {response.status_code}.")
            break

        if response.status_code != 200:
            raise MondayAPIError(
                f"monday.com API request failed with HTTP status {response.status_code}: {response.text[:200]}"
            )

        payload = response.json()
        if payload.get("errors"):
            messages = "; ".join(error.get("message", str(error)) for error in payload["errors"])
            lowered = messages.lower()
            if "auth" in lowered or "token" in lowered or "permission" in lowered:
                raise MondayAuthError(messages)
            if "complexity" in lowered or "rate" in lowered:
                raise MondayRateLimitError(messages)
            raise MondayAPIError(messages)

        data = payload.get("data")
        if data is None:
            raise MondayAPIError("monday.com returned no data payload.")
        return data

    def list_boards(self) -> pd.DataFrame:
        """Return available boards and their columns as a DataFrame."""
        data = self.execute(BOARD_DISCOVERY_QUERY)
        rows: list[dict[str, Any]] = []
        for board in data.get("boards", []) or []:
            columns = board.get("columns", []) or []
            rows.append(
                {
                    "board_id": board.get("id"),
                    "board_name": board.get("name"),
                    "state": board.get("state"),
                    "board_kind": board.get("board_kind"),
                    "column_titles": ", ".join(column.get("title", "") for column in columns),
                }
            )
        return pd.DataFrame(rows)

    def fetch_board(self, board_id: str | None, board_label: str) -> MondayBoard:
        """Fetch all items for one board and flatten them into rows."""
        if not board_id:
            raise MissingBoardConfiguration([f"{board_label.upper()}_BOARD_ID"])

        data = self.execute(
            FETCH_BOARD_QUERY,
            {"boardIds": [str(board_id)], "limit": self.page_limit},
        )
        boards = data.get("boards", []) or []
        if not boards:
            raise MondayAPIError(f"No monday.com board found for ID {board_id}.")

        board = boards[0]
        page = board.get("items_page") or {}
        items = list(page.get("items") or [])
        cursor = page.get("cursor")

        while cursor:
            time.sleep(0.1)
            next_data = self.execute(NEXT_ITEMS_QUERY, {"cursor": cursor, "limit": self.page_limit})
            next_page = next_data.get("next_items_page") or {}
            items.extend(next_page.get("items") or [])
            cursor = next_page.get("cursor")

        dataframe = self._items_to_dataframe(items)
        if dataframe.empty:
            columns = [column.get("title") or column.get("id") for column in board.get("columns", [])]
            dataframe = pd.DataFrame(columns=[column for column in columns if column])

        return MondayBoard(
            board_id=str(board.get("id") or board_id),
            board_name=str(board.get("name") or board_label),
            dataframe=dataframe,
        )

    def fetch_business_boards(self) -> dict[str, MondayBoard]:
        """Fetch the Deals and Work Orders boards configured in environment variables."""
        missing = []
        if not self.settings.deals_board_id:
            missing.append("DEALS_BOARD_ID")
        if not self.settings.workorder_board_id:
            missing.append("WORKORDER_BOARD_ID")
        if missing:
            raise MissingBoardConfiguration(missing)

        return {
            "deals": self.fetch_board(self.settings.deals_board_id, "deals"),
            "work_orders": self.fetch_board(self.settings.workorder_board_id, "workorder"),
        }

    def _items_to_dataframe(self, items: list[dict[str, Any]]) -> pd.DataFrame:
        rows = [self._flatten_item(item) for item in items]
        return pd.DataFrame(rows)

    def _flatten_item(self, item: dict[str, Any]) -> dict[str, Any]:
        row: dict[str, Any] = {
            "item_id": item.get("id"),
            "item_name": item.get("name"),
            "created_at": item.get("created_at"),
            "updated_at": item.get("updated_at"),
            "group_id": (item.get("group") or {}).get("id"),
            "group_title": (item.get("group") or {}).get("title"),
        }

        for column_value in item.get("column_values", []) or []:
            column = column_value.get("column") or {}
            title = column.get("title") or column_value.get("id") or "unknown_column"
            key = str(title).strip() or str(column_value.get("id") or "unknown_column")
            value = self._column_value(column_value.get("text"), column_value.get("value"))
            if key in row:
                key = f"{key} ({column_value.get('id')})"
            row[key] = value

        return row

    @staticmethod
    def _column_value(text: Any, raw_value: Any) -> Any:
        if text is not None and str(text).strip():
            return text
        if raw_value is None or raw_value == "":
            return None
        try:
            parsed = json.loads(raw_value) if isinstance(raw_value, str) else raw_value
        except json.JSONDecodeError:
            return raw_value

        if isinstance(parsed, dict):
            for key in ("text", "name", "label", "date", "amount", "number", "value"):
                value = parsed.get(key)
                if value not in (None, ""):
                    return value
            return json.dumps(parsed, sort_keys=True)
        if isinstance(parsed, list):
            return ", ".join(str(item) for item in parsed)
        return parsed

