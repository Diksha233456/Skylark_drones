"""Flask web application for the Skylark Drones Business Intelligence Agent.

Self-contained: directly imports analytics modules, no HTTP hop needed.
Run with:  python app.py
Or:        flask --app app run --debug
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from flask import Flask, jsonify, redirect, render_template, request, url_for
from flask_cors import CORS

try:
    from .analytics import build_analytics_bundle
    from .config import get_settings, reset_settings_cache
    from .data_cleaner import CleanedData, clean_all
    from .llm import answer_question
    from .monday_client import (
        BOARD_DISCOVERY_QUERY,
        MissingBoardConfiguration,
        MondayAPIError,
        MondayClient,
    )
    from .utils import format_money, format_percent, json_safe
except ImportError:  # pragma: no cover — running module directly
    from analytics import build_analytics_bundle
    from config import get_settings, reset_settings_cache
    from data_cleaner import CleanedData, clean_all
    from llm import answer_question
    from monday_client import (
        BOARD_DISCOVERY_QUERY,
        MissingBoardConfiguration,
        MondayAPIError,
        MondayClient,
    )
    from utils import format_money, format_percent, json_safe


try:
    from .data_service import CachedAnalytics, DataService, data_service as _data_service
except ImportError:  # pragma: no cover
    from data_service import CachedAnalytics, DataService, data_service as _data_service


# ---------------------------------------------------------------------------
# Plotly helper — returns JSON string suitable for Plotly.react()
# ---------------------------------------------------------------------------


def _fig_json(fig: go.Figure) -> str:
    """Serialize a Plotly figure to JSON for template injection."""
    fig.update_layout(
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Inter, system-ui, sans-serif", color="#94a3b8", size=12),
        margin=dict(l=12, r=12, t=44, b=36),
        legend=dict(
            bgcolor="rgba(15,23,42,0.6)",
            bordercolor="rgba(255,255,255,0.08)",
            borderwidth=1,
            font=dict(color="#94a3b8", size=11),
        ),
        title_font=dict(color="#e2e8f0", size=14, family="Inter, sans-serif"),
        xaxis=dict(
            gridcolor="rgba(255,255,255,0.05)",
            linecolor="rgba(255,255,255,0.08)",
            tickfont=dict(color="#64748b", size=11),
            zerolinecolor="rgba(255,255,255,0.06)",
        ),
        yaxis=dict(
            gridcolor="rgba(255,255,255,0.05)",
            linecolor="rgba(255,255,255,0.08)",
            tickfont=dict(color="#64748b", size=11),
            zerolinecolor="rgba(255,255,255,0.06)",
        ),
        hoverlabel=dict(
            bgcolor="#0f1629",
            bordercolor="rgba(99,102,241,0.4)",
            font=dict(color="#e2e8f0", size=12, family="Inter, sans-serif"),
        ),
    )
    return fig.to_json()


# Premium brand palette for all charts
_PALETTE = ["#6366f1", "#3b82f6", "#10b981", "#f59e0b", "#8b5cf6", "#14b8a6", "#ef4444", "#ec4899"]


def _bar(
    rows: list[dict[str, Any]],
    x: str,
    y: str,
    title: str,
    color: str | None = None,
    horizontal: bool = False,
) -> str | None:
    """Build a sleek Plotly bar chart JSON string."""
    df = pd.DataFrame(rows)
    if df.empty or x not in df.columns or y not in df.columns:
        return None

    if horizontal:
        fig = px.bar(df, x=y, y=x, title=title, orientation="h",
                     color_discrete_sequence=_PALETTE)
        fig.update_layout(yaxis=dict(autorange="reversed"))
    else:
        fig = px.bar(df, x=x, y=y, title=title,
                     color=color or x,
                     color_discrete_sequence=_PALETTE)

    fig.update_traces(
        marker_line_width=0,
        marker_line_color="rgba(0,0,0,0)",
        hovertemplate="<b>%{x}</b><br>%{y:,.0f}<extra></extra>" if not horizontal else
                      "<b>%{y}</b><br>%{x:,.0f}<extra></extra>",
    )
    fig.update_layout(showlegend=False, bargap=0.35)
    return _fig_json(fig)


def _grouped_bar(
    rows: list[dict[str, Any]],
    x: str,
    y_cols: list[str],
    labels: list[str],
    title: str,
) -> str | None:
    """Build a grouped bar chart for multi-series comparisons."""
    df = pd.DataFrame(rows)
    if df.empty or x not in df.columns:
        return None
    fig = go.Figure()
    for col, label, color in zip(y_cols, labels, _PALETTE):
        if col not in df.columns:
            continue
        fig.add_trace(go.Bar(
            name=label, x=df[x], y=df[col],
            marker_color=color,
            marker_line_width=0,
            hovertemplate=f"<b>%{{x}}</b><br>{label}: %{{y:,.0f}}<extra></extra>",
        ))
    fig.update_layout(title=title, barmode="group", bargap=0.25, bargroupgap=0.08)
    return _fig_json(fig)


def _pie(
    rows: list[dict[str, Any]],
    names: str,
    values: str,
    title: str,
) -> str | None:
    """Build a premium Plotly donut chart JSON string."""
    df = pd.DataFrame(rows)
    if df.empty or names not in df.columns or values not in df.columns:
        return None
    fig = go.Figure(data=[go.Pie(
        labels=df[names],
        values=df[values],
        hole=0.55,
        textinfo="label+percent",
        textfont=dict(color="#e2e8f0", size=11),
        marker=dict(colors=_PALETTE, line=dict(color="#0a0e1a", width=2)),
        hovertemplate="<b>%{label}</b><br>%{value}<br>%{percent}<extra></extra>",
    )])
    fig.update_layout(
        title=title,
        showlegend=True,
        legend=dict(orientation="h", yanchor="bottom", y=-0.25, xanchor="center", x=0.5),
    )
    return _fig_json(fig)


def _line(
    rows: list[dict[str, Any]],
    x: str,
    y: str,
    title: str,
) -> str | None:
    """Build a premium Plotly area line chart JSON string."""
    df = pd.DataFrame(rows)
    if df.empty or x not in df.columns or y not in df.columns:
        return None
    fig = go.Figure(data=[go.Scatter(
        x=df[x], y=df[y],
        mode="lines+markers",
        line=dict(color="#6366f1", width=2.5, shape="spline"),
        marker=dict(color="#818cf8", size=6, line=dict(color="#0a0e1a", width=1.5)),
        fill="tozeroy",
        fillcolor="rgba(99,102,241,0.08)",
        hovertemplate="<b>%{x}</b><br>%{y:,.0f}<extra></extra>",
    )])
    fig.update_layout(title=title)
    return _fig_json(fig)


def _df_to_table(df: pd.DataFrame, limit: int = 50) -> list[dict[str, Any]]:
    """Convert a DataFrame to JSON-safe records for HTML table rendering."""
    if df.empty:
        return []
    subset = df.head(limit).copy()
    # Convert timestamps to strings for JSON serialisation
    for col in subset.select_dtypes(include=["datetime64[ns]", "datetimetz"]).columns:
        subset[col] = subset[col].dt.strftime("%Y-%m-%d").where(subset[col].notna(), "")
    return json_safe(subset.to_dict(orient="records"))


# ---------------------------------------------------------------------------
# Flask app factory
# ---------------------------------------------------------------------------


def create_app() -> Flask:
    """Create and configure the Flask application."""
    settings = get_settings()
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.secret_key = settings.secret_key
    CORS(app, origins=settings.allowed_origins)

    # ------------------------------------------------------------------
    # Helper: load data or redirect to config page
    # ------------------------------------------------------------------

    def _load() -> tuple[CachedAnalytics | None, str | None]:
        """Return (cache, error_message). On MissingBoardConfiguration return None."""
        try:
            cache = _data_service.load()
            return cache, None
        except MissingBoardConfiguration:
            return None, "missing_boards"
        except MondayAPIError as exc:
            return None, str(exc)
        except Exception as exc:
            return None, f"Unexpected error: {exc}"

    # ------------------------------------------------------------------
    # Routes
    # ------------------------------------------------------------------

    @app.route("/")
    def index() -> Any:
        """Dashboard — leadership KPIs, charts, top customers, recent work orders."""
        refresh = request.args.get("refresh") == "1"
        if refresh:
            reset_settings_cache()
            _data_service._cache = None

        cache, error = _load()
        if cache is None:
            if error == "missing_boards":
                return redirect(url_for("config"))
            return render_template("error.html", message=error)

        b = cache.bundle
        pipeline = b["pipeline"]
        revenue = b["revenue"]
        projects = b["projects"]

        charts = {
            "sector_pipeline": _bar(
                pipeline.get("sector_pipeline", []),
                "sector", "value", "Open Pipeline by Sector (INR)",
                horizontal=True,
            ),
            "deal_status": _pie(
                pipeline.get("status_counts", []),
                "label", "count", "Deal Status Distribution",
            ),
            "sector_revenue": _grouped_bar(
                revenue.get("sector_revenue", []),
                "sector",
                ["contracted_value", "billed_value", "collected_value"],
                ["Contracted", "Billed", "Collected"],
                "Revenue by Sector (INR)",
            ),
            "monthly_trend": _line(
                b.get("monthly_trends", {}).get("work_order_po", []),
                "month", "value", "Work Orders by Month",
            ),
        }

        recent_cols = [
            "deal_name", "customer_code", "sector",
            "execution_status", "amount_in_gst", "amount_receivable", "po_date",
        ]
        wo = cache.cleaned.work_orders
        if "po_date" in wo.columns:
            wo = wo.sort_values("po_date", ascending=False)
        available = [c for c in recent_cols if c in wo.columns]
        recent_wo = _df_to_table(wo[available], 12)

        top_customers = b.get("customers", {}).get("top_work_order_customers", [])[:8]
        summary = b["leadership_summary"]

        return render_template(
            "index.html",
            summary=summary,
            pipeline=pipeline,
            revenue=revenue,
            projects=projects,
            charts=charts,
            top_customers=top_customers,
            recent_wo=recent_wo,
            fmt_money=format_money,
            fmt_pct=format_percent,
        )

    @app.route("/pipeline")
    def pipeline_page() -> Any:
        """Pipeline health — deal funnel analytics."""
        cache, error = _load()
        if cache is None:
            return redirect(url_for("config")) if error == "missing_boards" else render_template("error.html", message=error)

        pipeline = cache.bundle["pipeline"]
        charts = {
            "stage": _bar(pipeline.get("stage_breakdown", []), "deal_stage", "value",
                          "Deal Value by Stage (INR)", horizontal=True),
            "probability": _pie(pipeline.get("probability_breakdown", []), "closure_probability", "count",
                                "Open Deals by Closure Probability"),
            "sector": _bar(pipeline.get("sector_pipeline", []), "sector", "value",
                           "Open Pipeline by Sector (INR)", horizontal=True),
            "status": _pie(pipeline.get("status_counts", []), "label", "count",
                           "Deal Status Distribution"),
        }
        return render_template(
            "pipeline.html",
            pipeline=pipeline,
            charts=charts,
            fmt_money=format_money,
            fmt_pct=format_percent,
        )

    @app.route("/revenue")
    def revenue_page() -> Any:
        """Revenue & collections analytics."""
        cache, error = _load()
        if cache is None:
            return redirect(url_for("config")) if error == "missing_boards" else render_template("error.html", message=error)

        revenue = cache.bundle["revenue"]
        expected = cache.bundle["expected_revenue"]
        charts = {
            "collections_sector": _grouped_bar(
                revenue.get("sector_revenue", []),
                "sector",
                ["contracted_value", "billed_value", "collected_value"],
                ["Contracted", "Billed", "Collected"],
                "Revenue Breakdown by Sector (INR)",
            ),
            "invoice_status": _pie(
                revenue.get("invoice_status_counts", []), "label", "count", "Invoice Status",
            ),
            "weighted_pipeline": _bar(
                expected.get("deal_monthly_weighted_pipeline", []),
                "month", "weighted_pipeline", "Weighted Pipeline by Close Month (INR)",
            ),
            "contracted_sector": _bar(
                revenue.get("sector_revenue", []), "sector", "contracted_value",
                "Contracted Value by Sector (INR)", horizontal=True,
            ),
        }
        return render_template(
            "revenue.html",
            revenue=revenue,
            expected=expected,
            sector_table=revenue.get("sector_revenue", []),
            charts=charts,
            fmt_money=format_money,
            fmt_pct=format_percent,
        )

    @app.route("/projects")
    def projects_page() -> Any:
        """Work order execution analytics."""
        cache, error = _load()
        if cache is None:
            return redirect(url_for("config")) if error == "missing_boards" else render_template("error.html", message=error)

        projects = cache.bundle["projects"]
        delayed = cache.bundle["delayed_projects"]
        charts = {
            "exec_status": _pie(
                projects.get("execution_status_counts", []), "label", "count", "Execution Status",
            ),
            "sector_completion": _bar(
                projects.get("sector_completion", []), "sector", "completion_rate", "Completion Rate by Sector",
            ),
            "invoice_status": _pie(
                projects.get("invoice_status_counts", []), "label", "count", "Invoice Status",
            ),
            "billing_status": _pie(
                projects.get("billing_status_counts", []), "label", "count", "Billing Status",
            ),
        }
        return render_template(
            "projects.html",
            projects=projects,
            delayed=delayed,
            attention_items=delayed.get("top_attention_items", [])[:15],
            charts=charts,
            fmt_money=format_money,
            fmt_pct=format_percent,
        )

    @app.route("/sectors")
    def sectors_page() -> Any:
        """Sector comparison analytics."""
        cache, error = _load()
        if cache is None:
            return redirect(url_for("config")) if error == "missing_boards" else render_template("error.html", message=error)

        sectors = cache.bundle["sectors"]
        charts = {
            "top_revenue": _bar(
                sectors.get("top_revenue_sectors", []), "sector", "contracted_value", "Top Revenue Sectors",
            ),
            "top_pipeline": _bar(
                sectors.get("top_pipeline_sectors", []), "sector", "open_pipeline", "Top Pipeline Sectors",
            ),
            "collection_rate": _bar(
                sectors.get("sectors", []), "sector", "collection_rate", "Collection Rate by Sector",
            ),
        }
        return render_template(
            "sectors.html",
            sectors=sectors,
            sector_rows=sectors.get("sectors", []),
            charts=charts,
            fmt_money=format_money,
            fmt_pct=format_percent,
        )

    @app.route("/customers")
    def customers_page() -> Any:
        """Top customers and deal client analytics."""
        cache, error = _load()
        if cache is None:
            return redirect(url_for("config")) if error == "missing_boards" else render_template("error.html", message=error)

        customers = cache.bundle["customers"]
        wo_customers = customers.get("top_work_order_customers", [])
        deal_clients = customers.get("top_deal_clients", [])

        charts = {
            "top_customers_bar": _bar(
                wo_customers[:10], "customer_code", "contracted_value", "Top Customers by Contracted Value",
            ),
            "top_clients_bar": _bar(
                deal_clients[:10], "client_code", "weighted_pipeline", "Top Deal Clients by Weighted Pipeline",
            ),
        }
        return render_template(
            "customers.html",
            wo_customers=wo_customers,
            deal_clients=deal_clients,
            charts=charts,
            fmt_money=format_money,
            fmt_pct=format_percent,
        )

    @app.route("/ask", methods=["GET", "POST"])
    def ask_page() -> Any:
        """AI chat interface — rule-based routing with Groq/OpenAI fallback."""
        answer_data: dict[str, Any] | None = None
        question = ""

        if request.method == "POST":
            # Support both AJAX JSON and regular form POST
            if request.is_json:
                body = request.get_json(force=True) or {}
                question = str(body.get("question", "")).strip()
            else:
                question = request.form.get("question", "").strip()

            if question:
                cache, error = _load()
                if cache is None:
                    if request.is_json:
                        return jsonify({"error": error or "Board configuration missing"}), 400
                    return redirect(url_for("config")) if error == "missing_boards" else render_template("error.html", message=error)

                try:
                    result = answer_question(question, cache.bundle)
                    answer_data = result
                    if request.is_json:
                        return jsonify(result)
                except Exception as exc:
                    if request.is_json:
                        return jsonify({"error": str(exc)}), 500
                    answer_data = {"error": str(exc), "answer": str(exc), "route": "error", "used_llm": False}

        example_questions = [
            "How healthy is our pipeline?",
            "Which sectors perform best?",
            "Which work orders require attention?",
            "What is our collection rate?",
            "Who are our top customers?",
            "Prepare a leadership summary.",
            "What is our expected revenue?",
            "Show me delayed projects.",
        ]

        return render_template(
            "ask.html",
            question=question,
            answer_data=answer_data,
            examples=example_questions,
        )

    @app.route("/data")
    def data_page() -> Any:
        """Data Explorer — raw cleaned dataframes and quality report."""
        cache, error = _load()
        if cache is None:
            return redirect(url_for("config")) if error == "missing_boards" else render_template("error.html", message=error)

        quality = cache.bundle.get("quality", {})
        deals_cols = list(cache.cleaned.deals.columns)
        wo_cols = list(cache.cleaned.work_orders.columns)
        deals_rows = _df_to_table(cache.cleaned.deals, 100)
        wo_rows = _df_to_table(cache.cleaned.work_orders, 100)

        return render_template(
            "data.html",
            quality=quality,
            deals_cols=deals_cols,
            deals_rows=deals_rows,
            wo_cols=wo_cols,
            wo_rows=wo_rows,
            deals_count=len(cache.cleaned.deals),
            wo_count=len(cache.cleaned.work_orders),
        )

    @app.route("/config")
    def config() -> Any:
        """Configuration page — shown when board IDs are missing."""
        settings = get_settings()
        boards: list[dict[str, Any]] = []
        discovery_error: str | None = None

        if settings.has_monday_token:
            try:
                boards = _data_service.discover_boards()
            except Exception as exc:
                discovery_error = str(exc)

        return render_template(
            "config.html",
            settings=settings,
            boards=boards,
            discovery_error=discovery_error,
            discovery_query=BOARD_DISCOVERY_QUERY,
        )

    @app.route("/refresh")
    def refresh() -> Any:
        """Force refresh the data cache and redirect to dashboard."""
        reset_settings_cache()
        _data_service.invalidate()
        try:
            _data_service.load(refresh=True)
        except Exception:
            pass
        return redirect(url_for("index"))

    # ------------------------------------------------------------------
    # API endpoint for AJAX use by the frontend
    # ------------------------------------------------------------------

    @app.route("/api/ask", methods=["POST"])
    def api_ask() -> Any:
        """JSON endpoint for Ask AI (used by app.js fetch)."""
        body = request.get_json(force=True) or {}
        question = str(body.get("question", "")).strip()
        if not question:
            return jsonify({"error": "question is required"}), 400

        cache, error = _load()
        if cache is None:
            return jsonify({"error": error or "Board configuration missing"}), 400

        try:
            result = answer_question(question, cache.bundle)
            return jsonify(result)
        except Exception as exc:
            return jsonify({"error": str(exc)}), 500

    @app.route("/api/summary")
    def api_summary() -> Any:
        """JSON summary for programmatic access."""
        cache, error = _load()
        if cache is None:
            return jsonify({"error": error}), 400
        return jsonify(cache.bundle.get("leadership_summary", {}))

    return app


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

app = create_app()

if __name__ == "__main__":
    settings = get_settings()
    app.run(host="0.0.0.0", port=5000, debug=settings.flask_debug)
