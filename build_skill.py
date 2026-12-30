"""Build a reproducible, dependency-free Agensi ZIP from the editable skill."""
from pathlib import Path
from runpy import run_path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parent
NAME = "service-health-review"
SOURCE = ROOT / NAME
SCRIPT = "scripts/review.py"
ARCHIVE = ROOT / "dist" / f"{NAME}.zip"


def standalone():
    path = SOURCE / SCRIPT
    source = path.read_text(encoding="utf-8")
    html = run_path(str(path))["template"]()
    if "'''" in html or html.count("{{report}}") != 1:
        raise ValueError("Invalid inline template delimiter")
    start = source.index("def template():")
    end = source.index("def main():", start)
    script = source[:start] + "def template():\n    return r'''" + html + "'''\n\n\n" + source[end:]
    compile(script, SCRIPT, "exec")
    return script


def build(destination=ARCHIVE):
    files = {name: (SOURCE / name).read_text(encoding="utf-8") for name in
             ("SKILL.md", "agents/openai.yaml", "references/input-format.md")}
    files[SCRIPT] = standalone()
    destination.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(destination, "w") as archive:
        for name, content in files.items():
            item = ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            item.create_system = 3
            item.external_attr = 0o100644 << 16
            archive.writestr(item, content.encode("utf-8"), compress_type=ZIP_DEFLATED)
    return destination


if __name__ == "__main__":
    print(build())
