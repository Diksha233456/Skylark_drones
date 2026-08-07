"""Reusable business intelligence analytics over cleaned monday.com data."""

from __future__ import annotations

from datetime import date
from typing import Any

import pandas as pd

try:
    from .utils import format_money, format_percent, json_safe, records, safe_divide
except ImportError:  # pragma: no cover
    from utils import format_money, format_percent, json_safe, records, safe_divide


TODAY = pd.Timestamp(date.today())


def build_analytics_bundle(
    deals: pd.DataFrame,
    work_orders: pd.DataFrame,
    quality_report: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build every analytics section used by the API, UI, and AI agent."""
    bundle = {
        "pipeline": pipeline_health(deals),
        "revenue": revenue_summary(deals, work_orders),
        "projects": project_completion(work_orders),
        "delayed_projects": delayed_projects(work_orders),
        "sectors": sector_analysis(deals, work_orders),
        "expected_revenue": expected_revenue(deals, work_orders),
        "monthly_trends": monthly_trends(deals, work_orders),
        "customers": top_customers(deals, work_orders),
        "quality": quality_report or {},
    }
    bundle["leadership_summary"] = leadership_summary(bundle)
    return json_safe(bundle)


def pipeline_health(deals: pd.DataFrame) -> dict[str, Any]:
    """Calculate pipeline counts, value, weight, conversion, and stale deals."""
    if deals.empty:
        return _empty_section("pipeline", "No deal records were returned from monday.com.")

    work = deals.copy()
    _ensure_columns(work, ["deal_status", "deal_value", "probability_weight", "sector"])
    work["deal_value"] = pd.to_numeric(work["deal_value"], errors="coerce").fillna(0.0)
    work["probability_weight"] = pd.to_numeric(work["probability_weight"], errors="coerce").fillna(0.0)

    statuses = work["deal_status"].fillna("Unknown")
    open_mask = statuses.eq("Open")
    active_mask = statuses.isin(["Open", "On Hold"])
    won_mask = statuses.eq("Won")
    dead_mask = statuses.eq("Dead")

    open_deals = work.loc[open_mask].copy()
    active_deals = work.loc[active_mask].copy()
    closed_count = int(won_mask.sum() + dead_mask.sum())
    conversion_rate = safe_divide(float(won_mask.sum()), float(closed_count))

    stale_mask = pd.Series(False, index=work.index)
    if "tentative_close_date" in work.columns:
        tentative = pd.to_datetime(work["tentative_close_date"], errors="coerce")
        stale_mask = open_mask & tentative.notna() & tentative.lt(TODAY)

    stage_breakdown = _group_counts_values(work, "deal_stage", "deal_value", 20)
    sector_pipeline = _group_counts_values(open_deals, "sector", "deal_value", 10)
    probability_breakdown = _group_counts_values(open_deals, "closure_probability", "deal_value", 10)

    weighted_pipeline = float((active_deals["deal_value"] * active_deals["probability_weight"]).sum())
    mean_deal_size = open_deals["deal_value"].mean()
    avg_open_deal_size = float(mean_deal_size) if pd.notna(mean_deal_size) else 0.0

    return {
        "section": "pipeline",
        "total_deals": int(len(work)),
        "open_deals": int(open_mask.sum()),
        "won_deals": int(won_mask.sum()),
        "dead_deals": int(dead_mask.sum()),
        "on_hold_deals": int(statuses.eq("On Hold").sum()),
        "open_pipeline_value": float(open_deals["deal_value"].sum()),
        "weighted_pipeline_value": weighted_pipeline,
        "average_open_deal_size": avg_open_deal_size,
        "win_rate_on_closed_deals": conversion_rate,
        "stale_open_deals": int(stale_mask.sum()),
        "status_counts": _value_counts(work, "deal_status"),
        "stage_breakdown": stage_breakdown,
        "probability_breakdown": probability_breakdown,
        "sector_pipeline": sector_pipeline,
        "headline": (
            f"{int(open_mask.sum())} open deals worth "
            f"{format_money(float(open_deals['deal_value'].sum()))}; weighted pipeline is "
            f"{format_money(weighted_pipeline)}."
        ),
    }


def revenue_summary(deals: pd.DataFrame, work_orders: pd.DataFrame) -> dict[str, Any]:
    """Calculate revenue, billing, collection, receivables, and won deal value."""
    wo = work_orders.copy()
    _ensure_columns(
        wo,
        [
            "amount_in_gst",
            "billed_in_gst",
            "collected_in_gst",
            "to_be_billed_in_gst",
            "amount_receivable",
            "sector",
            "invoice_status",
        ],
    )
    for column in [
        "amount_in_gst",
        "billed_in_gst",
        "collected_in_gst",
        "to_be_billed_in_gst",
        "amount_receivable",
    ]:
        wo[column] = pd.to_numeric(wo[column], errors="coerce").fillna(0.0)

    contracted = float(wo["amount_in_gst"].sum())
    billed = float(wo["billed_in_gst"].sum())
    collected = float(wo["collected_in_gst"].sum())
    to_be_billed = float(wo["to_be_billed_in_gst"].sum())
    receivable = float(wo["amount_receivable"].sum())

    won_deal_value = 0.0
    if not deals.empty and {"deal_status", "deal_value"}.issubset(deals.columns):
        won_deal_value = float(
            pd.to_numeric(deals.loc[deals["deal_status"].eq("Won"), "deal_value"], errors="coerce")
            .fillna(0.0)
            .sum()
        )

    return {
        "section": "revenue",
        "work_order_count": int(len(wo)),
        "contracted_value": contracted,
        "billed_value": billed,
        "collected_value": collected,
        "to_be_billed_value": to_be_billed,
        "receivable_value": receivable,
        "billing_rate": safe_divide(billed, contracted),
        "collection_rate": safe_divide(collected, billed),
        "receivable_rate": safe_divide(receivable, billed),
        "won_deal_value": won_deal_value,
        "invoice_status_counts": _value_counts(wo, "invoice_status"),
        "sector_revenue": _group_revenue(wo, "sector"),
        "headline": (
            f"Collected {format_money(collected)} against billed value "
            f"{format_money(billed)} ({format_percent(safe_divide(collected, billed))})."
        ),
    }


def expected_revenue(deals: pd.DataFrame, work_orders: pd.DataFrame) -> dict[str, Any]:
    """Estimate weighted deal revenue and operational unbilled revenue."""
    pipe = pipeline_health(deals)
    revenue = revenue_summary(deals, work_orders)

    deal_months = []
    if not deals.empty and {"tentative_close_date", "deal_value", "probability_weight"}.issubset(deals.columns):
        work = deals.copy()
        work["tentative_close_date"] = pd.to_datetime(work["tentative_close_date"], errors="coerce")
        work["deal_value"] = pd.to_numeric(work["deal_value"], errors="coerce").fillna(0.0)
        work["probability_weight"] = pd.to_numeric(work["probability_weight"], errors="coerce").fillna(0.0)
        work = work.loc[work["deal_status"].fillna("").eq("Open") & work["tentative_close_date"].notna()]
        work["month"] = work["tentative_close_date"].dt.to_period("M").astype(str)
        work["weighted_value"] = work["deal_value"] * work["probability_weight"]
        deal_months = records(
            work.groupby("month", dropna=False, as_index=False)
            .agg(open_deals=("deal_name", "count"), weighted_pipeline=("weighted_value", "sum"))
            .sort_values("month"),
        )

    return {
        "section": "expected_revenue",
        "weighted_pipeline_value": pipe.get("weighted_pipeline_value", 0.0),
        "open_pipeline_value": pipe.get("open_pipeline_value", 0.0),
        "to_be_billed_value": revenue.get("to_be_billed_value", 0.0),
        "receivable_value": revenue.get("receivable_value", 0.0),
        "expected_near_term_total": float(
            pipe.get("weighted_pipeline_value", 0.0)
            + revenue.get("to_be_billed_value", 0.0)
            + revenue.get("receivable_value", 0.0)
        ),
        "deal_monthly_weighted_pipeline": deal_months,
    }


def delayed_projects(work_orders: pd.DataFrame) -> dict[str, Any]:
    """Identify work orders that need operational, billing, or collection attention."""
    if work_orders.empty:
        return _empty_section("delayed_projects", "No work order records were returned from monday.com.")

    wo = work_orders.copy()
    _ensure_columns(
        wo,
        [
            "deal_name",
            "customer_code",
            "execution_status",
            "probable_end_date",
            "amount_in_gst",
            "amount_receivable",
            "to_be_billed_in_gst",
            "billing_status",
            "invoice_status",
            "ar_priority",
            "sector",
        ],
    )
    for column in ["amount_in_gst", "amount_receivable", "to_be_billed_in_gst"]:
        wo[column] = pd.to_numeric(wo[column], errors="coerce").fillna(0.0)
    wo["probable_end_date"] = pd.to_datetime(wo["probable_end_date"], errors="coerce")

    completed = wo["execution_status"].fillna("Unknown").isin(["Completed"])
    schedule_delayed = wo["probable_end_date"].notna() & wo["probable_end_date"].lt(TODAY) & ~completed
    billing_attention = (
        wo["amount_receivable"].gt(0)
        | wo["to_be_billed_in_gst"].gt(0)
        | wo["billing_status"].fillna("").isin(["Update Required", "Paused"])
        | wo["invoice_status"].fillna("").isin(["Not Billed", "Partially Billed", "Paused"])
    )
    priority_ar = wo["ar_priority"].fillna("").str.lower().eq("priority")
    paused = wo["execution_status"].fillna("").isin(["Paused", "Waiting on Client", "Not Started"])
    attention_mask = schedule_delayed | billing_attention | priority_ar | paused

    attention = wo.loc[attention_mask].copy()
    attention["days_overdue"] = (TODAY - attention["probable_end_date"]).dt.days
    attention["days_overdue"] = attention["days_overdue"].where(attention["days_overdue"].gt(0), 0).fillna(0)
    attention["attention_reason"] = attention.apply(_attention_reason, axis=1)
    attention = attention.sort_values(
        by=["amount_receivable", "to_be_billed_in_gst", "days_overdue"],
        ascending=False,
    )

    return {
        "section": "delayed_projects",
        "projects_requiring_attention": int(attention_mask.sum()),
        "schedule_delayed_projects": int(schedule_delayed.sum()),
        "billing_attention_projects": int(billing_attention.sum()),
        "priority_ar_projects": int(priority_ar.sum()),
        "paused_or_blocked_projects": int(paused.sum()),
        "top_attention_items": records(
            attention[
                [
                    "deal_name",
                    "customer_code",
                    "sector",
                    "execution_status",
                    "probable_end_date",
                    "amount_receivable",
                    "to_be_billed_in_gst",
                    "days_overdue",
                    "attention_reason",
                ]
            ],
            20,
        ),
    }


def project_completion(work_orders: pd.DataFrame) -> dict[str, Any]:
    """Calculate project execution and billing completion metrics."""
    if work_orders.empty:
        return _empty_section("projects", "No work order records were returned from monday.com.")

    wo = work_orders.copy()
    _ensure_columns(wo, ["execution_status", "wo_status_billed", "invoice_status", "sector"])
    completed = wo["execution_status"].fillna("").eq("Completed")
    active = wo["execution_status"].fillna("").isin(["Ongoing", "Partially Completed"])
    not_started = wo["execution_status"].fillna("").eq("Not Started")
    blocked = wo["execution_status"].fillna("").isin(["Paused", "Waiting on Client"])

    return {
        "section": "projects",
        "total_work_orders": int(len(wo)),
        "completed_work_orders": int(completed.sum()),
        "active_work_orders": int(active.sum()),
        "not_started_work_orders": int(not_started.sum()),
        "blocked_work_orders": int(blocked.sum()),
        "completion_rate": safe_divide(float(completed.sum()), float(len(wo))),
        "execution_status_counts": _value_counts(wo, "execution_status"),
        "billing_status_counts": _value_counts(wo, "wo_status_billed"),
        "invoice_status_counts": _value_counts(wo, "invoice_status"),
        "sector_completion": _sector_completion(wo),
    }


def sector_analysis(deals: pd.DataFrame, work_orders: pd.DataFrame) -> dict[str, Any]:
    """Combine deal funnel and work order performance by sector."""
    deal_sector = pd.DataFrame()
    if not deals.empty:
        d = deals.copy()
        _ensure_columns(d, ["sector", "deal_status", "deal_value", "probability_weight"])
        d["deal_value"] = pd.to_numeric(d["deal_value"], errors="coerce").fillna(0.0)
        d["probability_weight"] = pd.to_numeric(d["probability_weight"], errors="coerce").fillna(0.0)
        d["weighted_value"] = d["deal_value"] * d["probability_weight"]
        d["sector"] = d["sector"].fillna("Unknown")
        deal_sector = (
            d.groupby("sector", as_index=False)
            .agg(
                deals=("deal_status", "count"),
                open_deals=("deal_status", lambda s: int(s.eq("Open").sum())),
                won_deals=("deal_status", lambda s: int(s.eq("Won").sum())),
                dead_deals=("deal_status", lambda s: int(s.eq("Dead").sum())),
                open_pipeline=("deal_value", lambda s: float(s[d.loc[s.index, "deal_status"].eq("Open")].sum())),
                weighted_pipeline=("weighted_value", "sum"),
            )
        )

    wo_sector = pd.DataFrame()
    if not work_orders.empty:
        w = work_orders.copy()
        _ensure_columns(w, ["sector", "amount_in_gst", "billed_in_gst", "collected_in_gst", "amount_receivable", "execution_status"])
        for column in ["amount_in_gst", "billed_in_gst", "collected_in_gst", "amount_receivable"]:
            w[column] = pd.to_numeric(w[column], errors="coerce").fillna(0.0)
        w["sector"] = w["sector"].fillna("Unknown")
        w["is_completed"] = w["execution_status"].fillna("").eq("Completed")
        wo_sector = (
            w.groupby("sector", as_index=False)
            .agg(
                work_orders=("execution_status", "count"),
                contracted_value=("amount_in_gst", "sum"),
                billed_value=("billed_in_gst", "sum"),
                collected_value=("collected_in_gst", "sum"),
                receivable_value=("amount_receivable", "sum"),
                completed_work_orders=("is_completed", "sum"),
            )
        )
        wo_sector["completion_rate"] = wo_sector.apply(
            lambda row: safe_divide(row["completed_work_orders"], row["work_orders"]), axis=1
        )
        wo_sector["collection_rate"] = wo_sector.apply(
            lambda row: safe_divide(row["collected_value"], row["billed_value"]), axis=1
        )

    if deal_sector.empty and wo_sector.empty:
        return _empty_section("sectors", "No sector data was available.")

    merged = pd.merge(deal_sector, wo_sector, on="sector", how="outer").fillna(0)
    merged = merged.sort_values(["contracted_value", "open_pipeline"], ascending=False)
    return {
        "section": "sectors",
        "sector_count": int(len(merged)),
        "sectors": records(merged),
        "top_revenue_sectors": records(merged.sort_values("contracted_value", ascending=False), 5),
        "top_pipeline_sectors": records(merged.sort_values("open_pipeline", ascending=False), 5),
    }


def monthly_trends(deals: pd.DataFrame, work_orders: pd.DataFrame) -> dict[str, Any]:
    """Build monthly trend series for deals and work orders."""
    trends = {
        "deal_creation": _monthly_count_value(deals, "created_date", "deal_value", "created_deals"),
        "deal_expected_close": _monthly_count_value(
            deals.loc[deals["deal_status"].eq("Open")] if "deal_status" in deals.columns else deals,
            "tentative_close_date",
            "deal_value",
            "open_deals",
        ),
        "work_order_po": _monthly_count_value(work_orders, "po_date", "amount_in_gst", "work_orders"),
        "billing": _monthly_count_value(work_orders, "last_invoice_date", "billed_in_gst", "invoices"),
    }
    return {"section": "monthly_trends", **trends}


def top_customers(deals: pd.DataFrame, work_orders: pd.DataFrame) -> dict[str, Any]:
    """Return top work-order customers and deal clients without forcing unsafe joins."""
    top_work_order_customers = []
    if not work_orders.empty:
        w = work_orders.copy()
        _ensure_columns(w, ["customer_code", "amount_in_gst", "billed_in_gst", "collected_in_gst", "amount_receivable"])
        for column in ["amount_in_gst", "billed_in_gst", "collected_in_gst", "amount_receivable"]:
            w[column] = pd.to_numeric(w[column], errors="coerce").fillna(0.0)
        w["customer_code"] = w["customer_code"].fillna("Unknown")
        grouped = (
            w.groupby("customer_code", as_index=False)
            .agg(
                work_orders=("customer_code", "count"),
                contracted_value=("amount_in_gst", "sum"),
                billed_value=("billed_in_gst", "sum"),
                collected_value=("collected_in_gst", "sum"),
                receivable_value=("amount_receivable", "sum"),
            )
            .sort_values("contracted_value", ascending=False)
        )
        grouped["collection_rate"] = grouped.apply(
            lambda row: safe_divide(row["collected_value"], row["billed_value"]), axis=1
        )
        top_work_order_customers = records(grouped, 15)

    top_deal_clients = []
    if not deals.empty:
        d = deals.copy()
        _ensure_columns(d, ["client_code", "deal_status", "deal_value", "probability_weight"])
        d["deal_value"] = pd.to_numeric(d["deal_value"], errors="coerce").fillna(0.0)
        d["probability_weight"] = pd.to_numeric(d["probability_weight"], errors="coerce").fillna(0.0)
        d["weighted_value"] = d["deal_value"] * d["probability_weight"]
        d["client_code"] = d["client_code"].fillna("Unknown")
        grouped = (
            d.groupby("client_code", as_index=False)
            .agg(
                deals=("client_code", "count"),
                open_deals=("deal_status", lambda s: int(s.eq("Open").sum())),
                won_deals=("deal_status", lambda s: int(s.eq("Won").sum())),
                pipeline_value=("deal_value", lambda s: float(s[d.loc[s.index, "deal_status"].eq("Open")].sum())),
                weighted_pipeline=("weighted_value", "sum"),
            )
            .sort_values("weighted_pipeline", ascending=False)
        )
        top_deal_clients = records(grouped, 15)

    return {
        "section": "customers",
        "top_work_order_customers": top_work_order_customers,
        "top_deal_clients": top_deal_clients,
        "join_note": (
            "Customer and client codes are reported separately because the sample schemas use "
            "different masked code families."
        ),
    }


def leadership_summary(bundle: dict[str, Any]) -> dict[str, Any]:
    """Create a compact deterministic leadership update from analytics sections."""
    pipeline = bundle.get("pipeline", {})
    revenue = bundle.get("revenue", {})
    projects = bundle.get("projects", {})
    delayed = bundle.get("delayed_projects", {})

    watchouts = []
    if pipeline.get("stale_open_deals", 0):
        watchouts.append(f"{pipeline['stale_open_deals']} open deals have tentative close dates in the past.")
    if delayed.get("projects_requiring_attention", 0):
        watchouts.append(f"{delayed['projects_requiring_attention']} work orders require attention.")
    if revenue.get("receivable_value", 0) > 0:
        watchouts.append(f"Receivables stand at {format_money(revenue['receivable_value'])}.")

    opportunities = []
    sector_pipeline = pipeline.get("sector_pipeline", [])
    if sector_pipeline:
        top_sector = sector_pipeline[0]
        opportunities.append(
            f"{top_sector.get('sector', 'Unknown')} leads open pipeline at "
            f"{format_money(top_sector.get('value', 0))}."
        )
    top_revenue_sectors = bundle.get("sectors", {}).get("top_revenue_sectors", [])
    if top_revenue_sectors:
        top_revenue = top_revenue_sectors[0]
        opportunities.append(
            f"{top_revenue.get('sector', 'Unknown')} leads work-order value at "
            f"{format_money(top_revenue.get('contracted_value', 0))}."
        )

    return {
        "section": "leadership_summary",
        "snapshot": {
            "open_pipeline_value": pipeline.get("open_pipeline_value", 0.0),
            "weighted_pipeline_value": pipeline.get("weighted_pipeline_value", 0.0),
            "contracted_value": revenue.get("contracted_value", 0.0),
            "billed_value": revenue.get("billed_value", 0.0),
            "collected_value": revenue.get("collected_value", 0.0),
            "collection_rate": revenue.get("collection_rate", 0.0),
            "project_completion_rate": projects.get("completion_rate", 0.0),
        },
        "watchouts": watchouts,
        "opportunities": opportunities,
        "recommended_actions": [
            "Review stale open deals and confirm next close actions with owners.",
            "Prioritize billing updates where receivables or unbilled value are material.",
            "Use sector performance to shape the next founder update and sales focus.",
        ],
        "headline": (
            f"Open pipeline: {format_money(pipeline.get('open_pipeline_value', 0))}; "
            f"collections: {format_money(revenue.get('collected_value', 0))}; "
            f"project completion: {format_percent(projects.get('completion_rate', 0))}."
        ),
    }


def _empty_section(section: str, message: str) -> dict[str, Any]:
    return {"section": section, "message": message}


def _ensure_columns(df: pd.DataFrame, columns: list[str]) -> None:
    for column in columns:
        if column not in df.columns:
            df[column] = pd.NA


def _value_counts(df: pd.DataFrame, column: str) -> list[dict[str, Any]]:
    if column not in df.columns or df.empty:
        return []
    counts = df[column].fillna("Unknown").astype(str).value_counts(dropna=False)
    return [{"label": str(index), "count": int(value)} for index, value in counts.items()]


def _group_counts_values(
    df: pd.DataFrame,
    group_column: str,
    value_column: str,
    limit: int,
) -> list[dict[str, Any]]:
    if df.empty:
        return []
    _ensure_columns(df, [group_column, value_column])
    grouped = (
        df.assign(**{group_column: df[group_column].fillna("Unknown")})
        .groupby(group_column, as_index=False)
        .agg(count=(group_column, "count"), value=(value_column, "sum"))
        .sort_values("value", ascending=False)
    )
    return records(grouped, limit)


def _group_revenue(df: pd.DataFrame, group_column: str) -> list[dict[str, Any]]:
    if df.empty:
        return []
    grouped = (
        df.assign(**{group_column: df[group_column].fillna("Unknown")})
        .groupby(group_column, as_index=False)
        .agg(
            work_orders=(group_column, "count"),
            contracted_value=("amount_in_gst", "sum"),
            billed_value=("billed_in_gst", "sum"),
            collected_value=("collected_in_gst", "sum"),
            receivable_value=("amount_receivable", "sum"),
        )
        .sort_values("contracted_value", ascending=False)
    )
    grouped["collection_rate"] = grouped.apply(
        lambda row: safe_divide(row["collected_value"], row["billed_value"]), axis=1
    )
    return records(grouped, 20)


def _attention_reason(row: pd.Series) -> str:
    reasons = []
    if pd.notna(row.get("probable_end_date")) and row.get("probable_end_date") < TODAY and row.get("execution_status") != "Completed":
        reasons.append("schedule overdue")
    if _scalar_float(row.get("amount_receivable")) > 0:
        reasons.append("receivable pending")
    if _scalar_float(row.get("to_be_billed_in_gst")) > 0:
        reasons.append("unbilled value")
    if _scalar_text(row.get("billing_status")) in {"Update Required", "Paused"}:
        reasons.append("billing status")
    if _scalar_text(row.get("ar_priority")).lower() == "priority":
        reasons.append("priority AR")
    if _scalar_text(row.get("execution_status")) in {"Paused", "Waiting on Client", "Not Started"}:
        reasons.append("execution blocked/not started")
    return ", ".join(reasons) if reasons else "review"

def _scalar_text(value: Any) -> str:
    if value is None or pd.isna(value):
        return ""
    return str(value)


def _scalar_float(value: Any) -> float:
    if value is None or pd.isna(value):
        return 0.0
    return float(value)

def _sector_completion(df: pd.DataFrame) -> list[dict[str, Any]]:
    if df.empty:
        return []
    work = df.copy()
    work["sector"] = work["sector"].fillna("Unknown")
    work["is_completed"] = work["execution_status"].fillna("").eq("Completed")
    grouped = (
        work.groupby("sector", as_index=False)
        .agg(work_orders=("execution_status", "count"), completed=("is_completed", "sum"))
        .sort_values("work_orders", ascending=False)
    )
    grouped["completion_rate"] = grouped.apply(
        lambda row: safe_divide(row["completed"], row["work_orders"]), axis=1
    )
    return records(grouped, 20)


def _monthly_count_value(
    df: pd.DataFrame,
    date_column: str,
    value_column: str,
    count_name: str,
) -> list[dict[str, Any]]:
    if df.empty or date_column not in df.columns:
        return []
    work = df.copy()
    work[date_column] = pd.to_datetime(work[date_column], errors="coerce", format="mixed")
    work = work.loc[work[date_column].notna()].copy()
    if work.empty:
        return []
    if value_column not in work.columns:
        work[value_column] = 0.0
    work[value_column] = pd.to_numeric(work[value_column], errors="coerce").fillna(0.0)
    work["month"] = work[date_column].dt.strftime("%Y-%m")
    grouped = (
        work.groupby("month", as_index=False)
        .agg(**{count_name: (date_column, "count"), "value": (value_column, "sum")})
        .sort_values("month")
    )
    return records(grouped)

