"""Optional release test. Run with Playwright and a locally installed Chrome."""
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from zipfile import ZipFile

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
ART = ROOT / "marketplace"


def verify(tmp, browser):
    with ZipFile(ROOT / "dist/service-health-review.zip") as archive:
        script = tmp / "independent.py"
        script.write_bytes(archive.read("scripts/review.py"))
    def run(*args):
        subprocess.run([sys.executable, "-I", "-S", script, *args], cwd=tmp, check=True,
                       stdout=subprocess.DEVNULL)
    run("--demo", "-o", "demo")
    run(ROOT / "service-usage.json", "-o", "sample")
    weird = [{"date":"2026-01-02", "service":"=x</script><img src=x>", "region":"@north",
              "requests":47, "errors":3}]
    (tmp / "weird.json").write_text(json.dumps(weird))
    run("weird.json", "-o", "weird")
    page = browser.new_page(viewport={"width":1440,"height":1120}, offline=True)
    page.set_default_timeout(4000)
    errors, external = [], []
    page.on("pageerror", lambda err: errors.append(str(err)))
    page.on("request", lambda req: None if req.url.startswith(("file:", "blob:")) else external.append(req.url))

    def load(folder):
        page.goto((tmp / folder / "dashboard.html").as_uri())
        page.wait_for_selector("#plot svg")
        assert not errors, errors

    def download():
        with page.expect_download() as event:
            page.click("#export")
        with event.value.path().open(encoding="utf-8", newline="") as f:
            return list(csv.DictReader(f))

    load("demo")
    assert page.locator("#body tr").count() == 6
    assert page.locator("#flag-count").inner_text() == "2 flagged"
    assert page.locator(".kpi[data-key=rate] strong").inner_text()=="0.67%"
    assert page.locator(".kpi[data-key=cost] strong").inner_text()=="$2,034.75"
    assert page.locator("#body tr:first-child td:nth-child(3)").inner_text()=="24,851"
    page.screenshot(path=ART / "overview.png", full_page=True)
    page.locator("#plot").hover()
    assert "Oct" in page.inner_text("#tip") or "Sep" in page.inner_text("#tip")
    page.locator(".finding").first.click()
    assert page.input_value("#service")=="checkout"
    assert page.locator("#body tr").count()==3
    page.click(".kpi[data-key=peak]")
    page.mouse.move(0,0)
    assert "p95" in page.inner_text("#chart-name")
    page.screenshot(path=ART / "regions.png", full_page=True)
    page.select_option("#region", "us-east-1")
    rows = download()
    assert len(rows)==7
    assert {r["service"] for r in rows}=={"checkout"}
    assert {r["region"] for r in rows}=={"us-east-1"}
    page.click("#range summary")
    page.fill("#from","2026-09-13")
    page.fill("#to","2026-09-11")
    page.click("#apply")
    assert "in order" in page.inner_text("#invalid")
    page.fill("#to","2026-09-19")
    page.click("#apply")
    assert download()[0]["date"]=="2026-09-13"
    page.click("#reset")
    page.click("[data-group=date]")
    page.click("#range summary")
    page.click("[data-days='0']")
    assert page.locator("#body tr").count()==12
    page.click("#next")
    assert "2 / 3" in page.inner_text("#pages")
    page.click("#prev")
    page.click("#head button")
    assert "2026-10-04" in page.inner_text("#body tr:first-child")
    page.click("#reset")
    for width in (1024, 768, 390, 360):
        page.set_viewport_size({"width":width,"height":850})
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"), width
        assert page.evaluate("Array.from(document.querySelectorAll('.kpi')).every(b=>b.scrollWidth<=b.clientWidth+1)")
        if width==390:
            page.mouse.move(0,0)
            page.screenshot(path=ART / "mobile.png", full_page=True)
    page.click("#range summary")
    page.click("[data-days='14']")
    assert len(download())==252
    page.set_viewport_size({"width":1280,"height":900})
    load("sample")
    assert "No comparison" in page.inner_text("#cards")
    assert "search" in page.locator(".finding").first.inner_text()
    page.select_option("#service","search")
    assert "2.70%" in page.inner_text("#cards")
    page.select_option("#region","us-east-1")
    assert page.locator("#export").is_disabled()
    page.click("#reset")
    load("weird")
    assert page.locator("img").count()==0
    assert "=x</script>" in page.inner_text("#body")
    assert "—" in page.inner_text(".kpi[data-key=peak]")
    page.click(".kpi[data-key=peak]")
    page.hover("#plot")
    assert "No readings" in page.inner_text("#plot")
    row = download()[0]
    assert row["service"].startswith("'=") and row["region"].startswith("'@")
    assert not errors, errors
    assert not external, external
    print("Chrome offline checks passed. Three marketplace previews saved.")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory, sync_playwright() as pw:
        chrome = pw.chromium.launch(channel="chrome")
        try:
            verify(Path(directory), chrome)
        finally:
            chrome.close()
