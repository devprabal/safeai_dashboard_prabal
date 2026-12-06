"""Launch the local API and dashboard with `uv run python run_dashboard.py`."""

from __future__ import annotations

import os
import subprocess
import sys
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
HOST = "127.0.0.1"
PORT = int(os.environ.get("PORT", "8000"))
URL = f"http://{HOST}:{PORT}"


def main() -> int:
    print(f"Dashboard: {URL}", flush=True)
    print(f"API docs:  {URL}/docs", flush=True)
    print("Press Ctrl+C to stop the server.", flush=True)

    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app:app",
            "--host",
            HOST,
            "--port",
            str(PORT),
        ],
        cwd=ROOT,
    )
    try:
        time.sleep(1)
        if server.poll() is not None:
            return server.returncode or 1
        webbrowser.open(URL)
        return server.wait()
    except KeyboardInterrupt:
        print("\nStopping dashboard server…", flush=True)
        server.terminate()
        try:
            return server.wait(timeout=5)
        except subprocess.TimeoutExpired:
            server.kill()
            return server.wait()
    finally:
        if server.poll() is None:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


if __name__ == "__main__":
    raise SystemExit(main())
