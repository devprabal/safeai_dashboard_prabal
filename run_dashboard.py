"""Run the API and dashboard together with `uv run python run_dashboard.py`."""

from __future__ import annotations

import subprocess
import sys
import time
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
API_URL = "http://127.0.0.1:8000"
DASHBOARD_URL = "http://127.0.0.1:5173"


def stop_process(process: subprocess.Popen[bytes]) -> None:
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def main() -> int:
    processes: list[subprocess.Popen[bytes]] = []
    try:
        api = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app:app",
                "--host",
                "127.0.0.1",
                "--port",
                "8000",
            ],
            cwd=ROOT,
        )
        processes.append(api)

        website = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "http.server",
                "5173",
                "--bind",
                "127.0.0.1",
                "--directory",
                str(ROOT / "dashboard"),
            ],
            cwd=ROOT,
        )
        processes.append(website)

        print(f"API:       {API_URL}", flush=True)
        print(f"API docs:  {API_URL}/docs", flush=True)
        print(f"Dashboard: {DASHBOARD_URL}", flush=True)
        print("Press Ctrl+C to stop both servers.", flush=True)

        time.sleep(1)
        for process in processes:
            if process.poll() is not None:
                return process.returncode or 1

        webbrowser.open(DASHBOARD_URL)

        while True:
            for process in processes:
                return_code = process.poll()
                if return_code is not None:
                    return return_code
            time.sleep(0.25)
    except KeyboardInterrupt:
        print("\nStopping API and dashboard servers…", flush=True)
        return 0
    finally:
        for process in reversed(processes):
            stop_process(process)


if __name__ == "__main__":
    raise SystemExit(main())
