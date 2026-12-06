"""Read-only API for filtering service-usage.json from a dashboard.

Run with: uv run uvicorn app:app --reload
API docs: http://127.0.0.1:8000/docs
"""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

DATA_FILE = Path(__file__).with_name("service-usage.json")

@asynccontextmanager
async def lifespan(application: FastAPI):
    """Read the source file once at startup and prepare normalized service names."""
    records = load_records()

    # Normalize stored service values in memory. This makes capitalization
    # variants one service in both filter results and returned API records.
    for row in records:
        if isinstance(row.get("service"), str):
            row["service"] = row["service"].casefold()

    application.state.records = records
    application.state.service_values = sorted(
        {row["service"] for row in records if isinstance(row.get("service"), str)}
    )
    yield


app = FastAPI(
    title="Service Usage API",
    description="Filter service usage records by date, service, and region.",
    version="1.0.0",
    lifespan=lifespan,
)

# Allows a dashboard hosted on a different origin to call this API.
# In production, replace ["*"] with the dashboard's URL.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)


def load_records() -> list[dict[str, Any]]:
    """Read and validate the service usage data file."""
    try:
        with DATA_FILE.open(encoding="utf-8") as data_file:
            records = json.load(data_file)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=500, detail="service-usage.json was not found") from exc
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=500, detail="service-usage.json is not valid JSON") from exc

    if not isinstance(records, list):
        raise HTTPException(status_code=500, detail="Expected the JSON file to contain a list")
    return records


@app.get("/api/filters")
def get_filter_options() -> dict[str, list[str]]:
    """Return distinct values for the dashboard's date, service, and region controls."""
    records = app.state.records
    return {
        "dates": sorted({str(row["date"]) for row in records if row.get("date") is not None}),
        "services": app.state.service_values,
        "regions": sorted({str(row["region"]) for row in records if row.get("region") is not None}),
    }


@app.get("/api/usage")
def get_usage(
    date_filter: date | None = Query(default=None, alias="date", description="Exact date in YYYY-MM-DD format"),
    service: str | None = Query(default=None, min_length=1),
    region: str | None = Query(default=None, min_length=1),
) -> dict[str, Any]:
    """Return matching rows; any combination of filters can be supplied."""
    records = app.state.records
    matches = records

    if date_filter is not None:
        wanted_date = date_filter.isoformat()
        matches = [row for row in matches if row.get("date") == wanted_date]
    if service is not None:
        wanted_service = service.casefold()
        matches = [row for row in matches if row.get("service") == wanted_service]
    if region is not None:
        matches = [row for row in matches if row.get("region") == region]

    # Combine rows that describe the same date, service, and region.
    grouped: dict[tuple[str, str, str], dict[str, Any]] = {}
    for row in matches:
        key = (row["date"], row["service"], row["region"])
        aggregate = grouped.setdefault(
            key,
            {
                "date": row["date"],
                "service": row["service"],
                "region": row["region"],
                "requests": 0,
                "errors": 0,
                "cost_usd": 0.0,
                "_weighted_latency": 0.0,
                "_latency_requests": 0,
                "_latency_sum": 0.0,
                "_latency_count": 0,
            },
        )
        requests = int(row.get("requests") or 0)
        errors = int(row.get("errors") or 0)
        cost = float(row.get("cost_usd") or 0)
        aggregate["requests"] += requests
        aggregate["errors"] += errors
        aggregate["cost_usd"] += cost

        # Null latency values are absent measurements, so exclude them from
        # both the weighted sum and its request-count denominator.
        raw_latency = row.get("p95_ms")
        if raw_latency is not None:
            latency = float(raw_latency)
            aggregate["_weighted_latency"] += requests * latency
            aggregate["_latency_requests"] += requests
            aggregate["_latency_sum"] += latency
            aggregate["_latency_count"] += 1

    data = []
    for aggregate in grouped.values():
        total_requests = aggregate["requests"]
        latency_requests = aggregate["_latency_requests"]
        if latency_requests:
            latency = aggregate["_weighted_latency"] / latency_requests
        elif aggregate["_latency_count"]:
            latency = aggregate["_latency_sum"] / aggregate["_latency_count"]
        else:
            latency = None
        data.append(
            {
                "date": aggregate["date"],
                "service": aggregate["service"],
                "region": aggregate["region"],
                "requests": total_requests,
                "errors": aggregate["errors"],
                "p95_ms": round(latency, 1) if latency is not None else None,
                "cost_usd": round(aggregate["cost_usd"], 2),
            }
        )

    return {
        "count": len(data),
        "filters": {
            "date": date_filter.isoformat() if date_filter else None,
            "service": service,
            "region": region,
        },
        "data": data,
    }


# Serve the dashboard from the same origin as the API for local and Render use.
app.mount("/", StaticFiles(directory=Path(__file__).with_name("dashboard"), html=True), name="dashboard")
