# Service usage dashboard

The dashboard is served by the FastAPI application, so it uses the same origin as the API.

## Run locally

From the project root, run:

```bash
uv run python run_dashboard.py
```

Open `http://127.0.0.1:8000`; API docs are at `http://127.0.0.1:8000/docs`.

## Deploy on Render

The root `render.yaml` configures one Python web service. Create a Render Blueprint from this repository; Render will install dependencies with uv, start Uvicorn on its assigned `$PORT`, and check `/api/filters` for health.
