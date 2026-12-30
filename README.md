# Service Usage Dashboard

Safeai's "Take home [problem](https://hiring.safeai.global/dashboard)" implementation.

**If you are looking to use it as a skill in your ai agents (Claude Code, Cursor, opencode, Codex) see the branch**: [specialized_dashboard](https://github.com/devprabal/safeai_dashboard_prabal/tree/specialized_dashboard).
      
A small Python API and static dashboard for filtering and aggregating service usage by date, service, and region.

>fully vibe coded with codex luna 6 medium

## Folder structure

```text
.
├── app.py
├── dashboard/
│   ├── app.js
│   ├── index.html
│   ├── styles.css
│   └── README.md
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
