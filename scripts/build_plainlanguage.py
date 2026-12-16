"""Regenerate src/riff/bench_data/plainlanguage.jsonl from the US government's PlainLanguage.gov examples.

Usage: uv run python scripts/build_plainlanguage.py

Reads the before-and-after pages of GSA/plainlanguage.gov at a pinned commit (public domain, CC0) and writes one
record per pair. Pairs whose "after" is an image are skipped.
"""

from __future__ import annotations

import base64
import json
import re
import subprocess
from pathlib import Path

REPO = "GSA/plainlanguage.gov"
SHA = "fd7694740f19c0ed20ed71c2dd1dc92699e920fa"
DIR = "_pages/examples/before-and-after"
OUT = Path(__file__).resolve().parents[1] / "src" / "riff" / "bench_data" / "plainlanguage.jsonl"
URL = "https://www.plainlanguage.gov/examples/before-and-after/{slug}/"


def gh(path: str) -> dict | list:
    return json.loads(subprocess.run(["gh", "api", f"repos/{REPO}/contents/{path}?ref={SHA}"],
                                     check=True, capture_output=True, text=True).stdout)


def clean(cell: str) -> str:
    cell = re.sub(r"\{::/?nomarkdown\}|\{:/\}", "", cell)
    cell = re.sub(r"<li>(.*?)</li>", r"\n- \1", cell)
    cell = re.sub(r"</?ul>", "\n", cell)
    return re.sub(r"[ \t]+", " ", re.sub(r"\n\s*\n+", "\n", cell)).strip()


def table_pairs(body: str) -> list[tuple[str, str]]:
    rows = [ln for ln in body.splitlines() if " | " in ln and not ln.startswith(("Before", "---"))]
    return [(clean(a), clean(b)) for a, b in (ln.split(" | ", 1) for ln in rows)]


def side_pairs(body: str) -> list[tuple[str, str]]:
    m = re.search(r"#### Before\s+(.*?)\s+\*\s+#### After\s+(.*?)(?:\n\{:|\Z)", body, re.S)
    if not m:
        return []
    undent = lambda s: re.sub(r"\n  ", "\n", s).replace("**", "").strip()  # noqa: E731
    return [(undent(m[1]), undent(m[2]))]


def main() -> None:
    records = []
    for entry in sorted(gh(DIR), key=lambda e: e["name"]):
        slug = entry["name"].removesuffix(".md")
        if slug == "index" or not entry["name"].endswith(".md"):
            continue
        body = base64.b64decode(gh(entry["path"])["content"]).decode()
        title = re.search(r"^title: (.*)$", body, re.M)[1]
        pairs = table_pairs(body) if "Before | After" in body else side_pairs(body)
        for i, (bad, good) in enumerate(pairs):
            if bad and good and "![" not in good and "![" not in bad:
                records.append({"id": f"plainlanguage/{slug}/{i}", "bad": bad, "good": good, "title": title,
                                "source": "PlainLanguage.gov before-and-after examples", "url": URL.format(slug=slug),
                                "license": "CC0-1.0 (US government work)", "commit": SHA})
    OUT.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records))
    print(f"wrote {len(records)} pairs to {OUT}")


if __name__ == "__main__":
    main()
