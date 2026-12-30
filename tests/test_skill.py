"""Black-box tests against the ZIP, including running without site-packages."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile

import build_skill


def record(day, **fields):
    return dict({"date": f"2026-03-{day:02}", "service": "api", "region": "east",
                 "requests": 1000, "errors": 2, "cost_usd": 0.1, "p95_ms": 250}, **fields)


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.archive = build_skill.build(self.root / "review.zip")
        self.script = self.root / "temporary file.py"
        with ZipFile(self.archive) as z:
            self.script.write_bytes(z.read("scripts/review.py"))

    def cli(self, *args, ok=True):
        proc = subprocess.run([sys.executable, "-I", "-S", str(self.script), *map(str, args)],
                              capture_output=True, cwd=self.root, text=True, timeout=12)
        self.assertEqual(proc.returncode, 0 if ok else 2, proc.stderr)
        return proc

    def run_json(self, rows, *args, folder="output"):
        path = self.root / "daily data.json"
        path.write_text(json.dumps(rows), encoding="utf-8")
        self.cli(path, "-o", folder, *args)
        return json.loads((self.root / folder / "report.json").read_text(encoding="utf-8"))

    def test_package_contents_and_reproducible_bytes(self):
        with ZipFile(self.archive) as z:
            self.assertIsNone(z.testzip())
            self.assertEqual(set(z.namelist()), {"SKILL.md", "agents/openai.yaml",
                              "references/input-format.md", "scripts/review.py"})
            self.assertTrue(z.read("SKILL.md").startswith(b"---\nname: service-health-review\n"))
        second = build_skill.build(self.root / "another.zip")
        self.assertEqual(self.archive.read_bytes(), second.read_bytes())

    def test_demo_round_trip_isolated(self):
        self.cli("--demo")
        demo = self.root / "service-review"
        files = {"dashboard.html", "summary.md", "report.json", "example.csv"}
        self.assertEqual({x.name for x in demo.iterdir()}, files)
        result = json.loads((demo / "report.json").read_text())
        self.assertEqual([s["service"] for s in result["services"] if s["flags"]],
                         ["checkout", "delivery"])
        self.cli(demo / "example.csv", "-o", "csv-report")
        csv_report = json.loads((self.root / "csv-report/report.json").read_text())
        self.assertEqual(result["overall"], csv_report["overall"])
        page = (demo / "dashboard.html").read_text()
        self.assertNotIn("{{", page)
        self.assertNotIn("https://", page)
        self.assertNotIn("fetch(", page)

    def test_csv_bom_mapping_and_custom_range(self):
        with (self.root / "own.csv").open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["DATE", "App", "Total calls", "failures", "zone", "ignored"])
            writer.writerows([["2026-01-01", "API", 20, 1, "UK", "keep-private"],
                              ["2026-01-02", "api", 70, 2, "UK", "keep-private"]])
        self.cli("own.csv", "--map", "requests=Total calls", "--map", "service=app", "--map",
                 "errors=failures", "--map", "region=zone", "--service", "Api", "--region", "UK",
                 "--start", "2026-01-02", "--title", "My weekly report")
        out = self.root / "service-review"
        self.assertNotIn("keep-private", (out / "dashboard.html").read_text())
        result = json.loads((out / "report.json").read_text())
        self.assertEqual(result["title"], "My weekly report")
        self.assertEqual(result["overall"]["delta"]["requests"], 50)
        self.assertIsNone(result["overall"]["current"]["cost_usd"])

    def test_ratio_of_sums_and_exact_cost(self):
        result = self.run_json([record(1, requests=0, errors=0, p95_ms=None),
                                record(1, service="API", requests=900, errors=9, p95_ms=40),
                                record(1, requests=100, errors=11, p95_ms=91)])
        metrics = result["overall"]["current"]
        self.assertEqual(metrics["peak_p95_ms"], 91)
        self.assertEqual(metrics["error_rate_pct"], 2)
        self.assertEqual(metrics["cost_usd"], .3)
        self.assertEqual(metrics["usd_per_1k"], .3)
        self.assertEqual(len(result["rows"]), 1)

    def test_repeat_and_negative_correction(self):
        rows = [record(1), record(1), record(1, cost_usd=-.025)]
        kept = self.run_json(rows)
        dropped = self.run_json(rows, "--duplicates", "drop-exact", folder="dedup")
        self.assertEqual(kept["overall"]["current"]["requests"], 3000)
        self.assertEqual(dropped["overall"]["current"]["cost_usd"], .075)
        self.assertTrue(any("negative" in w for w in kept["quality"]["warnings"]))

    def test_missing_data_and_zero_traffic(self):
        result = self.run_json([record(1, requests=0, errors=0, p95_ms=None, cost_usd=None)])
        for field in ("error_rate_pct", "cost_usd", "usd_per_1k", "peak_p95_ms"):
            self.assertIsNone(result["overall"]["current"][field])
        self.assertFalse(result["overall"]["comparable"])
        self.assertFalse(result["overall"]["flags"])

    def test_gaps_suppress_only_affected_changes(self):
        rows = [record(i, errors=27 if i>7 else 2) for i in range(1,15)]
        rows += [record(i, service="worker") for i in range(2,15)]
        data = self.run_json(rows)
        self.assertFalse(data["overall"]["comparable"])
        self.assertEqual(data["overall"]["missing_previous"], 1)
        self.assertEqual(data["services"][0]["flags"], ["Error rate"])
        self.assertIsNone(data["services"][1]["delta"]["errors"])

    def test_sample_regression(self):
        self.cli(build_skill.ROOT / "service-usage.json")
        report = json.loads((self.root / "service-review/report.json").read_text())
        self.assertEqual(report["quality"]["grouped_rows"], 239)
        self.assertEqual(report["services"][0]["service"], "search")
        self.assertEqual(report["services"][0]["delta"]["errors"], 28661)
        self.assertEqual(report["services"][0]["current"]["peak_p95_ms"], 1389)
        self.assertAlmostEqual(report["services"][0]["current"]["error_rate_pct"], 2.6950828)

    def test_threshold_at_exactly_twenty_extra_failures_and_point_two_points(self):
        rows = [record(1, requests=10000, errors=10), record(2, requests=10000, errors=30)]
        data = self.run_json(rows, "--start", "2026-03-02")
        self.assertEqual(data["overall"]["flags"], ["Error rate"])
        self.assertEqual(data["service_regions"][0]["delta"]["errors"], 20)

    def test_editable_and_bundled_outputs_match(self):
        self.cli("--demo", "-o", "packed")
        subprocess.run([sys.executable, "-I", "-S", build_skill.SOURCE / build_skill.SCRIPT,
                        "--demo", "-o", "source"], cwd=self.root, check=True, capture_output=True)
        for file in (self.root / "source").iterdir():
            self.assertEqual(file.read_bytes(), (self.root / "packed" / file.name).read_bytes())

    def test_html_labels_and_scope(self):
        label = '</script><img src=x onerror=alert(1)>'
        result = self.run_json([record(1, service=label), record(2, region="out-of-scope")],
                               "--title", label, "--region", "east")
        self.assertEqual(len(result["rows"]), 1)
        html = (self.root / "output/dashboard.html").read_text()
        self.assertNotIn(label, html)
        self.assertNotIn("out-of-scope", html)
        self.assertIn(r"\u003c/script>", html)
        self.assertNotIn(label, (self.root / "output/summary.md").read_text())

    def test_invalid_records_fail_before_writing(self):
        path = self.root / "rows.json"
        for fields in ({"requests":1.8},{"p95_ms":-4},{"errors":1200},{"requests":None},
                       {"service":"  "},{"errors":True},{"date":"2026-02-29"},{"cost_usd":"NaN"},
                       {"cost_usd":"0.0000001"},{"p95_ms":float("inf")}):
            with self.subTest(fields=fields):
                path.write_text(json.dumps([record(1, **fields)]))
                self.assertIn("record 1", self.cli(path, ok=False).stderr)
                self.assertFalse((self.root / "service-review").exists())

    def test_bad_files_and_bounds(self):
        for name, value in (("x.csv","date,date\n"),("x.json","{}"),("x.json","[]"),
                            ("x.csv","service,date\n1\n"),("x.json",'[{"date":3,"date":1}]'),
                            ("x.csv","date,requests\n2026-10-01,5\n")):
            (self.root / name).write_text(value)
            self.cli(name, ok=False)
        self.cli("--demo", "--map", "cost_usd=missing", ok=False)
        self.cli("--demo", "--start", "2026-11-01", ok=False)
        self.cli("--demo", "--service", "missing", ok=False)

    def test_refuses_to_replace_files(self):
        self.cli("--demo", "-o", "kept")
        path = self.root / "kept/summary.md"
        path.write_text("user content")
        self.cli("--demo", "-o", "kept", ok=False)
        self.assertEqual(path.read_text(), "user content")


if __name__ == "__main__":
    unittest.main()
