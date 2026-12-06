"""Fetch live API responses and compare them with a separate read of the source JSON.

Start the server first in one terminal:
    uv run uvicorn app:app --reload

Then run these checks in another terminal:
    uv run python test_filters.py

Set SERVICE_USAGE_API_URL if the server is not at http://127.0.0.1:8000.
"""

from __future__ import annotations

import json
import os
import unittest
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
DATA_FILE = ROOT / "service-usage.json"
EXAMPLE_DATE = "2026-10-22"
BASE_URL = os.environ.get("SERVICE_USAGE_API_URL", "http://127.0.0.1:8000").rstrip("/")


def fetch_json(url: str) -> dict:
    with urlopen(url, timeout=10) as response:
        return json.loads(response.read().decode("utf-8"))


def aggregate_source_rows(rows: list[dict]) -> list[dict]:
    """Build expected grouped records from the independently loaded JSON data."""
    groups: dict[tuple[str, str, str], dict] = {}
    for row in rows:
        service = row["service"].casefold()
        key = (row["date"], service, row["region"])
        group = groups.setdefault(key, {
            "date": row["date"],
            "service": service,
            "region": row["region"],
            "requests": 0,
            "errors": 0,
            "cost_usd": 0.0,
            "weighted_latency": 0.0,
            "latency_requests": 0,
            "latency_sum": 0.0,
            "latency_count": 0,
        })
        requests = int(row.get("requests") or 0)
        group["requests"] += requests
        group["errors"] += int(row.get("errors") or 0)
        group["cost_usd"] += float(row.get("cost_usd") or 0)
        if row.get("p95_ms") is not None:
            latency = float(row["p95_ms"])
            group["weighted_latency"] += requests * latency
            group["latency_requests"] += requests
            group["latency_sum"] += latency
            group["latency_count"] += 1

    result = []
    for group in groups.values():
        if group["latency_requests"]:
            p95_ms = group["weighted_latency"] / group["latency_requests"]
        elif group["latency_count"]:
            p95_ms = group["latency_sum"] / group["latency_count"]
        else:
            p95_ms = None
        result.append({
            "date": group["date"],
            "service": group["service"],
            "region": group["region"],
            "requests": group["requests"],
            "errors": group["errors"],
            "p95_ms": round(p95_ms, 1) if p95_ms is not None else None,
            "cost_usd": round(group["cost_usd"], 2),
        })
    return result


class LiveServerFilterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        # Load expected data independently in the test process.
        with DATA_FILE.open(encoding="utf-8") as source:
            cls.source_records = json.load(source)

    def get_usage(self, **filters: str) -> dict:
        query = urlencode(filters)
        return fetch_json(f"{BASE_URL}/api/usage?{query}")

    def test_date_2026_10_22_matches_all_file_records(self) -> None:
        source_rows = [row for row in self.source_records if row["date"] == EXAMPLE_DATE]
        expected = aggregate_source_rows(source_rows)
        actual = self.get_usage(date=EXAMPLE_DATE)

        self.assertTrue(source_rows, f"No source records found for {EXAMPLE_DATE}")
        self.assertEqual(actual["count"], len(expected))
        self.assertEqual(actual["data"], expected)

    def test_service_filter_matches_file_case_insensitively(self) -> None:
        source_rows = [row for row in self.source_records if row["service"].casefold() == "payments-api"]
        expected = aggregate_source_rows(source_rows)
        for service in ("Payments-API", "payments-api"):
            with self.subTest(service=service):
                actual = self.get_usage(service=service)
                self.assertEqual(actual["data"], expected)

    def test_october_19_payments_api_rows_are_casefolded_and_combined(self) -> None:
        # These are the two original source rows for this date/service/region.
        source_rows = [
            {
                "date": "2026-10-19",
                "service": "payments-api",
                "region": "ap-south-1",
                "requests": 95398,
                "errors": 445,
                "p95_ms": 183,
                "cost_usd": 96.98,
            },
            {
                "date": "2026-10-19",
                "service": "Payments-API",
                "region": "ap-south-1",
                "requests": 588035,
                "errors": 737,
                "p95_ms": 46,
                "cost_usd": 147.03,
            },
        ]
        total_requests = sum(row["requests"] for row in source_rows)
        expected = {
            "date": "2026-10-19",
            "service": "payments-api",
            "region": "ap-south-1",
            "requests": total_requests,
            "errors": sum(row["errors"] for row in source_rows),
            "p95_ms": round(
                sum(row["requests"] * row["p95_ms"] for row in source_rows) / total_requests,
                1,
            ),
            "cost_usd": round(sum(row["cost_usd"] for row in source_rows), 2),
        }

        actual = self.get_usage(
            date="2026-10-19",
            service="payments-api",
            region="ap-south-1",
        )

        self.assertEqual(actual["count"], 1)
        self.assertEqual(actual["data"], [expected])

    def test_region_filter_matches_file(self) -> None:
        region = self.source_records[0]["region"]
        source_rows = [row for row in self.source_records if row["region"] == region]
        expected = aggregate_source_rows(source_rows)
        actual = self.get_usage(region=region)
        self.assertEqual(actual["data"], expected)

    def test_combined_filters_match_file(self) -> None:
        service = "Payments-API"
        region = self.source_records[0]["region"]
        source_rows = [
            row for row in self.source_records
            if row["date"] == EXAMPLE_DATE
            and row["service"].casefold() == service.casefold()
            and row["region"] == region
        ]
        expected = aggregate_source_rows(source_rows)
        actual = self.get_usage(date=EXAMPLE_DATE, service=service, region=region)
        self.assertEqual(actual["data"], expected)

    def test_filter_options_match_file(self) -> None:
        actual = fetch_json(f"{BASE_URL}/api/filters")
        self.assertEqual(actual["dates"], sorted({row["date"] for row in self.source_records}))
        self.assertEqual(actual["services"], sorted({row["service"].casefold() for row in self.source_records}))
        self.assertEqual(actual["regions"], sorted({row["region"] for row in self.source_records}))


if __name__ == "__main__":
    unittest.main(verbosity=2)
