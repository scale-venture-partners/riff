"""Document-type gating: the pure rule_applies matrix, type validation, and result records."""

from __future__ import annotations

from dataclasses import replace

from riff.doctype import DOC_TYPES, SPOKEN_TYPES, TYPE_NAMES, UNRESOLVED, forced, is_valid_type
from riff.rules import load_rules
from riff.rules.base import REGISTRY, rule_applies

load_rules()


def _rule(**kw):
    base = REGISTRY["JEV001"]
    return replace(base, **kw)


def test_plain_rule_runs_for_any_type_and_unknown():
    r = _rule(applies_to=(), skip_for=())
    for t in ("email", "memo", "sms", None):
        assert rule_applies(r, t) is True


def test_skip_for_suppresses_only_listed_types():
    r = _rule(skip_for=("email", "letter"))
    assert rule_applies(r, "email") is False
    assert rule_applies(r, "letter") is False
    assert rule_applies(r, "memo") is True
    assert rule_applies(r, "sms") is True


def test_applies_to_restricts_to_listed_types():
    r = _rule(applies_to=("email",))
    assert rule_applies(r, "email") is True
    assert rule_applies(r, "memo") is False


def test_unknown_type_runs_everything_even_gated_rules():
    # No silent drop: an unresolved type runs applies_to and skip_for rules alike.
    assert rule_applies(_rule(applies_to=("email",)), None) is True
    assert rule_applies(_rule(skip_for=("email",)), None) is True


def test_skip_for_wins_over_applies_to():
    r = _rule(applies_to=("email", "memo"), skip_for=("memo",))
    assert rule_applies(r, "email") is True
    assert rule_applies(r, "memo") is False


def test_type_validation_and_names():
    assert is_valid_type("email")
    assert not is_valid_type("banana")
    assert "email" in TYPE_NAMES and "memo" in TYPE_NAMES
    assert set(TYPE_NAMES) == set(DOC_TYPES)


def test_doc_type_result_sources():
    assert UNRESOLVED.source == "unresolved" and UNRESOLVED.type is None
    f = forced("memo")
    assert f.type == "memo" and f.source == "forced" and f.confidence is None


def test_greeting_rule_is_type_gated():
    g = REGISTRY["JEV112"]
    assert g.skip_for == ("email", "letter", "presentation", "speech", "voiceover"), \
        "a deck cover's presenter line and a speaker's opening are not greetings"
    assert g.scope == "document"
    assert rule_applies(g, "email") is False
    assert rule_applies(g, "memo") is True


def test_report_shows_and_serializes_doc_type():
    import io
    import json

    from riff.doctype import DocTypeResult
    from riff.engine import LintResult
    from riff.extract import extract_markdown
    from riff.report import render_json, render_text

    doc = extract_markdown("Hi Sam, please ship it. Thanks, Alex.")
    forced_res = LintResult(document=doc, findings=[], jev_stats={}, doc_type=forced("memo"))
    buf = io.StringIO()
    render_text([forced_res], stream=buf)
    assert "type: memo (forced)" in buf.getvalue()

    classified = LintResult(document=doc, findings=[], jev_stats={},
                            doc_type=DocTypeResult(type="email", confidence=0.9, source="classified"))
    jbuf = io.StringIO()
    render_json([classified], stream=jbuf)
    payload = json.loads(jbuf.getvalue())
    assert payload[0]["doc_type"] == "email"
    assert payload[0]["doc_type_source"] == "classified"


def test_unresolved_type_not_printed():
    import io

    from riff.engine import LintResult
    from riff.extract import extract_markdown
    from riff.report import render_text

    doc = extract_markdown("Plain body text here.")
    buf = io.StringIO()
    render_text([LintResult(document=doc, findings=[])], stream=buf)  # default UNRESOLVED
    assert "type:" not in buf.getvalue()


def test_form_specific_rules_registered_and_gated():
    # The mined JEV6xx rules exist, cite a source, and are gated to their document type.
    expected = {
        "JEV601": ("documentation",),
        "JEV610": ("report", "memo"),
        "JEV620": ("article", "press_release"),
        "JEV630": ("marketing_copy", "product_description"),
        "JEV660": ("release_notes",),
        "JEV670": ("resume",),
    }
    for code, types in expected.items():
        r = REGISTRY[code]
        assert r.applies_to == types
        assert r.source  # a citation is present
        assert rule_applies(r, types[0]) is True
        assert rule_applies(r, "sms") is False        # not its type
        assert rule_applies(r, None) is True          # unresolved runs everything


def test_doc_rules_recalibrated_defaults():
    # The documentation rules over-fired on real docs, so they are opt-in; preamble skips docs.
    assert REGISTRY["JEV601"].default is False
    assert REGISTRY["JEV602"].default is False
    assert "documentation" in REGISTRY["JEV001"].skip_for


def test_type_samples_extract_and_are_plausible():
    # Guard the committed per-type sample docs: each must parse to prose.
    from pathlib import Path

    from riff.extract import extract

    sample_dir = Path(__file__).resolve().parent.parent / "samples" / "types"
    files = sorted(sample_dir.iterdir())
    assert len(files) >= 22
    for f in files:
        doc = extract(f)
        assert doc.word_count > 3, f


def test_promotional_and_terse_gating():
    # Promotional language is expected in ad copy; boilerplate/abstraction rules skip terse genres.
    assert set(REGISTRY["JEV304"].skip_for) >= {"marketing_copy", "product_description", "social_post"}
    assert rule_applies(REGISTRY["JEV304"], "marketing_copy") is False
    assert rule_applies(REGISTRY["JEV304"], "essay") is True
    for code in ("JEV207", "JEV502"):
        assert "notes" in REGISTRY[code].skip_for
        assert "script" in REGISTRY[code].skip_for
        assert rule_applies(REGISTRY[code], "notes") is False


def test_spoken_types_are_known_types():
    assert SPOKEN_TYPES == ("speech", "voiceover")
    for t in SPOKEN_TYPES:
        assert is_valid_type(t)


def test_page_rules_step_aside_for_spoken_types():
    # Signposting and greetings are normal when speaking; CLR016 replaces CLR001's written limit.
    for code in ("JEV001", "JEV112", "CLR001"):
        for t in SPOKEN_TYPES:
            assert rule_applies(REGISTRY[code], t) is False, (code, t)
    assert rule_applies(REGISTRY["CLR001"], "essay") is True


def test_spoken_rules_gated_and_cited():
    for code, types in {"JEV680": SPOKEN_TYPES, "JEV681": ("voiceover",), "JEV682": SPOKEN_TYPES,
                        "CLR016": SPOKEN_TYPES, "RIF011": SPOKEN_TYPES, "JEV683": ("speech",),
                        "JEV684": SPOKEN_TYPES, "JEV685": SPOKEN_TYPES, "CLR017": SPOKEN_TYPES}.items():
        r = REGISTRY[code]
        assert r.applies_to == types
        assert r.source
        assert rule_applies(r, "memo") is False
        assert rule_applies(r, None) is True
    assert REGISTRY["JEV682"].default is False
    assert REGISTRY["CLR017"].default is False
    assert rule_applies(REGISTRY["JEV681"], "speech") is False


def _lint_spoken(text: str, doc_type: str):
    from riff.engine import lint_document
    from riff.extract import extract_markdown
    from riff.settings import Settings

    settings = Settings(jev=False)
    settings.forced_type = doc_type
    return {f.code for f in lint_document(extract_markdown(text), settings).findings}


def test_long_spoken_sentence_and_eye_only_text_flagged_offline():
    long_one = " ".join(["word"] * 30) + "."
    codes = _lint_spoken(long_one + " See the table below, e.g. https://example.com/plans.", "voiceover")
    assert {"CLR016", "RIF011"} <= codes
    assert "CLR001" not in _lint_spoken(" ".join(["word"] * 50) + ".", "speech")
    # The same text typed as an essay keeps the written-prose limit and skips the spoken rules.
    assert _lint_spoken(" ".join(["word"] * 50) + ".", "essay") >= {"CLR001"}
    assert not ({"CLR016", "RIF011"} & _lint_spoken(long_one + " See the table below.", "essay"))


def test_clean_spoken_sample_has_no_offline_findings():
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent / "samples" / "types"
    for name, t in (("voiceover.md", "voiceover"), ("speech.md", "speech")):
        codes = _lint_spoken((root / name).read_text(), t)
        assert not ({"CLR016", "RIF011"} & codes), (name, codes)


def test_over_target_length_needs_a_target():
    from riff.engine import lint_document
    from riff.extract import extract_markdown
    from riff.settings import Settings

    text = " ".join(["word."] * 300)  # two minutes at 150 wpm
    doc = extract_markdown(text)

    def codes(**kw):
        s = Settings(jev=False, extend_select=("CLR017",), **kw)
        s.forced_type = "voiceover"
        return {f.code for f in lint_document(doc, s).findings}

    assert "CLR017" not in codes()
    assert "CLR017" not in codes(target_minutes=3)
    assert "CLR017" in codes(target_minutes=1)
    assert "CLR017" not in codes(target_minutes=1, speaking_wpm=400)
