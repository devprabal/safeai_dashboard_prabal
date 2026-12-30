# Service Usage Dashboard

A small Python API and static dashboard for filtering and aggregating service usage by date, service, and region.

Take home [problem](https://hiring.safeai.global/dashboard) implementation.

## Generate an offline dashboard from your own data

The [Service Health & Cost Review skill](service-health-review/SKILL.md) runs independently of the FastAPI example below. With Python 3.10+ installed, run these commands from the repository root.

```sh
python3 build_skill.py
python3 service-health-review/scripts/review.py --demo -o dist/my-demo
python3 service-health-review/scripts/review.py /path/to/usage.csv -o dist/my-review
```

Open `dashboard.html` in the output folder. Each run also writes `summary.md` and `report.json`. The demo creates an editable `example.csv`. Use a fresh output folder for each run. For a daily JSON array, substitute its path for the CSV.

### Using the ZIP

The build writes `dist/service-health-review.zip`. For a local agent, extract it into a directory called `service-health-review` within your agent's skills directory. For direct use, extract it anywhere and run the following from the folder that contains `SKILL.md`.

```sh
python3 scripts/review.py --demo -o demo
python3 scripts/review.py demo/example.csv --title "My services" -o my-services
```

Replace the example path with your export. On Windows, `py -3` can replace `python3`. Supply daily counts for `date`, `service`, `requests` and `errors`. Optional fields are `region`, `p95_ms` and `cost_usd`. Use `--map requests=calls` for different column headings. See the [input guide](service-health-review/references/input-format.md) for supported units, comparisons and data quality rules.

The ZIP contains a self-contained script with the HTML, styles, chart code and demo generator embedded at build time. There is no package installation, hosted backend or API key. Keep reports private when they contain sensitive names or measurements. A date filter changes the view, and all dates are still embedded.

### Verify the release

```sh
python3 -m unittest discover -s tests -v
python3 build_skill.py
python3 tests/browser_check.py
```

Only the last command requires developer tools (Python Playwright and Chrome). It tests the ZIP with network access disabled in the browser and regenerates the three synthetic [marketplace previews](marketplace/listing.md). The original API tests have separate instructions below.

## Folder structure

```text
.
├── app.py
├── build_skill.py
├── dashboard/
│   ├── app.js
│   ├── index.html
│   ├── styles.css
│   └── README.md
├── marketplace/
├── service-health-review/
├── tests/
├── pyproject.toml
├── render.yaml
├── run_dashboard.py
├── service-usage.json
├── service-usage_copy_for_test.json
├── test_filters.py
└── uv.lock
```

## Files

- `README.md` — Project overview, folder structure, and run commands.
- `app.py` — FastAPI service that reads, normalizes, filters, and aggregates service usage records.
- `dashboard/index.html` — Dashboard page structure and filter controls.
- `dashboard/styles.css` — Dashboard layout, colors, typography, and responsive styles.
- `dashboard/app.js` — Fetches API data, applies filters, and renders metrics and records.
- `dashboard/README.md` — Dashboard-specific startup and API connection notes.
- `pyproject.toml` — Project metadata and Python dependencies managed by uv.
- `uv.lock` — Locked dependency versions for reproducible uv environments.
- `render.yaml` — Render Blueprint for building and starting the single web service.
- `run_dashboard.py` — Starts the local API and dashboard together on port 8000.
- `service-usage.json` — Main service usage data source loaded by the API and test.
- `service-usage_copy_for_test.json` — Secondary copy of the service usage data kept in the project.
- `test_filters.py` — Calls the running API and checks its results against the source JSON, including service normalization and aggregation.

## Launch everything

From the project root, run `uv run python run_dashboard.py` to start the API and dashboard together on port 8000.

## Run the tests

With the API server running, run `uv run python test_filters.py` from the project root to verify the API responses against `service-usage.json`.

## Deploy on Render

Create a Render Blueprint for this repository; `render.yaml` builds with `uv sync --frozen` and serves the dashboard and API from one web service.
