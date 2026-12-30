# Daily metrics

Provide a UTF-8 CSV with headers and comma separators, or a JSON array of objects. Each record is a daily service total in one reporting timezone. Use one reporting timezone throughout. Prefer one row per date, service and region. Convert cumulative counters and percentages to daily counts before using this skill.

```csv
date,service,region,requests,errors,p95_ms,cost_usd
2026-09-01,checkout,us-east-1,10000,33,240,8.45
2026-09-02,checkout,us-east-1,10300,72,348,9.12
```

```json
[
  {"date":"2026-09-01","service":"checkout","requests":10000,"errors":33},
  {"date":"2026-09-02","service":"checkout","requests":10300,"errors":72}
]
```

| Canonical column | Meaning |
| --- | --- |
| date | Required calendar day in YYYY-MM-DD format |
| service | Required name, trimmed and case-folded. Different capitalization is merged |
| requests | Required nonnegative whole count of requests |
| errors | Required whole count of failed requests, from zero through requests |
| region | Optional case-sensitive label, up to 160 characters like service. Blank regions are grouped together |
| p95_ms | Optional nonnegative reported 95th percentile latency in milliseconds |
| cost_usd | Optional USD charge with at most six decimal places. Confirm negative corrections |

Column names ignore surrounding spaces and capitalization. Pass `--map date=day --map service=app --map requests=hits --map errors=failed --map p95_ms=latency --map cost_usd=spend` to adapt alternate headings. Quote the entire mapping when a name has spaces, e.g. `--map "requests=Total calls"`. Unknown extra columns are ignored. Blank or null optional measurements are missing. Omit unavailable optional columns. Do not map average latency to p95, seconds to milliseconds or a non-USD amount to USD.

## Counting and comparisons

- Add requests, errors and costs across rows with the same normalized key. Identical repeats are kept and flagged unless `--duplicates drop-exact` is chosen. Matching uses all seven supported fields after normalization. Distinct contributions to the same key still add together.
- Error rate is total errors divided by total requests, expressed as a percentage. Its difference is in percentage points. Cost per 1,000 requests is 1,000 times total USD divided by total requests. Zero denominators have no rate. Missing cost makes spend and unit cost unavailable for that group. The peak is the highest reported p95, excluding missing readings. It cannot establish a combined percentile.
- Comparisons use adjacent calendar windows of equal length and the same filters. Each observed service and region pair must have a record every day in both windows for that comparison. A missing day suppresses changes for its group. A service with full coverage can still be compared independently. For a file with fewer than 14 days, use explicit dates for a shorter comparison, e.g. `--start 2026-09-02 --end 2026-09-02` on the example above.
- Review flags are fixed heuristics. Error rate must rise by at least 0.2 percentage points with at least 20 more errors. Peak p95 must rise at least 25% and 100 ms. Unit cost must rise at least 15% above a positive base. Each condition can trigger independently. Partial measurements can bias peak comparisons.
- `report.json` contains the initial comparison, service breakdowns, quality notes about the whole input, thresholds and grouped daily rows. Row `micros` are millionths of a USD. Summary `cost_usd` and `usd_per_1k` are USD. Deltas are absolute differences. Unavailable values are null. Filtering the HTML does not rewrite the other files. CSV export uses `peak_reported_p95_ms` to distinguish a maximum from a raw percentile. To reuse it, pass `--map p95_ms=peak_reported_p95_ms`. Spreadsheet formula-like names are prefixed with an apostrophe in exported CSV.
- The file is processed in memory. This is a snapshot of daily summaries. Use a new output directory for each refresh. No live monitoring, raw log ingestion, bill reconciliation or automated remediation is performed.
