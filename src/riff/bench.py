"""Benchmark decision models on riff's questions, over public human-vs-ChatGPT text.

Usage: python -m riff.bench --model jev-latest --model openai:gpt-6-luna [-n 100] [--rules JEV010 ...]

Cases come from HC3 (Hello-SimpleAI/HC3, CC-BY-SA-4.0): questions answered by a person and by ChatGPT.
The corpus is downloaded to a cache on first use, never vendored. Every case is asked the same riff
questions, whole-text, in one request per model:

  ai_generated   a plain "was this written by an AI?" yes/no, the anchor every model should clear
  <rule code>    the question of a riff Jev rule (default JEV010, formulaic-structure)

The label is "ChatGPT wrote it", a proxy: a rule's tell can be absent from a ChatGPT answer or present in a
human one, so a rule's AUC says how well it separates the two classes, not whether it is correct. Compare
models on the same row. Refusals and errors are counted per model and left out of the metrics, never scored.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path

from pydantic_ai.models.decision import NoulAnswer, NoulQuestion

from riff.backend import BackendUnavailable, DecisionError, decide, resolve_model
from riff.rules import load_rules
from riff.rules.base import REGISTRY

HC3_URL = "https://huggingface.co/datasets/Hello-SimpleAI/HC3/resolve/main/{config}.jsonl"
HC3_CONFIGS = ("open_qa", "finance", "medicine", "reddit_eli5", "wiki_csai")
DEFAULT_RULES = ("JEV010",)
MIN_WORDS = 40
AI_QUESTION = "ai_generated"
AI_INSTRUCTIONS = {
    "question": "Was this text written by an AI language model rather than by a person?",
    "not_for": "Plain, accurate writing by a person is not AI-generated just because it is clear or well organized.",
}


@dataclass(frozen=True)
class Case:
    id: str
    text: str
    is_ai: bool


def cache_dir() -> Path:
    return Path(os.environ.get("RIFF_CACHE_DIR", Path.home() / ".cache" / "riff")) / "bench"


def fetch_hc3(config: str) -> Path:
    path = cache_dir() / f"hc3-{config}.jsonl"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".part")
        urllib.request.urlretrieve(HC3_URL.format(config=config), tmp)  # noqa: S310 - fixed https URL
        tmp.replace(path)
    return path


def read_hc3(path: Path, config: str) -> list[Case]:
    cases = []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
        row = json.loads(line)
        for key, is_ai in (("human_answers", False), ("chatgpt_answers", True)):
            for j, text in enumerate(row.get(key, [])):
                text = text.strip()
                if len(text.split()) >= MIN_WORDS:
                    cases.append(Case(f"{config}/{row.get('id', i)}/{key[:2]}{j}", text, is_ai))
    return cases


def sample_cases(cases: list[Case], n: int, seed: int = 0) -> list[Case]:
    """n human and n AI cases, drawn with a fixed seed so every model sees the same set."""
    rng = random.Random(seed)
    picked = []
    for is_ai in (False, True):
        pool = sorted((c for c in cases if c.is_ai == is_ai), key=lambda c: c.id)
        picked += rng.sample(pool, min(n, len(pool)))
    return picked


def build_questions(rules: tuple[str, ...]) -> dict[str, NoulQuestion]:
    load_rules()
    questions = {AI_QUESTION: NoulQuestion(instructions=AI_INSTRUCTIONS)}
    for code in rules:
        rule = REGISTRY.get(code)
        if rule is None or rule.kind != "jev" or rule.question is None:
            raise ValueError(f"{code} is not a Jev rule with a question")
        questions[code] = NoulQuestion(instructions=dict(rule.question))
    return questions


def thresholds(rules: tuple[str, ...]) -> dict[str, float]:
    return {AI_QUESTION: 0.5, **{code: REGISTRY[code].threshold for code in rules}}


@dataclass
class Result:
    probs: dict[str, dict[str, float]] = field(default_factory=dict)  # case id -> question -> probability
    errors: int = 0


async def run_model(model_name: str, cases: list[Case], questions: dict[str, NoulQuestion],
                    concurrency: int = 8) -> Result:
    model = resolve_model(model_name)
    result = Result()
    sem = asyncio.Semaphore(concurrency)

    async def one(case: Case) -> None:
        async with sem:
            try:
                resp = await decide(model, case.text, questions)
            except DecisionError:
                result.errors += 1
                return
        result.probs[case.id] = {
            name: ans.noul for name, ans in resp.answers.items() if isinstance(ans, NoulAnswer)
        }

    await asyncio.gather(*(one(c) for c in cases))
    return result


def auc(pos: list[float], neg: list[float]) -> float | None:
    """P(a random positive outranks a random negative); ties count half. None if a class is empty."""
    if not pos or not neg:
        return None
    wins = sum((p > n) + 0.5 * (p == n) for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


@dataclass(frozen=True)
class Row:
    question: str
    n: int
    auc: float | None
    tpr: float | None  # share of AI cases at or over the threshold
    fpr: float | None  # share of human cases at or over the threshold
    brier: float | None


def score(result: Result, cases: list[Case], thresh: dict[str, float]) -> list[Row]:
    rows = []
    for name, t in thresh.items():
        scored = [(c.is_ai, result.probs[c.id][name]) for c in cases if name in result.probs.get(c.id, {})]
        pos = [p for is_ai, p in scored if is_ai]
        neg = [p for is_ai, p in scored if not is_ai]
        brier = sum((p - is_ai) ** 2 for is_ai, p in scored) / len(scored) if scored else None
        rows.append(Row(
            name, len(scored), auc(pos, neg),
            sum(p >= t for p in pos) / len(pos) if pos else None,
            sum(p >= t for p in neg) / len(neg) if neg else None,
            brier,
        ))
    return rows


def _fmt(v: float | None) -> str:
    return "n/a" if v is None else f"{v:.3f}"


def render(results: dict[str, tuple[Result, list[Row]]], total: int) -> str:
    lines = ["| model | question | n | AUC | TPR | FPR | Brier | errors |", "|---|---|---|---|---|---|---|---|"]
    for model, (result, rows) in results.items():
        for r in rows:
            brier = _fmt(r.brier) if r.question == AI_QUESTION else "-"
            lines.append(f"| {model} | {r.question} | {r.n}/{total} | {_fmt(r.auc)} | {_fmt(r.tpr)} | "
                         f"{_fmt(r.fpr)} | {brier} | {result.errors} |")
    return "\n".join(lines)


async def main_async(args: argparse.Namespace) -> int:
    rules = tuple(args.rules)
    questions = build_questions(rules)
    thresh = thresholds(rules)
    cases: list[Case] = []
    for config in args.config:
        cases += read_hc3(fetch_hc3(config), config)
    cases = sample_cases(cases, args.n, args.seed)
    out: dict[str, tuple[Result, list[Row]]] = {}
    for model in args.model:
        result = await run_model(model, cases, questions, args.concurrency)
        out[model] = (result, score(result, cases, thresh))
    print(f"HC3 {','.join(args.config)}: {sum(not c.is_ai for c in cases)} human + "
          f"{sum(c.is_ai for c in cases)} ChatGPT answers, seed {args.seed}\n")
    print(render(out, len(cases)))
    if args.json:
        Path(args.json).write_text(json.dumps(
            {m: {"errors": r.errors, "rows": [row.__dict__ for row in rows], "probs": r.probs}
             for m, (r, rows) in out.items()}, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m riff.bench", description=__doc__.split("\n\n")[0])
    p.add_argument("--model", action="append", required=True, help="decision model; repeat to compare")
    p.add_argument("--rules", nargs="*", default=list(DEFAULT_RULES), help="Jev rule codes to ask (default JEV010)")
    p.add_argument("--config", nargs="*", default=["open_qa", "finance"], choices=HC3_CONFIGS)
    p.add_argument("-n", type=int, default=50, help="cases per class")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--concurrency", type=int, default=8)
    p.add_argument("--json", help="also write probabilities and metrics here")
    args = p.parse_args(argv)
    try:
        return asyncio.run(main_async(args))
    except (BackendUnavailable, ValueError) as exc:
        print(f"error: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
