"""riff.bench: the vendored data, the scoring, and the run loop against a fake decision model (no network)."""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest
from pydantic_ai.exceptions import ModelAPIError
from pydantic_ai.models.decision import DecisionResponse, NoulAnswer

from riff import bench
from riff.bench import Outcome, Pair, ask, load_pairs, pair_items, score_plain, score_strunk, score_wikipedia
from riff.rules.base import REGISTRY


def test_vendored_pairs_are_complete_and_sourced():
    for name in ("strunk1918", "plainlanguage"):
        rows = [json.loads(ln) for ln in (bench.DATA / f"{name}.jsonl").read_text(encoding="utf-8").splitlines()]
        assert len(rows) >= 20
        assert len({r["id"] for r in rows}) == len(rows)
        for r in rows:
            assert r["bad"].strip() and r["good"].strip() and r["bad"] != r["good"]
            assert r["source"] and r["url"].startswith("https://") and r["license"]


def test_strunk_pairs_map_to_real_jev_rules():
    from riff.rules import load_rules

    load_rules()
    for p in load_pairs("strunk1918"):
        assert p.rules
        assert all(REGISTRY[c].kind == "jev" for c in p.rules)


def test_pair_items_default_to_each_pairs_rules():
    pairs = [Pair("a", "bad text", "good text", ("JEV403",))]
    assert pair_items(pairs) == {"a#bad": ("bad text", ("JEV403",)), "a#good": ("good text", ("JEV403",))}
    assert pair_items(pairs, ("X",))["a#bad"][1] == ("X",)


def _out(probs=None, findings=(), words=10):
    return Outcome(probs or {}, list(findings), 0, words)


def test_score_strunk_win_rate_and_separation():
    pairs = [Pair("a", "", "", ("JEV403",)), Pair("b", "", "", ("JEV403",)), Pair("c", "", "", ("JEV403",))]
    out = {
        "a#bad": _out({"JEV403": 0.9}), "a#good": _out({"JEV403": 0.1}),   # win, separated
        "b#bad": _out({"JEV403": 0.5}), "b#good": _out({"JEV403": 0.5}),   # tie
        "c#bad": _out({}), "c#good": _out({"JEV403": 0.2}),                # unasked: skipped
    }
    assert score_strunk(pairs, out) == {"JEV403": (2, 0.75, 0.5)}


def test_score_plain_counts_findings_and_top_probability():
    pairs = [Pair("a", "", "", ()), Pair("b", "", "", ())]
    out = {
        "a#bad": _out({"X": 0.9}, ["X", "Y"], 100), "a#good": _out({"X": 0.2}, [], 50),
        "b#bad": _out({"X": 0.3}, [], 100), "b#good": _out({"X": 0.3}, [], 100),
    }
    s = score_plain(pairs, out)
    assert (s.n, s.excluded, s.worse, s.tie, s.better) == (2, 0, 1, 1, 0)
    assert (s.per_100(0), s.per_100(1)) == (pytest.approx(1.0), 0.0)
    assert (s.top_worse, s.top_tie, s.top_better) == (1, 1, 0)
    assert (s.tops[0] / s.n, s.tops[1] / s.n) == (pytest.approx(0.6), pytest.approx(0.25))
    assert s.fired[0] == {"X": 1, "Y": 1} and s.fired[1] == {}
    assert s.sign_p() == 1.0 and bench.PlainScore(top_worse=1).sign_p() == 1.0


def test_sign_test():
    assert bench.PlainScore(top_worse=8, top_better=0).sign_p() == pytest.approx(2 / 256)
    assert bench.PlainScore(top_worse=3, top_better=3).sign_p() == 1.0
    assert bench.PlainScore(top_tie=5).sign_p() is None


def test_errored_texts_are_excluded_not_scored_as_quiet_or_tied():
    pairs = [Pair("a", "", "", ())]
    refused = Outcome({}, [], 1, 100)
    s = score_plain(pairs, {"a#bad": refused, "a#good": _out(words=50)})
    assert (s.n, s.excluded, s.tie) == (0, 1, 0)
    w = score_wikipedia({"x": refused, "y": _out(findings=["JEV620"], words=500)})
    assert (w.n, w.excluded, w.quiet) == (1, 1, 0.0)


def test_score_wikipedia_density_quiet_share_and_top_rules():
    out = {"a": _out(findings=["JEV620", "JEV620"], words=500), "b": _out(words=500)}
    w = score_wikipedia(out)
    assert (w.n, w.excluded, w.per_1000, w.quiet) == (2, 0, 2.0, 0.5)
    assert w.top == [("JEV620", 2)]


class FakeModel:
    model_name = "fake"

    async def decide(self, request, settings):
        if "boom" in request.state:
            raise ModelAPIError(model_name="fake", message="down")
        p = 0.9 if "wordy" in request.state else 0.1
        return DecisionResponse(answers={n: NoulAnswer(noul=p) for n in request.questions}, model_name="fake")


def test_ask_scores_findings_at_threshold_and_counts_errors(monkeypatch):
    monkeypatch.setattr(bench, "resolve_model", lambda name: FakeModel())
    monkeypatch.setattr("riff.backend._MAX_RETRIES", 0)
    hit = ask("a wordy sentence", ("JEV403",), "fake")
    assert hit.probs == {"JEV403": 0.9} and hit.findings == ["JEV403"] and hit.errors == 0
    assert ask("plain", ("JEV403",), "fake").findings == []
    failed = ask("boom", ("JEV403",), "fake")
    assert failed.errors == 1 and failed.probs == {}


def test_featured_leads_are_cached(monkeypatch, tmp_path):
    monkeypatch.setenv("RIFF_CACHE_DIR", str(tmp_path))
    lead = " ".join(["word"] * 150)
    calls = []

    def fake_wiki(params):
        calls.append(params["action"])
        if params.get("list") == "categorymembers":
            return {"query": {"categorymembers": [{"title": "A"}, {"title": "B"}]}}
        pages = [{"title": t, "extract": lead, "revisions": [{"revid": 7}]} for t in params["titles"].split("|")]
        return {"query": {"pages": pages}}

    monkeypatch.setattr(bench, "_wiki", fake_wiki)
    docs = bench.fetch_featured_leads(2, seed=0)
    assert {d.id.split("@")[1] for d in docs} == {"7"} and len(docs) == 2
    n = len(calls)
    assert bench.fetch_featured_leads(2, seed=0) == docs and len(calls) == n


def test_render_and_main_report_every_suite(monkeypatch, capsys):
    plain = bench.PlainScore(n=3, excluded=1, worse=1, tie=1, better=1, top_worse=1, top_tie=1, top_better=1,
                             findings=[3, 3], words=[600, 300])
    plain.fired[0]["JEV403"] = 1
    report = bench.Report("fake", errors=2, strunk={"JEV403": (5, 0.9, 0.4)},
                          pairs={"plain": plain, "wikievolve/peacock": plain},
                          wikipedia=bench.WikiScore(30, 2, 1.0, 0.67, [("JEV620", 5)]))
    out = bench.render([report])
    assert "JEV403 wordy-phrase" in out and "0.90 (0.40) n=5" in out
    assert "3 (excluded 1) | 1 / 1 / 1" in out and "JEV620x5" in out and "fake=2" in out
    assert "PlainLanguage.gov pairs" in out and "WikiEvolve peacock pairs" in out and "1.000" in out
    monkeypatch.setattr(bench, "run_model", lambda *a, **k: report)
    assert bench.main(["--model", "fake", "--suite", "strunk", "--json", str(Path("/dev/null"))]) == 0
    assert "Strunk 1918 pairs" in capsys.readouterr().out


PROSE = "This is a plain sentence about the subject that runs long enough to count as a paragraph of prose here."


def test_wikitext_lead_strips_markup_and_keeps_prose_paragraphs():
    wikitext = "{{Infobox person|name=X}}\n[[File:a.jpg|thumb|A caption]]\n\n'''X''' is " + PROSE
    wikitext += "\n\n== History ==\n\n" + PROSE
    lead = bench.wikitext_lead(wikitext)
    assert "Infobox" not in lead and "==" not in lead and "'''" not in lead
    assert lead.startswith("X is This is a plain sentence")


def _article(page, promo, clean):
    def rev(label, text):
        return {"page_id": 1, "page_title": page, "user_id": 1, "revision_timestamp": "2020-01-01T00:00:00Z",
                "label": label, "revision_text": text}
    return [rev("neg_pre", PROSE), rev("pos", promo), rev("neg_post", clean)]


def test_wikievolve_pairs_use_pos_against_neg_post_and_are_cached(monkeypatch, tmp_path):
    monkeypatch.setenv("RIFF_CACHE_DIR", str(tmp_path))
    long = " ".join([PROSE] * 6)
    promo, clean = "The best company ever. " + long, "A company. " + long
    articles = {"test": [_article("A", promo, clean), _article("B", promo, promo)]}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for kind in bench.WIKIEVOLVE_KINDS:
            z.writestr(f"data/text_dataset_{kind}.json", json.dumps(articles))
    downloads = []

    def fake_retrieve(url, dest):
        downloads.append(url)
        Path(dest).write_bytes(buf.getvalue())

    monkeypatch.setattr(bench.urllib.request, "urlretrieve", fake_retrieve)
    pairs = bench.fetch_wikievolve_pairs(2, seed=0)
    assert [p.id.split("/")[1] for p in pairs] == ["advert", "peacock"]
    assert all("best company ever" in p.bad and "best company ever" not in p.good for p in pairs)
    assert bench.fetch_wikievolve_pairs(2, seed=0) == pairs and len(downloads) == 1


def test_split_is_a_stable_halving_by_id():
    ids = [f"item/{i}" for i in range(400)]
    dev = [i for i in ids if bench.in_split(i, "dev")]
    test = [i for i in ids if bench.in_split(i, "test")]
    assert len(dev) + len(test) == 400 and not set(dev) & set(test)
    assert 150 < len(dev) < 250
    assert all(bench.in_split(i, "all") for i in ids)
    assert bench.split_of("item/1") == bench.split_of("item/1")


def test_repeats_label_each_run(monkeypatch, capsys):
    monkeypatch.setattr(bench, "run_model", lambda *a, **k: bench.Report("fake", strunk={"JEV403": (1, 1.0, 1.0)}))
    assert bench.main(["--model", "fake", "--suite", "strunk", "--repeats", "2"]) == 0
    out = capsys.readouterr().out
    assert "fake #1" in out and "fake #2" in out


def test_score_plain_ranks_on_focus_rules_only():
    pairs = [Pair("a", "", "", ())]
    out = {"a#bad": _out({"F": 0.2, "Z": 0.9}), "a#good": _out({"F": 0.6, "Z": 0.1})}
    assert score_plain(pairs, out).top_worse == 1
    assert score_plain(pairs, out, focus=("F",)).top_better == 1
