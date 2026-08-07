"""FastAPI service exposing Skylark BI analytics."""

from __future__ import annotations

import csv
import io
import time
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

try:
    from .analytics import build_analytics_bundle
    from .config import get_settings
    from .data_cleaner import CleanedData, clean_all
    from .llm import answer_question
    from .monday_client import (
        BOARD_DISCOVERY_QUERY,
        MissingBoardConfiguration,
        MondayAPIError,
        MondayAuthError,
        MondayClient,
        MondayRateLimitError,
    )
except ImportError:  # pragma: no cover
    from analytics import build_analytics_bundle
    from config import get_settings
    from data_cleaner import CleanedData, clean_all
    from llm import answer_question
    from monday_client import (
        BOARD_DISCOVERY_QUERY,
        MissingBoardConfiguration,
        MondayAPIError,
        MondayAuthError,
        MondayClient,
        MondayRateLimitError,
    )


app = FastAPI(
    title="Skylark Drones Business Intelligence Agent",
    version="1.0.0",
    description="Read-only BI agent over monday.com deal funnel and work order boards.",
)

_settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=_settings.allowed_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


class AskRequest(BaseModel):
    """Request body for conversational BI questions."""

    question: str = Field(..., min_length=3, max_length=1000)


class ExportRequest(BaseModel):
    """Request body for exporting aggregate analytics."""

    section: str = Field(default="summary")
    format: Literal["json", "csv"] = "json"


try:
    from .data_service import CachedAnalytics, DataService, data_service
except ImportError:  # pragma: no cover
    from data_service import CachedAnalytics, DataService, data_service


@app.get("/")
def root() -> dict[str, Any]:
    """Service metadata and configuration status."""
    settings = get_settings()
    return {
        "service": "Skylark Drones Business Intelligence Agent",
        "status": "ready",
        "monday_token_configured": settings.has_monday_token,
        "deals_board_configured": bool(settings.deals_board_id),
        "workorder_board_configured": bool(settings.workorder_board_id),
        "board_discovery_query": None if settings.has_board_ids else BOARD_DISCOVERY_QUERY,
        "routes": [
            "/summary",
            "/pipeline",
            "/revenue",
            "/projects",
            "/customers",
            "/sectors",
            "/ask",
            "/export",
        ],
    }


@app.get("/summary")
def get_summary(refresh: bool = False) -> dict[str, Any]:
    """Return founder-level leadership summary."""
    cache = _load_or_http(refresh)
    return cache.bundle["leadership_summary"]


@app.get("/pipeline")
def get_pipeline(refresh: bool = False) -> dict[str, Any]:
    """Return deal funnel health analytics."""
    cache = _load_or_http(refresh)
    return cache.bundle["pipeline"]


@app.get("/revenue")
def get_revenue(refresh: bool = False) -> dict[str, Any]:
    """Return billing, collection, receivable, and revenue analytics."""
    cache = _load_or_http(refresh)
    return {
        **cache.bundle["revenue"],
        "expected_revenue": cache.bundle["expected_revenue"],
    }


@app.get("/projects")
def get_projects(refresh: bool = False) -> dict[str, Any]:
    """Return work-order execution analytics and attention items."""
    cache = _load_or_http(refresh)
    return {
        **cache.bundle["projects"],
        "delayed_projects": cache.bundle["delayed_projects"],
    }


@app.get("/customers")
def get_customers(refresh: bool = False) -> dict[str, Any]:
    """Return top customer and client analytics."""
    cache = _load_or_http(refresh)
    return cache.bundle["customers"]


@app.get("/sectors")
def get_sectors(refresh: bool = False) -> dict[str, Any]:
    """Return combined sector performance analytics."""
    cache = _load_or_http(refresh)
    return cache.bundle["sectors"]


@app.post("/ask")
def ask(request: AskRequest, refresh: bool = False) -> dict[str, Any]:
    """Answer a founder-style business intelligence question."""
    cache = _load_or_http(refresh)
    return answer_question(request.question, cache.bundle)


@app.post("/export")
def export(request: ExportRequest, refresh: bool = False) -> Any:
    """Export aggregate analytics as JSON or CSV."""
    cache = _load_or_http(refresh)
    payload = _section_payload(cache.bundle, request.section)
    if request.format == "json":
        return JSONResponse(payload)

    output = io.StringIO()
    writer = csv.DictWriter(output, fieldnames=["metric", "value"])
    writer.writeheader()
    writer.writerows(_flatten_metrics(payload))
    output.seek(0)
    filename = f"skylark_{request.section.lower()}_analytics.csv"
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


def _load_or_http(refresh: bool = False) -> CachedAnalytics:
    try:
        return data_service.load(refresh)
    except MissingBoardConfiguration as exc:
        raise HTTPException(
            status_code=400,
            detail={
                "error": str(exc),
                "missing_keys": exc.missing_keys,
                "board_discovery_query": exc.discovery_query,
            },
        ) from exc
    except MondayAuthError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except MondayRateLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except MondayAPIError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


def _section_payload(bundle: dict[str, Any], section: str) -> dict[str, Any]:
    normalized = section.strip().lower().replace("-", "_").replace(" ", "_")
    mapping = {
        "summary": bundle.get("leadership_summary", {}),
        "leadership_summary": bundle.get("leadership_summary", {}),
        "pipeline": bundle.get("pipeline", {}),
        "revenue": bundle.get("revenue", {}),
        "projects": bundle.get("projects", {}),
        "customers": bundle.get("customers", {}),
        "sectors": bundle.get("sectors", {}),
        "expected_revenue": bundle.get("expected_revenue", {}),
        "monthly_trends": bundle.get("monthly_trends", {}),
        "quality": bundle.get("quality", {}),
        "all": bundle,
    }
    if normalized not in mapping:
        raise HTTPException(status_code=400, detail=f"Unknown export section: {section}")
    return mapping[normalized]


def _flatten_metrics(payload: Any, prefix: str = "") -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    if isinstance(payload, dict):
        for key, value in payload.items():
            next_prefix = f"{prefix}.{key}" if prefix else str(key)
            rows.extend(_flatten_metrics(value, next_prefix))
    elif isinstance(payload, list):
        for index, value in enumerate(payload[:25]):
            rows.extend(_flatten_metrics(value, f"{prefix}.{index}"))
    else:
        rows.append({"metric": prefix, "value": payload})
    return rows

