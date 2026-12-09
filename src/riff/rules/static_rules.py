"""Static rules — the residue that Jev genuinely cannot do.

Everything judgment-based lives in jev_rules.py. What stays here is only:
  - exact glyphs Jev never sees, because it is handed normalized text (curly quotes, arrows);
  - structural facts that live in markup, not prose (bold-first bullets);
  - capitalization, an exact character property (Title Case headings);
  - cross-block comparison Jev cannot do in a per-block question (duplicate paragraphs);
  - arithmetic Jev is documented not to do reliably (sentence length, reading grade);
  - short fixed-shape badges ("(+2 companies added)") in titles and bullets, which the per-block Jev pass
    skips because it ignores headings and blocks under eight words.

These are exact or numeric, not fragile pattern-matching, so regex/parsing is the right tool.

Codes: RIF0xx typography/structure, CLR0xx clarity metrics.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from riff.doctype import SPOKEN_TYPES
from riff.extract import Document
from riff.rules.base import Finding, finding, regex_matches, snippet_of, static_rule
from riff.textutil import split_sentences, word_count, words

if TYPE_CHECKING:
    from riff.settings import Settings

TROPES = "tropes.fyi"
WILLIAMS = "Williams, Style: Lessons in Clarity and Grace"

# ---------------------------------------------------------------- typography / structure (RIF0xx)

# Arrows and smart quotes only; dashes are excluded because a dash's meaning (range vs dramatic pause)
# is a judgment, which belongs to Jev.
_DECORATIVE = re.compile(r"[‘’“”→←⇒⇨➡]")
_GLYPH_NAME = {
    "‘": "‘ curly quote", "’": "’ curly quote", "“": "“ curly quote", "”": "” curly quote",
    "→": "→ arrow", "←": "← arrow", "⇒": "⇒ arrow", "⇨": "⇨ arrow", "➡": "➡ arrow",
}


# A pair of typographic quotes enclosing a whole block is a pull quote -- a slide's
# statement, a blockquote set by a layout -- not a tell the writer typed.
_PULL_QUOTE = re.compile(r"^\s*([\u201c\u2018])[^\u201c\u201d]*([\u201d\u2019])\s*$", re.S)


def _pull_quote_marks(text: str) -> set[int]:
    """Positions of quote marks that are layout, not writing: the pair enclosing a whole
    block, or a block that is nothing but quote marks (a hanging quote set as its own box)."""
    if text.strip() and not text.strip("\u201c\u201d\u2018\u2019 \n"):
        return {i for i, ch in enumerate(text) if ch in "\u201c\u201d\u2018\u2019"}
    m = _PULL_QUOTE.match(text)
    return {m.start(1), m.start(2)} if m else set()


@static_rule("RIF001", "decorative-unicode", "Curly quotes or arrows (glyphs Jev can't see)",
             category="Formatting", source=TROPES,
             explanation="Typing in a plain editor produces straight quotes and ASCII arrows. Curly quotes and → are a tell. "
             "This is an exact glyph check because the model is given normalized text and never sees the character. "
             "A pair of quotes enclosing a whole block is a pull quote a layout set, and is not flagged.",
             examples=("Input → Processing → Output", "“smart quotes”"))
def decorative_unicode(doc: Document, settings: Settings) -> list[Finding]:
    out = []
    for block in doc.prose + doc.headings:
        for m, line, col in regex_matches(block, _DECORATIVE):
            if m.start() in _pull_quote_marks(m.string):
                continue
            out.append(finding("RIF001", doc, block, f"decorative unicode ({_GLYPH_NAME.get(m.group(0), m.group(0))})",
                               line=line, col=col, snippet=snippet_of(m.string, m.start())))
    return out


@static_rule("RIF002", "title-case-heading", "Heading capitalizes every word",
             category="Formatting", source=TROPES,
             explanation="Capitalize only the first word and proper nouns. Title Case On Every Word is an AI tell. "
             "Capitalization is an exact character property, so it stays a code check.",
             examples=("Understanding The Impact Of Modern Technology",), scope="document")
def title_case(doc: Document, settings: Settings) -> list[Finding]:
    minor = {"a", "an", "the", "and", "or", "but", "for", "nor", "of", "to", "in", "on", "at", "by",
             "vs", "via", "with", "as", "is"}
    out = []
    for h in doc.headings:
        toks = words(h.text)
        lowerable = [t for t in toks if t.lower() not in minor and not t.isupper()]
        if len(toks) >= 4 and len(lowerable) >= 3 and all(t[:1].isupper() for t in lowerable):
            out.append(finding("RIF002", doc, h, "heading is Title Case; use sentence case"))
    return out


@static_rule("RIF003", "bold-first-bullets", "Most list items open with a bold lead-in",
             category="Formatting", source=TROPES,
             explanation="Bolding the first phrase of every bullet is a hallmark of AI docs. It lives in markup, "
             "which the model does not see, so it stays a structural check.",
             examples=("**Security**: environment-based config",), scope="document")
def bold_bullets(doc: Document, settings: Settings) -> list[Finding]:
    items = [b for b in doc.blocks if b.kind == "list_item"]
    bold = [b for b in items if b.bold_lead]
    if len(items) >= 3 and len(bold) / len(items) >= 0.6:
        return [finding("RIF003", doc, b, f"bold lead-in on {len(bold)}/{len(items)} list items") for b in bold]
    return []


_CHANGE = r"(?:added|removed|dropped|updated|revised|edited|expanded|extended|amended|corrected)"
_REVISION_NOTE = re.compile(
    r"[(\[]\s*\+\s*\d+[^)\]]*?\b" + _CHANGE + r"\b[^)\]]*[)\]]"  # (+2 companies added)
    r"|[(\[]\s*" + _CHANGE + r"\s+(?:to|per|with|after|following|based\s+on|for)\b[^)\]]*[)\]]"  # (updated to include X)
    r"|[(\[]\s*now\s+(?:includes|shows|reflects|covers)\b[^)\]]*[)\]]"
    r"|\b(?:per|as\s+per)\s+(?:your|the)\s+(?:feedback|request|comments?)\b"
    r"|\bas\s+(?:you\s+)?requested\b|\bat\s+your\s+request\b"
    r"|^\s*" + _CHANGE + r"\s*:\s*(?:added|removed|dropped|now|to|per|as)\b",  # "Updated: removed the table"
    re.IGNORECASE | re.MULTILINE,
)


@static_rule("RIF004", "revision-badge", "Note about an edit (\"+2 added\", \"updated to include\") left in the text",
             category="Composition", source="Observed in AI-edited slides and docs", skip_for=("release_notes", "notes"),
             explanation="A revision requested in chat leaks into the document as a badge or aside about what changed, "
             "so the final reader gets notes that only the requester understands. State the content, not the edit. "
             "This catches short fixed-shape forms in titles, bullets, and table cells, which the per-block "
             "semantic pass (JEV011) does not see.",
             examples=("Portfolio overview (+2 companies added)", "Revenue by segment (updated to include Acme)"))
def revision_badge(doc: Document, settings: Settings) -> list[Finding]:
    out = []
    for block in doc.blocks:
        for m, line, col in regex_matches(block, _REVISION_NOTE):
            out.append(finding("RIF004", doc, block, f"note about an edit ('{m.group(0).strip()}'); state the content instead",
                               line=line, col=col, snippet=snippet_of(m.string, m.start())))
    return out


# A numbered part named where a reader keeps their place: a title, or the first words under it (a
# deck's eyebrow, "STEP 6: HOOKS"). Ranges ("Steps 5-8") count from their first number.
_PART_MARKER = re.compile(
    r"\b(steps?|parts?|chapters?|phases?|stages?|modules?|lessons?|weeks?|days?)\s+(\d{1,3})\b"
    r"(?:\s*(?:\u2013|\u2014|-|to|and|&)\s*(\d{1,3})\b)?",
    re.IGNORECASE,
)
_MARKER_OPENING_WORDS = 8


@static_rule("RIF005", "out-of-order-parts", "A numbered step or part comes after a later one",
             category="Narrative", source="Minto, The Pyramid Principle", scope="section",
             explanation="Steps, parts, phases and chapters are a promise about order. When section titles or the "
             "line opening them (a deck's eyebrow) number their parts, a section that returns to an earlier "
             "number after a later one -- step 5 after step 6 -- breaks the sequence a reader is following. "
             "Comparing numbers is arithmetic, which the model does not do reliably, so it stays in code. A "
             "deliberate recap will be flagged too; say so in its title.",
             examples=("Slide 10 'Step 6: hooks', then slide 16 'Steps 5-6: check and gate'",))
def out_of_order_parts(doc: Document, settings: Settings) -> list[Finding]:
    out = []
    furthest: dict[str, tuple[int, str]] = {}  # kind -> (highest number so far, where)
    for section in doc.walk_sections():
        if section.title is None:
            continue
        opening = " ".join(section.body_text.split()[:_MARKER_OPENING_WORDS])
        m = _PART_MARKER.search(f"{section.title.text} {opening}")
        if m is None:
            continue
        kind, number = m.group(1).lower().rstrip("s"), int(m.group(2))
        seen = furthest.get(kind)
        if seen is not None and number < seen[0]:
            out.append(finding("RIF005", doc, section.title,
                               f"{m.group(0)} comes after {kind} {seen[0]} ({seen[1]})",
                               snippet=snippet_of(section.title.text)))
        if seen is None or number > seen[0]:
            furthest[kind] = (number, section.label)
    return out


# ---------------------------------------------------------------- clarity metrics (CLR0xx)


@static_rule("CLR001", "long-sentence", "Sentence longer than the configured word limit",
             category="Clarity", source=WILLIAMS,
             explanation="Williams, Lesson 9: long sentences lose the reader. Default limit 45 words (max_sentence_words). "
             "This is arithmetic, which the model does not do reliably, so it stays in code.",
             examples=(), scope="document", skip_for=SPOKEN_TYPES)
def long_sentence(doc: Document, settings: Settings) -> list[Finding]:
    limit = settings.max_sentence_words
    out = []
    for block in doc.prose:
        # Skip citation/link dumps: a run of '·'-separated links is not a sentence.
        if block.text.count("·") >= 2 or block.text.count("](http") >= 2:
            continue
        for s in split_sentences(block.text):
            n = word_count(s.text)
            if n > limit:
                out.append(finding("CLR001", doc, block, f"sentence is {n} words (limit {limit})", snippet=snippet_of(s.text)))
    return out


@static_rule("CLR002", "hard-to-read", "Paragraph reading grade above the configured level",
             category="Clarity", source=WILLIAMS, default=False,
             explanation="Flesch–Kincaid grade over the limit (default 14, max_reading_grade). Arithmetic, so it stays in code.",
             examples=(), scope="document")
def hard_to_read(doc: Document, settings: Settings) -> list[Finding]:
    from riff.textutil import flesch_kincaid_grade

    limit = settings.max_reading_grade
    out = []
    for block in doc.prose:
        if block.word_count < 40 or block.text.count("·") >= 2:
            continue
        grade = flesch_kincaid_grade(block.text)
        if grade is not None and grade > limit:
            out.append(finding("CLR002", doc, block, f"reading grade {grade:.0f} (limit {limit:.0f})"))
    return out


@static_rule("CLR003", "duplicate-paragraph", "Paragraph repeated near-verbatim elsewhere",
             category="Composition", source=TROPES,
             explanation="Repeating whole paragraphs is a giveaway of unedited output. It needs comparison across the "
             "whole document, which a per-block model question cannot do, so it stays in code.",
             examples=(), scope="document")
def duplicate_paragraph(doc: Document, settings: Settings) -> list[Finding]:
    seen: dict[str, object] = {}
    out = []
    for block in doc.prose:
        if block.word_count < 8:
            continue
        key = " ".join(w.lower() for w in words(block.text))
        if key in seen:
            out.append(finding("CLR003", doc, block, f"duplicates the paragraph at {seen[key].location()}"))
        else:
            seen[key] = block
    return out


# ---------------------------------------------------------------- rhythm metrics (CLR004-006)

STYLOMETRY = "Desaire et al. 2023 (PMC10328544); Wikipedia, Signs of AI writing"

# Calibrated on 43 human technical posts (pre-2022) and 16 AI drafts: human sentence-length CV 0.46-1.02 and
# paragraph-length CV 0.40-1.28; no human post trips any limit here. AI drafts: 0.41-0.72 and 0.30-0.57.
_MIN_SENTENCES, _MIN_SENTENCE_CV = 25, 0.45
_MIN_PARAGRAPHS, _MIN_PARAGRAPH_CV = 8, 0.40
_MIN_CONTRASTS, _MAX_CONTRASTS_PER_1000 = 3, 2.5

_CONTRAST = re.compile(
    r"\b(?:instead of|rather than|not (?:only|just) [^.;]{1,60}?,? but|not [^.;,]{1,40}, but)\b", re.I)


def _is_link_dump(text: str) -> bool:
    return text.count("·") >= 2 or text.count("](http") >= 2


def _cv(values: list[int]) -> float:
    mean = sum(values) / len(values)
    return (sum((v - mean) ** 2 for v in values) / len(values)) ** 0.5 / mean


@static_rule("CLR004", "repeated-contrast-frame", "Leans on 'X instead of Y' / 'not X but Y' framing",
             category="Composition", source=f"{TROPES}; Wikipedia, Signs of AI writing",
             explanation="One contrast frame is fine; a post that keeps defining its points against an alternative "
             "('instead of', 'rather than', 'not just X, but Y') reads as generated. Counted per 1,000 words, "
             "so it stays in code.",
             examples=("We open one PR per epic instead of many. A reviewer sees one unit instead of fragments.",),
             scope="document")
def repeated_contrast_frame(doc: Document, settings: Settings) -> list[Finding]:
    prose = [b for b in doc.prose if not _is_link_dump(b.text)]
    total = sum(b.word_count for b in prose)
    hits = [(b, m) for b in prose for m in _CONTRAST.finditer(b.text)]
    if total == 0 or len(hits) < _MIN_CONTRASTS or len(hits) * 1000 / total <= _MAX_CONTRASTS_PER_1000:
        return []
    rate = len(hits) * 1000 / total
    return [finding("CLR004", doc, b, f"contrast frame #{i} of {len(hits)} ({rate:.1f} per 1,000 words)",
                    snippet=snippet_of(b.text[max(0, m.start() - 30): m.end() + 30]))
            for i, (b, m) in enumerate(hits, 1)]


@static_rule("CLR005", "uniform-sentence-length", "Sentence lengths are unusually even",
             category="Composition", source=STYLOMETRY,
             explanation="Human prose mixes short and long sentences; generated prose clusters in a narrow band. "
             "Flags a coefficient of variation of sentence length below 0.45 over at least 25 sentences.",
             examples=(), scope="document")
def uniform_sentence_length(doc: Document, settings: Settings) -> list[Finding]:
    lengths = [word_count(s.text) for b in doc.prose if not _is_link_dump(b.text) for s in split_sentences(b.text)]
    lengths = [n for n in lengths if n > 0]
    if len(lengths) < _MIN_SENTENCES:
        return []
    cv = _cv(lengths)
    if cv >= _MIN_SENTENCE_CV:
        return []
    return [finding("CLR005", doc, doc.prose[0],
                    f"sentence-length variation {cv:.2f} over {len(lengths)} sentences (human prose 0.5-1.0)")]


@static_rule("CLR006", "uniform-paragraph-length", "Paragraph lengths are unusually even",
             category="Composition", source=STYLOMETRY,
             explanation="Human paragraphs vary more in length than generated ones. Flags a coefficient of variation "
             "of paragraph length below 0.40 over at least 8 paragraphs of 15+ words.",
             examples=(), scope="document")
def uniform_paragraph_length(doc: Document, settings: Settings) -> list[Finding]:
    blocks = [b for b in doc.prose if b.word_count >= 15 and not _is_link_dump(b.text)]
    if len(blocks) < _MIN_PARAGRAPHS:
        return []
    cv = _cv([b.word_count for b in blocks])
    if cv >= _MIN_PARAGRAPH_CV:
        return []
    return [finding("CLR006", doc, blocks[0],
                    f"paragraph-length variation {cv:.2f} over {len(blocks)} paragraphs (human prose 0.4-1.3)")]


# Paragraphs of 3+ sentences whose last sentence opens with a conclusion word or says "which is why".
# Public human technical posts: 0-3% of paragraphs; an AI-written draft: 21%.
_CLOSER_CUE = re.compile(r"^(?:so|both|each|every)\b|\b(?:which|that|this) is why\b", re.I)
_MIN_CLOSER_PARAGRAPHS, _MIN_CLOSER_SHARE, _MIN_CLOSER_HITS = 6, 0.15, 3


@static_rule("CLR007", "conclusion-closers", "Paragraphs keep closing on a 'So…' / 'which is why…' takeaway",
             category="Composition", source="Wikipedia, Signs of AI writing (section summaries); tropes.fyi",
             explanation="Closing a paragraph on a tidy takeaway is fine once. When 15% or more of paragraphs end on "
             "a sentence that opens 'So', 'Both', 'Each', 'Every' or says 'which is why', the habit reads as "
             "generated. A Jev judgment of the same idea did not separate human from AI posts, so this is a "
             "narrow cue count.",
             examples=("Both paths end at the same gate, which is why its speed matters on either one.",),
             scope="document")
def conclusion_closers(doc: Document, settings: Settings) -> list[Finding]:
    paragraphs = []
    for block in doc.prose:
        sentences = split_sentences(block.text)
        if len(sentences) >= 3 and block.word_count >= 40 and not _is_link_dump(block.text):
            paragraphs.append((block, sentences[-1].text))
    hits = [(b, last) for b, last in paragraphs if _CLOSER_CUE.search(last)]
    if len(paragraphs) < _MIN_CLOSER_PARAGRAPHS or len(hits) < _MIN_CLOSER_HITS:
        return []
    share = len(hits) / len(paragraphs)
    if share < _MIN_CLOSER_SHARE:
        return []
    return [finding("CLR007", doc, b, f"closing sentence is a takeaway ({len(hits)} of {len(paragraphs)} paragraphs)",
                    snippet=snippet_of(last)) for b, last in hits]


# ---------------------------------------------------------------- spoken formats

# Said at about 150 words a minute, 25 words is ten seconds without a breath.
_SPOKEN_SENTENCE_LIMIT = 25


@static_rule("CLR016", "long-spoken-sentence", "Sentence too long to say in one breath",
             category="Clarity", source="Noonan, On Speaking Well; Block, Sound Reporting (NPR)",
             applies_to=SPOKEN_TYPES, scope="document",
             explanation="Spoken sentences run shorter than written ones: past about 25 words (ten seconds at "
             "a normal pace) a speaker runs out of breath and a listener loses the start. The 25-word limit is "
             "riff's heuristic, not a figure from the sources, which agree on short, plain sentences. It "
             "replaces CLR001's limit for speeches and voiceovers.",
             examples=())
def long_spoken_sentence(doc: Document, settings: Settings) -> list[Finding]:
    out = []
    for block in doc.prose:
        for s in split_sentences(block.text):
            n = word_count(s.text)
            if n > _SPOKEN_SENTENCE_LIMIT:
                out.append(finding("CLR016", doc, block, f"sentence is {n} words (spoken limit {_SPOKEN_SENTENCE_LIMIT})",
                                   snippet=snippet_of(s.text)))
    return out


_PAGE_ONLY = re.compile(
    r"https?://\S+|\bwww\.\S+|\b(?:e\.g\.|i\.e\.|etc\.|viz\.)|\bsee (?:the )?(?:below|above|table|figure|appendix)\b"
    r"|\bas (?:shown|seen|listed|noted) (?:below|above)\b|\bthe (?:following|below) (?:table|list|chart)\b",
    re.I,
)


@static_rule("RIF011", "written-for-the-eye", "Spoken script uses URLs, 'e.g.', or 'see below' that cannot be heard",
             category="Formatting", source="Block, Sound Reporting (NPR); Noonan, On Speaking Well",
             applies_to=SPOKEN_TYPES,
             explanation="A listener cannot see a URL, an 'e.g.', or 'see below'. Say it the way a person would "
             "('for example', 'on the next slide'), or put the link on screen and say where to find it.",
             examples=("See the table below for details, e.g. pricing at https://example.com/plans.",))
def written_for_the_eye(doc: Document, settings: Settings) -> list[Finding]:
    out = []
    for block in doc.prose:
        m = _PAGE_ONLY.search(block.text)
        if m:
            out.append(finding("RIF011", doc, block, f"written for the eye ('{m.group(0)}'); say it so a listener can follow",
                               snippet=snippet_of(block.text)))
    return out


@static_rule("CLR017", "over-target-length", "Spoken script runs longer than the target time",
             category="Clarity", source="Practitioner voiceover guides: read aloud with a stopwatch; 130-160 words a minute",
             applies_to=SPOKEN_TYPES, scope="document", default=False,
             explanation="Estimates speaking time at speaking_wpm (default 150, inside the 130-160 range "
             "practitioner guides give) and flags a script longer than target_minutes. Off by default and "
             "silent until a target is set, because only the slot or the stage time defines 'too long'. "
             "Confirm with a real read-aloud.",
             examples=())
def over_target_length(doc: Document, settings: Settings) -> list[Finding]:
    if settings.target_minutes is None or not doc.prose:
        return []
    minutes = doc.word_count / settings.speaking_wpm
    if minutes <= settings.target_minutes:
        return []
    return [finding("CLR017", doc, doc.prose[0],
                    f"about {minutes:.1f} minutes at {settings.speaking_wpm} words a minute "
                    f"(target {settings.target_minutes:g})",
                    snippet=snippet_of(doc.prose[0].text))]
