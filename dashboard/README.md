# Service usage dashboard

The dashboard is a static page that reads filter options and usage records from the FastAPI service at `http://127.0.0.1:8000`.

## Run it

Start the Python API in one terminal from the project root:

```bash
uv run uvicorn app:app --reload --port 8000
```

Serve the dashboard in another terminal from the project root:

```bash
python3 -m http.server 5173 --directory dashboard
```

Open [http://127.0.0.1:5173](http://127.0.0.1:5173). The API must allow the dashboard origin through CORS; the current FastAPI app allows cross-origin GET requests.

To use a different API URL, change `API_BASE` near the top of `app.js`.


## test case

`uv run python test_filters.py`
