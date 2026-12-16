"""riff.bench: sampling, scoring and the run loop, against a fake decision model (no network)."""

from __future__ import annotations

import json

import pytest
from pydantic_ai.exceptions import ModelAPIError
from pydantic_ai.models.decision import DecisionResponse, NoulAnswer

from riff import bench
from riff.bench import Case, Result, auc, build_questions, read_hc3, run_model, sample_cases, score, thresholds

LONG = " ".join(["word"] * 50)


def test_auc():
    assert auc([0.9, 0.8], [0.1, 0.2]) == 1.0
    assert auc([0.1], [0.9]) == 0.0
    assert auc([0.5], [0.5]) == 0.5
    assert auc([], [0.5]) is None


def test_read_hc3_keeps_long_answers_with_labels(tmp_path):
    path = tmp_path / "x.jsonl"
    rows = [{"id": 7, "human_answers": [LONG, "too short"], "chatgpt_answers": [LONG]}]
    path.write_text("\n".join(json.dumps(r) for r in rows))
    cases = read_hc3(path, "x")
    assert [(c.id, c.is_ai) for c in cases] == [("x/7/hu0", False), ("x/7/ch0", True)]


def test_sample_is_balanced_and_seeded():
    cases = [Case(f"h{i}", LONG, False) for i in range(20)] + [Case(f"a{i}", LONG, True) for i in range(5)]
    a, b = sample_cases(cases, 10, seed=1), sample_cases(cases, 10, seed=1)
    assert a == b
    assert sum(c.is_ai for c in a) == 5 and sum(not c.is_ai for c in a) == 10


def test_build_questions_uses_rule_question_and_rejects_non_jev():
    qs = build_questions(("JEV010",))
    assert set(qs) == {"ai_generated", "JEV010"}
    assert "formulaic" in str(qs["JEV010"].instructions)
    with pytest.raises(ValueError):
        build_questions(("CLR001",))


def test_score_thresholds_and_missing():
    cases = [Case("h1", LONG, False), Case("h2", LONG, False), Case("a1", LONG, True), Case("a2", LONG, True)]
    result = Result(probs={
        "h1": {"ai_generated": 0.1}, "h2": {"ai_generated": 0.6},
        "a1": {"ai_generated": 0.9},  # a2 errored: absent
    })
    (row,) = score(result, cases, {"ai_generated": 0.5})
    assert row.n == 3
    assert row.auc == 1.0
    assert row.tpr == 1.0 and row.fpr == 0.5
    assert row.brier == pytest.approx((0.01 + 0.36 + 0.01) / 3)


class FakeModel:
    model_name = "fake"

    def __init__(self):
        self.calls = 0

    async def decide(self, request, settings):
        self.calls += 1
        if "boom" in request.state:
            raise ModelAPIError(model_name="fake", message="down")
        hot = 0.9 if "robot" in request.state else 0.1
        return DecisionResponse(answers={n: NoulAnswer(noul=hot) for n in request.questions}, model_name="fake")


async def test_run_model_counts_errors_and_collects_probs(monkeypatch):
    fake = FakeModel()
    monkeypatch.setattr(bench, "resolve_model", lambda name: fake)
    monkeypatch.setattr("riff.backend._MAX_RETRIES", 0)
    cases = [Case("a", "robot text", True), Case("b", "plain text", False), Case("c", "boom", False)]
    result = await run_model("fake", cases, build_questions(("JEV010",)))
    assert result.errors == 1
    assert result.probs["a"]["JEV010"] == 0.9 and result.probs["b"]["ai_generated"] == 0.1
    assert thresholds(("JEV010",))["ai_generated"] == 0.5


def test_render_lists_every_question():
    rows = score(Result(probs={"a": {"ai_generated": 0.9}}), [Case("a", LONG, True)], {"ai_generated": 0.5})
    out = bench.render({"m": (Result(), rows)}, 1)
    assert "| m | ai_generated | 1/1 |" in out
