"""Shared DataService for caching and querying monday.com board analytics."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

try:
    from .analytics import build_analytics_bundle
    from .config import get_settings
    from .data_cleaner import CleanedData, clean_all
    from .monday_client import MondayClient
except ImportError:  # pragma: no cover
    from analytics import build_analytics_bundle
    from config import get_settings
    from data_cleaner import CleanedData, clean_all
    from monday_client import MondayClient


@dataclass
class CachedAnalytics:
    """In-memory cache entry for monday.com analytics."""

    loaded_at: float
    cleaned: CleanedData
    bundle: dict[str, Any]


class DataService:
    """Fetch, clean, and cache read-only monday.com board analytics."""

    def __init__(self) -> None:
        self._cache: CachedAnalytics | None = None

    def load(self, refresh: bool = False) -> CachedAnalytics:
        """Return cached or freshly-fetched analytics bundle."""
        settings = get_settings()
        if (
            self._cache
            and not refresh
            and time.time() - self._cache.loaded_at < settings.cache_ttl_seconds
        ):
            return self._cache

        client = MondayClient(settings)
        boards = client.fetch_business_boards()
        cleaned = clean_all(boards["deals"].dataframe, boards["work_orders"].dataframe)
        bundle = build_analytics_bundle(
            cleaned.deals,
            cleaned.work_orders,
            {
                **cleaned.quality_report,
                "source_boards": {
                    "deals": {
                        "id": boards["deals"].board_id,
                        "name": boards["deals"].board_name,
                    },
                    "work_orders": {
                        "id": boards["work_orders"].board_id,
                        "name": boards["work_orders"].board_name,
                    },
                },
            },
        )
        self._cache = CachedAnalytics(time.time(), cleaned, bundle)
        return self._cache

    def invalidate(self) -> None:
        """Public method to clear in-memory cache."""
        self._cache = None

    def discover_boards(self) -> list[dict[str, Any]]:
        """Call monday.com to list available boards (used on config page)."""
        settings = get_settings()
        client = MondayClient(settings)
        df = client.list_boards()
        if df.empty:
            return []
        return df.to_dict(orient="records")


# Shared singleton instance
data_service = DataService()
