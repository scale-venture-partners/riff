"""Benchmark decision models on riff's rules, over writing that readers and editors have judged.

Usage: python -m riff.bench --model jev-latest --model openai:gpt-6-luna [--suite strunk plain wikipedia]

Three suites, none labeled by a model:

  strunk      23 hand-picked bad/good pairs from Strunk's 1918 Elements of Style (public domain), each mapped to
              the riff rule it teaches. Score: how often the rule's probability is higher on the bad text.
  plain       before/after pairs from the US government's PlainLanguage.gov examples (CC0). Score: how often
              the default decision-model rules find more problems in the "before" than in the rewrite.
  wikievolve  Wikipedia articles in the version tagged promotional (advert, peacock) against the same article
              after editors rewrote it (WikiEvolve, De Kock and Vlachos 2022). Scored like plain.
  wikipedia   Featured Article leads, text the community of editors promoted as the best on the site. Score:
              findings per 1,000 words and the share of leads with none. Good writing should stay quiet.

Strunk and PlainLanguage.gov are vendored in bench_data/ with their sources. Wikipedia text is CC-BY-SA and is
downloaded to a cache, not vendored. The plain and wikipedia suites go through riff's real lint path with the
kind of writing forced; strunk puts each rule's question straight to the model, since one sentence is under the
linter's word floor. Refusals and errors are counted per model and never scored. Rule `examples` fields are not
used: the team wrote those, so scoring on them is in-sample.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import random
import urllib.parse
import urllib.request
import zipfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path

from riff.backend import BackendUnavailable, DecisionError, decide, resolve_model
from riff.engine import lint_document
from riff.extract import extract_markdown
from riff.jev import build_questions
from riff.rules import load_rules
from riff.rules.base import REGISTRY
from riff.settings import Settings

DATA = Path(__file__).parent / "bench_data"
SUITES = ("strunk", "plain", "wikievolve", "wikipedia")
WIKI_API = "https://en.wikipedia.org/w/api.php"
WIKI_MIN_WORDS = 120
USER_AGENT = "riff-bench/0.1 (writing-quality benchmark)"
WIKIEVOLVE_URL = "https://raw.githubusercontent.com/christinedekock11/wiki-evolve/main/data.zip"
WIKIEVOLVE_KINDS = ("advert", "peacock", "weasel", "fanpov")
LEAD_WORDS = 250


@dataclass(frozen=True)
class Pair:
    id: str
    bad: str
    good: str
    rules: tuple[str, ...]  # riff rules the source text teaches; empty when the pair is judged as a whole


@dataclass(frozen=True)
class Doc:
    id: str
    text: str


SPLITS = ("dev", "test", "all")


def split_of(item_id: str) -> str:
    """A fixed half of the data by hash of the id, so a rule can be tuned on dev and judged on test."""
    return "dev" if hashlib.sha256(item_id.encode()).digest()[0] % 2 == 0 else "test"


def in_split(item_id: str, split: str) -> bool:
    return split == "all" or split_of(item_id) == split


def load_pairs(name: str) -> list[Pair]:
    pairs = []
    for line in (DATA / f"{name}.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        pairs.append(Pair(r["id"], r["bad"], r["good"], tuple(r.get("rules", ()))))
    return pairs


def cache_dir() -> Path:
    return Path(os.environ.get("RIFF_CACHE_DIR", Path.home() / ".cache" / "riff")) / "bench"


def _wiki(params: dict) -> dict:
    url = f"{WIKI_API}?{urllib.parse.urlencode({**params, 'format': 'json', 'formatversion': 2})}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})  # noqa: S310 - fixed https URL
    with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
        return json.loads(resp.read())


def fetch_featured_leads(n: int, seed: int = 0) -> list[Doc]:
    """The lead sections of n Featured Articles, sampled with a fixed seed and cached."""
    path = cache_dir() / f"wikipedia-fa-{n}-{seed}.jsonl"
    if not path.exists():
        titles: list[str] = []
        cont: dict = {}
        for _ in range(3):  # 1,500 titles is enough to sample from
            data = _wiki({"action": "query", "list": "categorymembers", "cmtitle": "Category:Featured articles",
                          "cmnamespace": 0, "cmlimit": 500, **cont})
            titles += [m["title"] for m in data["query"]["categorymembers"]]
            if "continue" not in data:
                break
            cont = {"cmcontinue": data["continue"]["cmcontinue"]}
        random.Random(seed).shuffle(titles)
        docs: list[dict] = []
        for i in range(0, len(titles), 20):
            if len(docs) >= n:
                break
            data = _wiki({"action": "query", "prop": "extracts|revisions", "exintro": 1, "explaintext": 1,
                          "rvprop": "ids", "exlimit": 20, "titles": "|".join(titles[i:i + 20])})
            for page in data["query"]["pages"]:
                text = (page.get("extract") or "").strip()
                if len(text.split()) >= WIKI_MIN_WORDS and len(docs) < n:
                    rev = page["revisions"][0]["revid"]
                    docs.append({"id": f"wikipedia/{page['title']}@{rev}", "text": text})
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(d) + "\n" for d in docs), encoding="utf-8")
    return [Doc(d["id"], d["text"]) for d in (json.loads(ln) for ln in path.read_text(encoding="utf-8").splitlines())]


def wikitext_lead(wikitext: str, limit: int = LEAD_WORDS) -> str:
    """The opening prose of a wikitext revision: markup and templates stripped, whole paragraphs up to limit words."""
    try:
        import mwparserfromhell
    except ImportError as exc:
        raise BackendUnavailable("the wikievolve suite needs mwparserfromhell: pip install mwparserfromhell") from exc
    paragraphs, words = [], 0
    for para in mwparserfromhell.parse(wikitext).strip_code().split("\n\n"):
        para = " ".join(ln for ln in para.splitlines() if not ln.lower().startswith(("file:", "image:", "thumb")))
        if len(para.split()) < 15 or para.startswith(("==", "*", "|")):
            continue
        paragraphs.append(para.strip())
        words += len(para.split())
        if words >= limit:
            break
    return "\n\n".join(paragraphs)


def fetch_wikievolve_pairs(n: int, seed: int = 0) -> list[Pair]:
    """n pairs from WikiEvolve's test split: an article's revision labeled promotional, and a later revision of
    the same article after editors rewrote it. The 72 MB archive is downloaded once; the sample is cached."""
    path = cache_dir() / f"wikievolve-{'-'.join(WIKIEVOLVE_KINDS)}-{n}-{seed}.jsonl"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        archive = path.parent / "wikievolve-data.zip"
        if not archive.exists():
            urllib.request.urlretrieve(WIKIEVOLVE_URL, archive)  # noqa: S310 - fixed https URL
        rng, rows = random.Random(seed), []
        for i, kind in enumerate(WIKIEVOLVE_KINDS):
            with zipfile.ZipFile(archive) as z, z.open(f"data/text_dataset_{kind}.json") as f:
                articles = json.load(f)["test"]
            rng.shuffle(articles)
            quota = n // len(WIKIEVOLVE_KINDS) + (i < n % len(WIKIEVOLVE_KINDS))
            kept = 0
            for revs in articles:
                if kept >= quota:
                    break
                pos = next((r for r in revs if r["label"] == "pos"), None)
                post = next((r for r in revs if r["label"] == "neg_post"), None)
                if pos is None or post is None:
                    continue
                bad, good = wikitext_lead(pos["revision_text"]), wikitext_lead(post["revision_text"])
                if len(bad.split()) >= 60 and len(good.split()) >= 60 and bad != good:
                    key = f"wikievolve/{kind}/{pos['page_title']}@{pos['revision_timestamp']}"
                    rows.append({"id": key, "bad": bad, "good": good})
                    kept += 1
        path.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    return [Pair(r["id"], r["bad"], r["good"], ()) for r in rows]


@dataclass
class Outcome:
    """What one text got from one model: the strongest probability per rule, the findings, and unit errors."""

    probs: dict[str, float]
    findings: list[str]
    errors: int
    words: int


def judge(text: str, codes: tuple[str, ...], model: str, doc_type: str) -> Outcome:
    """The real lint path. The type is forced so type-gated rules behave as they would for that kind of writing."""
    settings = Settings(select=codes, model=model, classify=False, forced_type=doc_type)
    result = lint_document(extract_markdown(text), settings, debug_jev=True)
    probs: dict[str, float] = {}
    for _, code, p in result.jev_stats.get("probabilities", []):
        probs[code] = max(p, probs.get(code, 0.0))
    return Outcome(probs, [f.code for f in result.findings], result.jev_stats.get("errors", 0),
                   result.document.word_count)


def ask(text: str, codes: tuple[str, ...], model: str) -> Outcome:
    """The rule questions put straight to the model. A one-sentence example is under the linter's word floor,
    so this measures whether the model recognizes the rule, not whether the linter would run it."""
    load_rules()
    questions = build_questions(list(codes))
    try:
        resp = asyncio.run(decide(resolve_model(model), text, questions))
    except DecisionError:
        return Outcome({}, [], 1, len(text.split()))
    probs = {c: float(a.noul) for c, a in resp.answers.items() if hasattr(a, "noul")}
    return Outcome(probs, [c for c, p in probs.items() if p >= REGISTRY[c].threshold], 0, len(text.split()))


def default_codes() -> tuple[str, ...]:
    load_rules()
    return tuple(c for c, r in REGISTRY.items() if r.kind == "jev" and r.default)


def run_all(items: dict[str, tuple[str, tuple[str, ...]]], model: str, workers: int,
            doc_type: str | None) -> dict[str, Outcome]:
    """Judge each (text, rule codes) item. doc_type None asks the model directly; otherwise lints as that type."""
    with ThreadPoolExecutor(workers) as pool:
        futures = {
            key: pool.submit(ask, text, codes, model) if doc_type is None
            else pool.submit(judge, text, codes, model, doc_type)
            for key, (text, codes) in items.items()
        }
        return {key: f.result() for key, f in futures.items()}


@dataclass
class PlainScore:
    """Counts over the pairs where both sides were judged. Primary: how often the bad side's strongest rule
    probability is higher, tied, or lower (a rank, so it does not depend on a model's thresholds). Secondary:
    how many pairs have more, equal or fewer findings in the bad side, findings and words per side, and the rules
    that fired on each side."""

    n: int = 0
    excluded: int = 0
    worse: int = 0
    tie: int = 0
    better: int = 0
    findings: list[int] = field(default_factory=lambda: [0, 0])
    words: list[int] = field(default_factory=lambda: [0, 0])
    top_worse: int = 0
    top_tie: int = 0
    top_better: int = 0
    tops: list[float] = field(default_factory=lambda: [0.0, 0.0])
    fired: list[dict[str, int]] = field(default_factory=lambda: [{}, {}])

    def per_100(self, side: int) -> float:
        return 100 * self.findings[side] / max(self.words[side], 1)

    def sign_p(self) -> float | None:
        """Two-sided exact sign test over pairs whose strongest rule probability differs: could that split come from a
        coin flip? None if all tie."""
        n, k = self.top_worse + self.top_better, min(self.top_worse, self.top_better)
        if n == 0:
            return None
        return min(1.0, 2 * sum(math.comb(n, i) for i in range(k + 1)) / 2**n)


@dataclass
class WikiScore:
    n: int
    excluded: int
    per_1000: float
    quiet: float
    top: list[tuple[str, int]]


@dataclass
class Report:
    """One model's scores. strunk maps rule to (pairs, win rate, separated). Texts with an errored unit are
    excluded from the pair suites and wikipedia and counted there. pairs maps a pair suite (plain, wikievolve)
    to its score."""

    model: str
    errors: int = 0
    strunk: dict[str, tuple[int, float, float]] = field(default_factory=dict)
    pairs: dict[str, PlainScore] = field(default_factory=dict)
    wikipedia: WikiScore | None = None


def pair_items(pairs: list[Pair], codes: tuple[str, ...] | None = None) -> dict[str, tuple[str, tuple[str, ...]]]:
    return {f"{p.id}#{side}": (getattr(p, side), codes if codes is not None else p.rules)
            for p in pairs for side in ("bad", "good")}


def score_strunk(pairs: list[Pair], out: dict[str, Outcome]) -> dict[str, tuple[int, float, float]]:
    """Per rule: share of pairs where the bad text outscores the good one (ties half), and where the rule
    fires on the bad text but not the good one."""
    wins: dict[str, list[float]] = {}
    sep: dict[str, list[float]] = {}
    for p in pairs:
        for code in p.rules:
            bad, good = out[f"{p.id}#bad"].probs.get(code), out[f"{p.id}#good"].probs.get(code)
            if bad is None or good is None:
                continue
            wins.setdefault(code, []).append((bad > good) + 0.5 * (bad == good))
            t = REGISTRY[code].threshold
            sep.setdefault(code, []).append(float(bad >= t and good < t))
    return {c: (len(w), sum(w) / len(w), sum(sep[c]) / len(sep[c])) for c, w in sorted(wins.items())}


def score_plain(pairs: list[Pair], out: dict[str, Outcome], focus: tuple[str, ...] | None = None) -> PlainScore:
    """A pair with an errored side is excluded, not scored as a tie. The strongest-rule rank looks at the focus
    rules when given, else at every rule asked."""
    score = PlainScore()
    for p in pairs:
        b, g = out[f"{p.id}#bad"], out[f"{p.id}#good"]
        if b.errors or g.errors:
            score.excluded += 1
            continue
        n_bad, n_good = len(b.findings), len(g.findings)
        score.worse, score.tie, score.better = (score.worse + (n_bad > n_good), score.tie + (n_bad == n_good),
                                                score.better + (n_bad < n_good))
        score.findings[0] += n_bad
        score.findings[1] += n_good
        score.words[0] += b.words
        score.words[1] += g.words
        top_bad, top_good = (max((o.probs.get(c, 0.0) for c in focus or o.probs), default=0.0) for o in (b, g))
        score.top_worse += top_bad > top_good
        score.top_tie += top_bad == top_good
        score.top_better += top_bad < top_good
        score.tops[0] += top_bad
        score.tops[1] += top_good
        for side, found in enumerate((b.findings, g.findings)):
            for code in found:
                score.fired[side][code] = score.fired[side].get(code, 0) + 1
        score.n += 1
    return score


def score_wikipedia(out: dict[str, Outcome]) -> WikiScore:
    """A lead with an errored unit is excluded, not counted as quiet."""
    ok = [o for o in out.values() if not o.errors]
    words = sum(o.words for o in ok)
    return WikiScore(n=len(ok), excluded=len(out) - len(ok),
                     per_1000=1000 * sum(len(o.findings) for o in ok) / max(words, 1),
                     quiet=sum(not o.findings for o in ok) / max(len(ok), 1),
                     top=Counter(c for o in ok for c in o.findings).most_common(5))


# The kind of writing each suite is, as riff names it. "other" runs the general rules and no type-specific ones.
SUITE_TYPES = {"plain": "other", "wikievolve": "article", "wikipedia": "article"}
# Rules chosen by what they ask (promotion, editorializing, inflated stakes) for the strongest-rule rank, before the
# test split was scored. Other suites rank over every rule.
FOCUS = {"wikievolve": ("JEV304", "JEV620", "JEV101")}


def run_model(model: str, suites: tuple[str, ...], data: dict[str, list], workers: int,
              split: str = "all") -> Report:
    """data holds the pairs for the plain and wikievolve suites and the leads for wikipedia."""
    codes = default_codes()
    report = Report(model)
    if "strunk" in suites:
        pairs = [p for p in load_pairs("strunk1918") if in_split(p.id, split)]
        out = run_all(pair_items(pairs), model, workers, None)
        report.errors += sum(o.errors for o in out.values())
        report.strunk = score_strunk(pairs, out)
    for suite in ("plain", "wikievolve"):
        if suite not in suites:
            continue
        out = run_all(pair_items(data[suite], codes), model, workers, SUITE_TYPES[suite])
        report.errors += sum(o.errors for o in out.values())
        groups = {suite: data[suite]}
        if suite == "wikievolve":
            groups |= {f"wikievolve/{kind}": [p for p in data[suite] if p.id.split("/")[1] == kind]
                       for kind in WIKIEVOLVE_KINDS}
        for name, pairs in groups.items():
            if pairs:
                report.pairs[name] = score_plain(pairs, out, FOCUS.get(suite))
    if "wikipedia" in suites:
        out = run_all({d.id: (d.text, codes) for d in data["wikipedia"]}, model, workers, SUITE_TYPES["wikipedia"])
        report.errors += sum(o.errors for o in out.values())
        report.wikipedia = score_wikipedia(out)
    return report


PAIR_TITLES = {
    "plain": "PlainLanguage.gov pairs: do the default decision-model rules rate the before worse than the rewrite",
    "wikievolve": "WikiEvolve, all tags pooled: do they rate the tagged revision worse than its rewrite "
                  "(strongest of JEV304, JEV620, JEV101)",
    **{f"wikievolve/{kind}": f"WikiEvolve {kind} pairs: do they rate the revision tagged {kind} worse than its rewrite"
       for kind in WIKIEVOLVE_KINDS},
}


def render(reports: list[Report]) -> str:
    lines: list[str] = []
    rules = sorted({c for r in reports for c in r.strunk})
    if rules:
        lines += ["### Strunk 1918 pairs: bad text outscores good (separated: fires on bad, quiet on good)", "",
                  "| model | " + " | ".join(f"{c} {REGISTRY[c].name}" for c in rules) + " |",
                  "|---|" + "---|" * len(rules)]
        for r in reports:
            cells = [f"{r.strunk[c][1]:.2f} ({r.strunk[c][2]:.2f}) n={r.strunk[c][0]}" if c in r.strunk else "-"
                     for c in rules]
            lines.append(f"| {r.model} | " + " | ".join(cells) + " |")
        lines.append("")
    for suite, title in PAIR_TITLES.items():
        if not any(suite in r.pairs for r in reports):
            continue
        lines += [f"### {title}", "",
                  "| model | pairs | strongest rule: bad higher / tie / lower | sign test p | "
                  "findings: bad more / tie / fewer | findings per 100 words: bad, good | most-fired: bad / good |",
                  "|---|---|---|---|---|---|---|"]
        for r in reports:
            if (pl := r.pairs.get(suite)) is not None:
                fired = [", ".join(f"{c}x{n}" for c, n in Counter(pl.fired[i]).most_common(3)) for i in (0, 1)]
                p_value = pl.sign_p()
                lines.append(f"| {r.model} | {pl.n} (excluded {pl.excluded}) | "
                             f"{pl.top_worse} / {pl.top_tie} / {pl.top_better} | "
                             f"{'n/a' if p_value is None else f'{p_value:.3f}'} | "
                             f"{pl.worse} / {pl.tie} / {pl.better} | {pl.per_100(0):.2f}, {pl.per_100(1):.2f} | "
                             f"{fired[0] or '-'} / {fired[1] or '-'} |")
        lines.append("")
    if any(r.wikipedia for r in reports):
        lines += ["### Wikipedia Featured Article leads: false-positive control (lower findings is better)", "",
                  "| model | leads | findings/1000 words | share with none | most-fired |", "|---|---|---|---|---|"]
        for r in reports:
            if (w := r.wikipedia) is not None:
                top = ", ".join(f"{c}x{n}" for c, n in w.top)
                lines.append(f"| {r.model} | {w.n} (excluded {w.excluded}) | {w.per_1000:.2f} | "
                             f"{w.quiet:.2f} | {top} |")
        lines.append("")
    errors = ", ".join(f"{r.model}={r.errors}" for r in reports)
    lines.append(f"errors (refusals, failed calls; not scored): {errors}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m riff.bench", description=__doc__.split("\n\n")[0])
    p.add_argument("--model", action="append", required=True, help="decision model; repeat to compare")
    p.add_argument("--suite", nargs="*", default=list(SUITES), choices=SUITES)
    p.add_argument("-n", type=int, default=30, help="Wikipedia leads and WikiEvolve pairs to sample")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--split", choices=SPLITS, default="test",
                   help="tune rules on dev; report on test. -n counts before the split")
    p.add_argument("--repeats", type=int, default=1, help="run each model this many times to show its variance")
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--json", help="also write the reports here")
    args = p.parse_args(argv)
    suites = tuple(args.suite)
    data: dict[str, list] = {}
    keep = lambda items: [i for i in items if in_split(i.id, args.split)]  # noqa: E731
    if "plain" in suites:
        data["plain"] = keep(load_pairs("plainlanguage"))
    try:
        if "wikievolve" in suites:
            data["wikievolve"] = keep(fetch_wikievolve_pairs(args.n, args.seed))
        if "wikipedia" in suites:
            data["wikipedia"] = keep(fetch_featured_leads(args.n, args.seed))
        reports = []
        for model in args.model:
            for i in range(args.repeats):
                report = run_model(model, suites, data, args.workers, args.split)
                if args.repeats > 1:
                    report.model = f"{model} #{i + 1}"
                reports.append(report)
    except BackendUnavailable as exc:
        print(f"error: {exc}")
        return 2
    print(render(reports))
    if args.json:
        Path(args.json).write_text(json.dumps([asdict(r) for r in reports], indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
