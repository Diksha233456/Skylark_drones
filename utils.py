"""Shared helpers for normalization, formatting, and JSON safety."""

from __future__ import annotations

import math
import re
from datetime import date, datetime
from typing import Any

import pandas as pd


def normalize_key(value: Any) -> str:
    """Convert a human column name or status to a stable snake-like key."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    text = str(value).strip().lower()
    text = re.sub(r"[^a-z0-9]+", "_", text)
    return text.strip("_")


def clean_text(value: Any) -> str | pd.NA:
    """Normalize blank-like strings to NA and collapse internal whitespace."""
    if value is None or pd.isna(value):
        return pd.NA
    text = " ".join(str(value).strip().split())
    if not text or text.lower() in {"nan", "none", "null", "na", "n/a", "-"}:
        return pd.NA
    return text


def to_number(value: Any) -> float | pd.NA:
    """Parse currency, comma-separated, and parenthesized numeric values."""
    if value is None or pd.isna(value):
        return pd.NA
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)

    text = str(value).strip()
    if not text:
        return pd.NA

    negative = text.startswith("(") and text.endswith(")")
    cleaned = re.sub(r"(rs\.?|inr|usd|eur|gbp)", "", text, flags=re.IGNORECASE)
    cleaned = cleaned.replace(",", "").replace("$", "")
    cleaned = re.sub(r"[^0-9.\-]", "", cleaned)
    if cleaned in {"", "-", ".", "-."}:
        return pd.NA
    try:
        parsed = float(cleaned)
    except ValueError:
        return pd.NA
    return -parsed if negative else parsed


def parse_date_series(series: pd.Series) -> pd.Series:
    """Parse mixed date strings, datetimes, and Excel serial values."""
    parsed = pd.to_datetime(series, errors="coerce", format="mixed")
    numeric = pd.to_numeric(series, errors="coerce")
    serial_mask = parsed.isna() & numeric.between(20000, 60000)
    if serial_mask.any():
        parsed.loc[serial_mask] = pd.to_datetime(
            numeric.loc[serial_mask], unit="D", origin="1899-12-30", errors="coerce"
        )
    return parsed


def safe_divide(numerator: float, denominator: float) -> float:
    """Return numerator / denominator with zero protection."""
    if denominator in (0, 0.0) or pd.isna(denominator):
        return 0.0
    return float(numerator or 0.0) / float(denominator)


def format_money(value: float | int | None) -> str:
    """Format masked rupee values for leadership-readable output."""
    if value is None or pd.isna(value):
        return "INR 0"
    value = float(value)
    abs_value = abs(value)
    sign = "-" if value < 0 else ""
    if abs_value >= 10_000_000:
        return f"{sign}INR {abs_value / 10_000_000:.2f} Cr"
    if abs_value >= 100_000:
        return f"{sign}INR {abs_value / 100_000:.2f} L"
    return f"{sign}INR {abs_value:,.0f}"


def format_percent(value: float | int | None) -> str:
    """Format a ratio as a one-decimal percentage."""
    if value is None or pd.isna(value):
        return "0.0%"
    return f"{float(value) * 100:.1f}%"


def json_safe(value: Any) -> Any:
    """Recursively convert pandas/numpy values into JSON-safe Python values."""
    if isinstance(value, dict):
        return {str(key): json_safe(inner) for key, inner in value.items()}
    if isinstance(value, list):
        return [json_safe(item) for item in value]
    if isinstance(value, tuple):
        return [json_safe(item) for item in value]
    if isinstance(value, (pd.Timestamp, datetime)):
        if pd.isna(value):
            return None
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if pd.isna(value):
        return None
    if hasattr(value, "item"):
        return json_safe(value.item())
    return value


def records(df: pd.DataFrame, limit: int | None = None) -> list[dict[str, Any]]:
    """Return JSON-safe records from a DataFrame."""
    subset = df if limit is None else df.head(limit)
    return json_safe(subset.to_dict(orient="records"))

