"""Create a portable service health report from daily CSV or JSON metrics."""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import re
import sys
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path

FIELDS = ("date", "service", "requests", "errors", "region", "p95_ms", "cost_usd")
DAY = timedelta(days=1)
LIMIT = 2**53 - 1  # Exact integer range in the browser, including microdollars.
RULES = {"extra_errors": 20, "error_points": 0.2, "latency_ms": 100,
         "latency_ratio": 1.25, "unit_ratio": 1.15}


def iso(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("expected a date in YYYY-MM-DD form")
    return date.fromisoformat(value)


def pairs(items):
    obj = {}
    for key, value in items:
        key = key.strip().casefold()
        if not key or key in obj:
            raise ValueError(f"blank or repeated column {key!r}")
        obj[key] = value
    return obj


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        if path.suffix.lower() == ".json":
            rows = json.load(stream, parse_float=Decimal, object_pairs_hook=pairs)
            if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
                raise ValueError("expected a JSON array of objects")
            yield from rows
        elif path.suffix.lower() == ".csv":
            reader = csv.reader(stream, strict=True)
            header = next(reader, [])
            pairs(zip(header, header))
            for row in reader:
                if row:
                    if len(row) != len(header):
                        raise ValueError(f"CSV line {reader.line_num} has the wrong field count")
                    yield pairs(zip(header, row))
        else:
            raise ValueError("expected a .csv or .json file")


def label(value, field):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > 160:
        raise ValueError(f"{field} must be text of 1–160 characters")
    if any(ord(c) < 32 or 0xd800 <= ord(c) <= 0xdfff for c in value.strip()):
        raise ValueError(f"invalid characters in {field}")
    return value.strip()


def number(value, field):
    if field in ("p95_ms", "cost_usd") and value in ("", None):
        return None
    try:
        n = Decimal(str(value))
    except InvalidOperation:
        raise ValueError(f"expected a number in {field}") from None
    if not n.is_finite() or n.copy_abs() > LIMIT or (field != "cost_usd" and n < 0):
        raise ValueError(f"invalid {field}")
    if field == "p95_ms":
        return float(n)
    if field == "cost_usd":
        n *= 1_000_000
    if n != n.to_integral_value() or abs(n) > LIMIT:
        raise ValueError(f"invalid precision or size in {field}")
    return int(n)


def parse(rows, mapping, duplicates):
    columns = dict(zip(FIELDS, FIELDS))
    for spec in mapping:
        key, sep, name = spec.partition("=")
        if not sep or key not in columns or not name.strip():
            raise ValueError("use --map field=source_column, e.g. --map requests=calls")
        columns[key] = name.strip().casefold()
    if len(set(columns.values())) != len(columns):
        raise ValueError("map each field to a different column")

    groups = {}
    seen = set()
    issues = defaultdict(int)
    headers = set()
    count = 0
    for count, raw in enumerate(rows, 1):
        headers.update(raw)
        values = {k: raw.get(v) for k, v in columns.items()}
        try:
            missing = [columns[k] for k in FIELDS[:4] if columns[k] not in raw]
            if missing:
                raise ValueError("missing " + ", ".join(missing) + " (check --map)")
            day = iso(values["date"]).isoformat()
            service = label(values["service"], "service").casefold()
            region = label(values["region"], "region") if values["region"] not in (None, "") else ""
            key = day, service, region
            req, err, latency, cost = [number(values[k], k) for k in
                                       ("requests", "errors", "p95_ms", "cost_usd")]
            if err > req:
                raise ValueError("errors exceed requests")
        except ValueError as exc:
            raise ValueError(f"record {count} — {exc}") from None

        signature = key + (req, err, latency, cost)
        if signature in seen:
            issues["repeats"] += 1
            if duplicates == "drop-exact":
                continue
        seen.add(signature)
        if cost is not None and cost < 0:
            issues["negative"] += 1
        if latency is None:
            issues["latency"] += 1
        if cost is None:
            issues["cost"] += 1
        if key not in groups:
            groups[key] = dict(date=day, service=service, region=region, requests=0, errors=0,
                               p95_ms=None, micros=0)
        else:
            issues["combined"] += 1
        group = groups[key]
        group["requests"] += req
        group["errors"] += err
        if latency is not None:
            group["p95_ms"] = max(group["p95_ms"] or 0, latency)
        if cost is None or group["micros"] is None:
            group["micros"] = None
        else:
            group["micros"] += cost

    if not count:
        raise ValueError("no records in this export")
    for spec in mapping:
        if columns[spec.partition("=")[0]] not in headers:
            raise ValueError(f"mapped column not found for {spec}")
    if (sum(r["requests"] for r in groups.values()) > LIMIT or
            sum(abs(r["micros"] or 0) for r in groups.values()) > LIMIT):
        raise ValueError("totals exceed the dashboard's safe numeric range")
    warnings = []
    if issues["repeats"]:
        action = "excluded" if duplicates == "drop-exact" else "included in totals"
        warnings.append(f'{issues["repeats"]} identical repeat(s) after normalization, {action}.')
    if issues["combined"]:
        warnings.append(f'{issues["combined"]} extra row(s) combined by day, service and region.')
    if issues["negative"]:
        warnings.append(f'{issues["negative"]} negative cost(s) included. Check for credits or corrections.')
    if issues["latency"]:
        warnings.append(f'{issues["latency"]} missing latency reading(s) excluded from peaks.')
    if issues["cost"]:
        warnings.append(f'{issues["cost"]} missing cost(s). Incomplete spend totals are unavailable.')
    return list(groups.values()), dict(input_rows=count, grouped_rows=len(groups), warnings=warnings,
                                      duplicate_policy=duplicates)


def metrics(rows):
    requests = sum(r["requests"] for r in rows)
    errors = sum(r["errors"] for r in rows)
    spend = None
    if rows and all(r["micros"] is not None for r in rows):
        spend = sum(r["micros"] for r in rows) / 1_000_000
    return dict(requests=requests if rows else None, errors=errors if rows else None,
                error_rate_pct=100 * errors / requests if requests else None,
                peak_p95_ms=max((r["p95_ms"] for r in rows if r["p95_ms"] is not None), default=None),
                cost_usd=spend, usd_per_1k=1000 * spend / requests if requests and spend is not None else None)


def compare(rows, window):
    current = [r for r in rows if window["start"] <= r["date"] <= window["end"]]
    previous = [r for r in rows if window["previous_start"] <= r["date"] < window["start"]]
    series = {(r["service"], r["region"]) for r in current + previous}
    expected = window["days"] * len(series)
    ready = expected > 0 and len(current) == len(previous) == expected
    now, before = metrics(current), metrics(previous)
    flags = []
    delta = {}
    for key, value in now.items():
        old = before[key]
        delta[key] = value - old if ready and value is not None and old is not None else None
    if ready:
        if (delta["error_rate_pct"] is not None and round(delta["error_rate_pct"], 12) >= RULES["error_points"]
                and delta["errors"] >= RULES["extra_errors"]):
            flags.append("Error rate")
        if (delta["peak_p95_ms"] is not None and delta["peak_p95_ms"] >= RULES["latency_ms"]
                and now["peak_p95_ms"] >= before["peak_p95_ms"] * RULES["latency_ratio"]):
            flags.append("Peak p95")
        if (delta["usd_per_1k"] is not None and before["usd_per_1k"] > 0
                and now["usd_per_1k"] >= before["usd_per_1k"] * RULES["unit_ratio"]):
            flags.append("Unit cost")
    return dict(current=now, previous=before, delta=delta, comparable=ready, flags=flags,
                missing_current=expected-len(current), missing_previous=expected-len(previous))


def report(rows, quality, args):
    if args.service:
        rows = [r for r in rows if r["service"] == args.service.strip().casefold()]
    if args.region:
        rows = [r for r in rows if r["region"] == args.region]
    if not rows:
        raise ValueError("no data for that service or region")
    rows.sort(key=lambda r: (r["date"], r["service"], r["region"]))
    first, last = iso(rows[0]["date"]), iso(rows[-1]["date"])
    end = iso(args.end) if args.end else last
    start = iso(args.start) if args.start else max(first, end - 6 * DAY)
    if not first <= start <= end <= last:
        raise ValueError(f"choose an ordered range inside {first} to {last}")
    days = (end - start).days + 1
    window = dict(start=str(start), end=str(end), days=days,
                  previous_start=str(start - days * DAY), previous_end=str(start - DAY))
    total = compare(rows, window)
    if total["current"]["requests"] is None:
        raise ValueError("no data for the selected dates")
    by_service, by_region = defaultdict(list), defaultdict(list)
    for r in rows:
        if window["previous_start"] <= r["date"] <= window["end"]:
            by_service[r["service"]].append(r)
            by_region[r["service"], r["region"]].append(r)
    services = [dict(service=s, **compare(group, window)) for s, group in by_service.items()]
    regions = [dict(service=s, region=z, **compare(group, window))
               for (s, z), group in by_region.items() if z]
    services.sort(key=lambda x: (-bool(x["flags"]), -(x["delta"]["errors"] or 0), x["service"]))
    return dict(title=label(args.title, "title"), demo=args.demo, period=window, overall=total,
                services=services, service_regions=regions, quality=quality, rules=RULES, rows=rows)


def markdown(value):
    text = value.replace("<", "&lt;").replace(">", "&gt;")
    return re.sub(r"([\\`*_\[\]])", r"\\\1", text)


def summary(data):
    w = data["period"]
    overview = data["overall"]
    lines = ["# " + markdown(data["title"]), "", f'{w["start"]} to {w["end"]} compared with '
             f'{w["previous_start"]} to {w["previous_end"]}.', ""]
    lines.append(f'{overview["current"]["requests"]:,} requests and '
                 f'{overview["current"]["errors"]:,} errors in the selected period.')
    now = overview["current"]
    if now["cost_usd"] is not None:
        lines.append(f'Total spend was USD {now["cost_usd"]:,.2f}.')
    if not overview["comparable"]:
        lines.append("Coverage is incomplete. Overall changes are withheld.")
    lines += ["", "## Services to check", ""]
    count = 0
    regions = defaultdict(list)
    for r in data["service_regions"]:
        if (r["delta"]["errors"] or 0) > 0:
            regions[r["service"]].append(r)
    for service in data["services"]:
        if not service["flags"]:
            continue
        count += 1
        old, new = service["previous"], service["current"]
        evidence = []
        if "Error rate" in service["flags"]:
            evidence.append(f'error rate {old["error_rate_pct"]:.2f}% → {new["error_rate_pct"]:.2f}% '
                            f'({service["delta"]["errors"]:+,} errors)')
        if "Peak p95" in service["flags"]:
            evidence.append(f'peak reported p95 {old["peak_p95_ms"]:g} → {new["peak_p95_ms"]:g} ms')
        if "Unit cost" in service["flags"]:
            evidence.append(f'USD per 1,000 requests {old["usd_per_1k"]:.4g} → {new["usd_per_1k"]:.4g}')
        line = f'- {markdown(service["service"])} — ' + ", ".join(evidence) + "."
        if "Error rate" in service["flags"] and regions[service["service"]]:
            top = max(regions[service["service"]], key=lambda r: r["delta"]["errors"])
            line += f' Check {markdown(top["region"])} first ({top["delta"]["errors"]:+,} errors).'
        lines.append(line)
    if not count:
        lines.append("No comparable service crossed the review thresholds.")
    else:
        lines += ["", "Check affected regions and dates against deployment, dependency and billing records."]
    if data["quality"]["warnings"]:
        lines += ["", "## Source checks", ""] + ["- " + v for v in data["quality"]["warnings"]]
    return "\n".join(lines) + "\n"


def demo():
    """Synthetic daily traffic, with two regressions in the final week."""
    for i in range(28):
        for j, (service, volume, rate, p95, price) in enumerate([
            ("gateway", 225000, .0012, 116, .24), ("checkout", 126000, .005, 286, .84),
            ("catalog", 88000, .002, 153, .34), ("identity", 61000, .001, 82, .30),
            ("delivery", 24500, .004, 336, 1.11), ("notifications", 46000, .002, 104, .18),
        ]):
            for k, (region, share) in enumerate([("us-east-1", .48), ("eu-west-1", .33), ("ap-south-1", .19)]):
                wave = math.sin(i * 1.24 + k + j) * .06
                traffic = [1, 1.12, 1.05, 1.14, 1.1, .81, .79][i % 7]
                n = round(volume * share * (traffic + wave + i * .006))
                incident = [0, .007, .021, .015, .024, .041, .035][i % 7] if i >= 21 and j == 1 else 0
                extra = incident * (1.65 if k == 0 else .4)
                unit = price * (1 + wave + (.36 if j == 4 and i >= 21 else 0))
                yield dict(date=str(date(2026, 9, 7) + i * DAY), service=service, region=region,
                           requests=n, errors=round(n * (rate * (1 + wave * 4) + extra)),
                           p95_ms=round(p95 * (1 + wave * 2) + 12800 * extra),
                           cost_usd=round(n * unit / 1000, 2))


def template():
    # The ZIP builder replaces this development loader with a string literal.
    ui = Path(__file__).resolve().parents[1] / "ui"
    page = (ui / "dashboard.html").read_text(encoding="utf-8")
    for name in ("style.css", "dashboard.js"):
        page = page.replace("{{" + name + "}}", (ui / name).read_text(encoding="utf-8"))
    return page


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", type=Path, help="daily metrics CSV or JSON array")
    parser.add_argument("--demo", action="store_true", help="use built-in synthetic metrics")
    parser.add_argument("--output", "-o", type=Path, default=Path("service-review"),
                        help="new or empty directory (default service-review)")
    parser.add_argument("--title", default="Service health & cost")
    parser.add_argument("--start", help="first selected day, YYYY-MM-DD (defaults to last seven days)")
    parser.add_argument("--end", help="last selected day, YYYY-MM-DD (defaults to latest in file)")
    parser.add_argument("--service", help="include only this service, ignoring case")
    parser.add_argument("--region", help="include only this region, exact match")
    parser.add_argument("--map", action="append", default=[], metavar="FIELD=COLUMN",
                        help="map a source column, e.g. --map requests=calls")
    parser.add_argument("--duplicates", choices=("keep", "drop-exact"), default="keep")
    args = parser.parse_args()
    if bool(args.file) == args.demo:
        parser.error("provide one CSV or JSON file, or select --demo")
    try:
        rows, quality = parse(demo() if args.demo else read_rows(args.file), args.map, args.duplicates)
        data = report(rows, quality, args)
        payload = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        page = template().replace("{{report}}", payload.replace("<", "\\u003c"))
        out = args.output.resolve()
        if out.exists() and (not out.is_dir() or any(out.iterdir())):
            raise ValueError(f"{out} is not an empty directory. Choose a new --output path")
        out.mkdir(parents=True, exist_ok=True)
        files = {"dashboard.html": page, "report.json": payload + "\n", "summary.md": summary(data)}
        if args.demo:
            stream = io.StringIO()
            writer = csv.DictWriter(stream, fieldnames=FIELDS, lineterminator="\n")
            writer.writeheader()
            writer.writerows(demo())
            files["example.csv"] = stream.getvalue()
        for name, content in files.items():
            with (out / name).open("x", encoding="utf-8", newline="") as handle:
                handle.write(content)
        print(out / "dashboard.html")
        print(files["summary.md"])
    except (OSError, ValueError, csv.Error, OverflowError, InvalidOperation) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
