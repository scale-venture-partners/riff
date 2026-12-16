"""Regenerate src/riff/bench_data/plainlanguage.jsonl from the US government's PlainLanguage.gov examples.

Usage: uv run python scripts/build_plainlanguage.py

Reads the before-and-after pages of GSA/plainlanguage.gov at a pinned commit (public domain, CC0) and writes one
record per pair. Pairs with an image, under 8 words or over 400 words on either side are skipped.
"""

from __future__ import annotations

import base64
import json
import re
import subprocess
from pathlib import Path

REPO = "GSA/plainlanguage.gov"
SHA = "fd7694740f19c0ed20ed71c2dd1dc92699e920fa"
DIRS = {"before-and-after": "short text", "handbooks": "handbook", "regulations": "regulation", "brochures": "brochure"}
OUT = Path(__file__).resolve().parents[1] / "src" / "riff" / "bench_data" / "plainlanguage.jsonl"
MIN_WORDS, MAX_WORDS = 8, 400  # a pair needs prose on both sides and must fit one decision request
URL = "https://www.plainlanguage.gov/examples/{directory}/{slug}/"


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


HEADING = re.compile(r"^[ \t]*(?:\*[ \t]+)?#{2,4}[ \t]*(Before|After)\b.*$", re.M | re.I)


def side_pairs(body: str) -> list[tuple[str, str]]:
    """Pair each Before heading with the After heading that follows it, in page order."""
    marks = [(m.start(), m.end(), m[1].lower()) for m in HEADING.finditer(body)]
    spans = [(kind, body[end:(marks[i + 1][0] if i + 1 < len(marks) else len(body))])
             for i, (_, end, kind) in enumerate(marks)]
    pairs = []
    for (k1, t1), (k2, t2) in zip(spans, spans[1:], strict=False):
        if k1 == "before" and k2 == "after":
            pairs.append((tidy(t1), tidy(t2)))
    return pairs


def tidy(text: str) -> str:
    text = re.sub(r"\{:[^}]*\}", "", text)
    text = re.sub(r"</?div[^>]*>|<br\s*/?>", "", text)
    text = re.sub(r"\n  ", "\n", text).replace("**", "")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def main() -> None:
    records = []
    for directory, kind in DIRS.items():
        for entry in sorted(gh(f"_pages/examples/{directory}"), key=lambda e: e["name"]):
            slug = entry["name"].removesuffix(".md")
            if slug == "index" or not entry["name"].endswith(".md"):
                continue
            body = base64.b64decode(gh(entry["path"])["content"]).decode()
            title = re.search(r"^title: (.*)$", body, re.M)[1].strip("'\"")
            pairs = table_pairs(body) if "Before | After" in body else side_pairs(body)
            for i, (bad, good) in enumerate(pairs):
                if "![" in bad or "![" in good:
                    continue
                if all(MIN_WORDS <= len(t.split()) <= MAX_WORDS for t in (bad, good)):
                    records.append({"id": f"plainlanguage/{directory}/{slug}/{i}", "kind": kind, "bad": bad,
                                    "good": good, "title": title,
                                    "source": "PlainLanguage.gov before-and-after examples",
                                    "url": URL.format(directory=directory, slug=slug),
                                    "license": "CC0-1.0 (US government work)", "commit": SHA})
    OUT.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records))
    print(f"wrote {len(records)} pairs to {OUT}")


if __name__ == "__main__":
    main()
