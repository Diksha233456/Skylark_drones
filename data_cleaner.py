"""Data normalization for monday.com board exports."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pandas as pd

try:
    from .utils import clean_text, normalize_key, parse_date_series, to_number
except ImportError:  # pragma: no cover
    from utils import clean_text, normalize_key, parse_date_series, to_number


DEAL_ALIASES: dict[str, list[str]] = {
    "deal_name": ["Deal Name", "Deal name", "Name", "Item Name", "item_name"],
    "owner_code": ["Owner code", "Owner", "BD/KAM Personnel code", "KAM", "Sales Owner"],
    "client_code": ["Client Code", "Customer Code", "Company Code", "Client"],
    "deal_status": ["Deal Status", "Status"],
    "close_date": ["Close Date (A)", "Close Date", "Actual Close Date"],
    "closure_probability": ["Closure Probability", "Probability", "Close Probability"],
    "deal_value": ["Masked Deal value", "Deal Value", "Deal value", "Value", "Amount"],
    "tentative_close_date": ["Tentative Close Date", "Expected Close Date"],
    "deal_stage": ["Deal Stage", "Stage"],
    "product_deal": ["Product deal", "Product Deal", "Product"],
    "sector": ["Sector/service", "Sector", "Sector service", "Service Sector"],
    "created_date": ["Created Date", "Created", "created_at"],
}


WORK_ORDER_ALIASES: dict[str, list[str]] = {
    "deal_name": ["Deal name masked", "Deal Name", "Name", "Item Name", "item_name"],
    "customer_code": ["Customer Name Code", "Customer Code", "Client Code", "Customer"],
    "serial_number": ["Serial #", "Serial", "Work Order ID", "WO ID"],
    "nature_of_work": ["Nature of Work"],
    "last_executed_month": ["Last executed month of recurring project"],
    "execution_status": ["Execution Status", "Project Status"],
    "data_delivery_date": ["Data Delivery Date", "Delivery Date"],
    "po_date": ["Date of PO/LOI", "PO Date", "LOI Date"],
    "document_type": ["Document Type"],
    "probable_start_date": ["Probable Start Date", "Start Date"],
    "probable_end_date": ["Probable End Date", "End Date"],
    "owner_code": ["BD/KAM Personnel code", "Owner code", "KAM", "Owner"],
    "sector": ["Sector", "Sector/service"],
    "type_of_work": ["Type of Work", "Service Type"],
    "skylark_platform_included": [
        "Is any Skylark software platform part of the client deliverables in this deal?"
    ],
    "last_invoice_date": ["Last invoice date", "Invoice Date"],
    "latest_invoice_no": ["latest invoice no.", "Latest Invoice No", "Invoice No"],
    "amount_ex_gst": ["Amount in Rupees (Excl of GST) (Masked)"],
    "amount_in_gst": ["Amount in Rupees (Incl of GST) (Masked)"],
    "billed_ex_gst": ["Billed Value in Rupees (Excl of GST.) (Masked)"],
    "billed_in_gst": ["Billed Value in Rupees (Incl of GST.) (Masked)"],
    "collected_in_gst": ["Collected Amount in Rupees (Incl of GST.) (Masked)"],
    "to_be_billed_ex_gst": ["Amount to be billed in Rs. (Exl. of GST) (Masked)"],
    "to_be_billed_in_gst": ["Amount to be billed in Rs. (Incl. of GST) (Masked)"],
    "amount_receivable": ["Amount Receivable (Masked)", "Receivable"],
    "ar_priority": ["AR Priority account", "AR Priority"],
    "quantity_by_ops": ["Quantity by Ops"],
    "quantity_po": ["Quantities as per PO", "Quantity as per PO"],
    "quantity_billed": ["Quantity billed (till date)", "Quantity Billed"],
    "balance_quantity": ["Balance in quantity", "Balance Quantity"],
    "invoice_status": ["Invoice Status"],
    "expected_billing_month": ["Expected Billing Month"],
    "actual_billing_month": ["Actual Billing Month"],
    "actual_collection_month": ["Actual Collection Month"],
    "wo_status_billed": ["WO Status (billed)", "WO Status"],
    "collection_status": ["Collection status"],
    "collection_date": ["Collection Date"],
    "billing_status": ["Billing Status"],
}


DEAL_DATE_COLUMNS = ["close_date", "tentative_close_date", "created_date"]
WORK_ORDER_DATE_COLUMNS = [
    "data_delivery_date",
    "po_date",
    "probable_start_date",
    "probable_end_date",
    "last_invoice_date",
    "collection_date",
]
DEAL_NUMBER_COLUMNS = ["deal_value", "probability_weight"]
WORK_ORDER_NUMBER_COLUMNS = [
    "amount_ex_gst",
    "amount_in_gst",
    "billed_ex_gst",
    "billed_in_gst",
    "collected_in_gst",
    "to_be_billed_ex_gst",
    "to_be_billed_in_gst",
    "amount_receivable",
    "quantity_by_ops",
    "quantity_billed",
    "balance_quantity",
]


@dataclass
class CleanedData:
    """Cleaned boards and a compact data quality report."""

    deals: pd.DataFrame
    work_orders: pd.DataFrame
    quality_report: dict[str, Any]


def clean_all(raw_deals: pd.DataFrame, raw_work_orders: pd.DataFrame) -> CleanedData:
    """Clean both source boards and return a shared quality report."""
    deals, deal_quality = clean_deals(raw_deals)
    work_orders, work_order_quality = clean_work_orders(raw_work_orders)
    return CleanedData(
        deals=deals,
        work_orders=work_orders,
        quality_report={"deals": deal_quality, "work_orders": work_order_quality},
    )


def clean_deals(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Normalize deal funnel data from monday.com into canonical columns."""
    return _clean_frame(
        raw=raw,
        aliases=DEAL_ALIASES,
        date_columns=DEAL_DATE_COLUMNS,
        number_columns=DEAL_NUMBER_COLUMNS,
        required_columns=["deal_name", "deal_status", "deal_value", "sector", "deal_stage"],
        kind="deals",
        status_cleaner=_normalize_deal_statuses,
    )


def clean_work_orders(raw: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Normalize work order data from monday.com into canonical columns."""
    return _clean_frame(
        raw=raw,
        aliases=WORK_ORDER_ALIASES,
        date_columns=WORK_ORDER_DATE_COLUMNS,
        number_columns=WORK_ORDER_NUMBER_COLUMNS,
        required_columns=[
            "deal_name",
            "customer_code",
            "execution_status",
            "amount_in_gst",
            "billed_in_gst",
            "collected_in_gst",
            "sector",
        ],
        kind="work_orders",
        status_cleaner=_normalize_work_order_statuses,
    )


def _clean_frame(
    raw: pd.DataFrame,
    aliases: dict[str, list[str]],
    date_columns: list[str],
    number_columns: list[str],
    required_columns: list[str],
    kind: str,
    status_cleaner: Any,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    input_rows = int(len(raw))
    df = raw.copy()
    df = df.dropna(how="all")
    df = _canonicalize_columns(df, aliases)
    df = _drop_header_rows(df)
    df = _clean_strings(df)
    ignore_dedupe = {"item_id", "created_at", "updated_at", "group_id", "group_title"}
    business_cols = [c for c in df.columns if c not in ignore_dedupe]
    before_dedupe = len(df)
    if business_cols:
        df = df.drop_duplicates(subset=business_cols).reset_index(drop=True)
    else:
        df = df.drop_duplicates().reset_index(drop=True)

    for column in date_columns:
        if column in df.columns:
            df[column] = parse_date_series(df[column])

    anomalies: list[str] = []
    for column in number_columns:
        if column in df.columns:
            df[column] = df[column].map(to_number).astype("Float64")
            neg_mask = df[column] < 0
            if neg_mask.any():
                neg_count = int(neg_mask.sum())
                anomalies.append(f"{neg_count} negative value(s) in '{column}' were zeroed")
                df.loc[neg_mask, column] = 0.0

    df = status_cleaner(df)
    df = _add_missing_expected_columns(df, required_columns)

    quality = _quality_report(
        kind=kind,
        input_rows=input_rows,
        output_rows=int(len(df)),
        duplicate_rows_removed=int(before_dedupe - len(df)),
        df=df,
        required_columns=required_columns,
        anomalies=anomalies,
    )
    return df, quality


def _canonicalize_columns(df: pd.DataFrame, aliases: dict[str, list[str]]) -> pd.DataFrame:
    alias_lookup: dict[str, str] = {}
    for canonical, values in aliases.items():
        alias_lookup[normalize_key(canonical)] = canonical
        for value in values:
            alias_lookup[normalize_key(value)] = canonical

    used: dict[str, int] = {}
    renamed: dict[Any, str] = {}
    for column in df.columns:
        normalized = normalize_key(column)
        target = alias_lookup.get(normalized, normalized or "unnamed")
        if target in used:
            used[target] += 1
            target = f"{target}_{used[target]}"
        else:
            used[target] = 0
        renamed[column] = target
    return df.rename(columns=renamed)


def _drop_header_rows(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df

    ignore_cols = {"item_id", "created_at", "updated_at", "group_id", "group_title"}
    business_cols = [c for c in df.columns if c not in ignore_cols]
    if not business_cols:
        return df

    header_matches = pd.Series(0, index=df.index)
    header_tokens = {
        "deal_name",
        "deal_name_masked",
        "customer_name_code",
        "deal_status",
        "amount_in_rupees_incl_of_gst_masked",
        "masked_deal_value",
        "execution_status",
    }

    for column in business_cols:
        column_key = normalize_key(column)
        if not column_key:
            continue
        vals = df[column].map(normalize_key)
        header_matches += (vals.eq(column_key) | vals.isin(header_tokens)).astype(int)

    # A row is only a duplicate Excel header row if at least 2 business columns match their header names
    row_is_header = header_matches >= 2
    return df.loc[~row_is_header].copy()


def _clean_strings(df: pd.DataFrame) -> pd.DataFrame:
    for column in df.columns:
        if pd.api.types.is_object_dtype(df[column]) or pd.api.types.is_string_dtype(df[column]):
            df[column] = df[column].map(clean_text)
    return df


def _add_missing_expected_columns(df: pd.DataFrame, columns: list[str]) -> pd.DataFrame:
    for column in columns:
        if column not in df.columns:
            df[column] = pd.NA
    return df


def _normalize_deal_statuses(df: pd.DataFrame) -> pd.DataFrame:
    if "deal_status" in df.columns:
        df["deal_status"] = df["deal_status"].map(_deal_status)
    if "closure_probability" in df.columns:
        df["closure_probability"] = df["closure_probability"].map(_probability_label)
    if "deal_stage" in df.columns:
        df["deal_stage"] = df["deal_stage"].map(lambda value: clean_text(value))
    df["probability_weight"] = _probability_weight(df)
    return df


def _normalize_work_order_statuses(df: pd.DataFrame) -> pd.DataFrame:
    for column in ("execution_status", "invoice_status", "billing_status", "wo_status_billed"):
        if column in df.columns:
            df[column] = df[column].map(_work_status)
    if "ar_priority" in df.columns:
        df["ar_priority"] = df["ar_priority"].map(lambda value: clean_text(value))
    return df


def _deal_status(value: Any) -> str:
    text = "" if pd.isna(value) else str(value).strip().lower()
    if not text:
        return "Unknown"
    if "won" in text or "work order received" in text or "project completed" in text:
        return "Won"
    if "dead" in text or "lost" in text or "not relevant" in text:
        return "Dead"
    if "hold" in text:
        return "On Hold"
    if "open" in text:
        return "Open"
    return str(value).strip().title()


def _probability_label(value: Any) -> str:
    text = "" if pd.isna(value) else str(value).strip().lower()
    if not text:
        return "Unknown"
    if "high" in text:
        return "High"
    if "medium" in text:
        return "Medium"
    if "low" in text:
        return "Low"
    return str(value).strip().title()


def _work_status(value: Any) -> str:
    text = "" if pd.isna(value) else str(value).strip().lower()
    if not text:
        return "Unknown"
    if "fully billed" in text:
        return "Fully Billed"
    if "partial" in text:
        return "Partially Billed" if "bill" in text else "Partially Completed"
    if text in {"billed", "billed."} or text == "billed":
        return "Billed"
    if "not billed" in text:
        return "Not Billed"
    if "update required" in text:
        return "Update Required"
    if "not billable" in text:
        return "Not Billable"
    if "stuck" in text or "struck" in text or "pause" in text:
        return "Paused"
    if "detail" in text and "client" in text:
        return "Waiting on Client"
    if "executed until current" in text or "ongoing" in text:
        return "Ongoing"
    if "not started" in text:
        return "Not Started"
    if "completed" in text or "complete" in text or "closed" in text:
        return "Completed" if "closed" not in text else "Closed"
    if "open" in text:
        return "Open"
    return str(value).strip().title()


def _probability_weight(df: pd.DataFrame) -> pd.Series:
    weights = pd.Series(0.0, index=df.index, dtype="Float64")

    if "closure_probability" in df.columns:
        probability_map = {"High": 0.75, "Medium": 0.5, "Low": 0.25}
        weights = df["closure_probability"].map(probability_map).astype("Float64").fillna(0.0)

    if "deal_stage" in df.columns:
        stage_weights = df["deal_stage"].map(_stage_probability).astype("Float64")
        weights = weights.mask(weights.eq(0.0), stage_weights.fillna(0.0))

    if "deal_status" in df.columns:
        statuses = df["deal_status"].fillna("Unknown")
        weights = weights.mask(statuses.eq("Won"), 1.0)
        weights = weights.mask(statuses.eq("Dead"), 0.0)
        weights = weights.mask(statuses.eq("On Hold"), weights.clip(upper=0.2))
    return weights.astype("Float64")


def _stage_probability(value: Any) -> float:
    text = "" if pd.isna(value) else str(value).strip().lower()
    if not text:
        return 0.0
    if text.startswith("a."):
        return 0.10
    if text.startswith("b."):
        return 0.20
    if text.startswith("c."):
        return 0.30
    if text.startswith("d."):
        return 0.35
    if text.startswith("e."):
        return 0.50
    if text.startswith("f."):
        return 0.65
    if text.startswith("g.") or text.startswith("h."):
        return 0.90
    if text.startswith("i."):
        return 0.40
    if text.startswith("j.") or text.startswith("k.") or "completed" in text:
        return 1.0
    if text.startswith("l.") or text.startswith("n.") or text.startswith("o."):
        return 0.0
    if text.startswith("m.") or "hold" in text:
        return 0.10
    return 0.0


def _quality_report(
    kind: str,
    input_rows: int,
    output_rows: int,
    duplicate_rows_removed: int,
    df: pd.DataFrame,
    required_columns: list[str],
    anomalies: list[str] | None = None,
) -> dict[str, Any]:
    missing_columns = [column for column in required_columns if column not in df.columns]
    missing_rates = {}
    for column in required_columns:
        if column in df.columns and output_rows:
            missing_rates[column] = round(float(df[column].isna().mean()), 4)

    return {
        "board": kind,
        "input_rows": input_rows,
        "output_rows": output_rows,
        "duplicate_rows_removed": duplicate_rows_removed,
        "missing_columns": missing_columns,
        "missing_rates": missing_rates,
        "anomalies": anomalies or [],
        "columns": list(df.columns),
    }

