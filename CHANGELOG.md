# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project aims to
follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed
- `JEV001` (preamble) no longer fires on a lead-in ending in a colon that introduces a list of conditions, steps or
  items ("Applicants must meet these conditions:"). On the benchmark's held-out half it dropped from 5 texts to 2.

### Added
- `python -m riff.bench`: compare decision models on writing that readers and editors have judged. Strunk's 1918
  bad/good pairs (public domain) scored per rule, PlainLanguage.gov before/after pairs (CC0) scored on the default
  decision-model rules, Wikipedia revisions tagged advert, peacock, weasel or fanpov against their rewrites (WikiEvolve), and Wikipedia
  Featured Article leads as a false-positive control. No label comes from a
  model; refusals and errors are counted per model, and affected texts are excluded rather than scored. `--split`
  tunes on a fixed dev half and reports on the test half; `--repeats` runs each model again to show its variance.
- Spoken formats. New document types `speech` (keynotes, town halls, a presenter's talk track) and
  `voiceover` (narration for a product demo or webinar). `JEV001` preamble, `JEV112` greeting and `CLR001`
  long sentence step aside for them; `CLR016` (25-word spoken sentence), `RIF011` (URLs, "e.g." and
  "see below" a listener cannot hear), `JEV680` too dense to hear, `JEV681` narrates the screen (voiceover)
  and `JEV682` no takeaway (off by default) apply to them, and `JEV602` undefined term now covers them.
  Also `JEV683` reads the slide (speech), `JEV684` stiff for speech, `JEV685` numbers too precise to hear,
  and `CLR017` over target length (off by default; set `target-minutes`, `speaking-wpm` defaults to 150, or
  `--target-minutes`).

## [0.3.0] - 2026-11-11

The first PyPI release since 0.1.0: the publish job for the 0.2.0 tag was cancelled before it ran, so
`pip install riff-lint` has installed 0.1.0. This release also carries everything listed under 0.2.0.

### Added
- OpenAI Decisions API support: `--model openai:gpt-6-luna` (reads `OPENAI_API_KEY`, and
  `OPENAI_BASE_URL` to override the host). Yes/no rules are sent as `predicate` questions and the
  document-type classifier as a `choice` question. Thresholds are still tuned to Jev.
- Structure rules. Hard norms from the Google and APA style guides: `RIF006` heading hierarchy (skipped
  levels, lone subsection, second h1), `RIF007` heading form (numbered, linked or emoji headings),
  `RIF008` changelog shape (Keep a Changelog), `RIF009` single-item list. Statistics: `CLR008` uniform
  section size and `CLR009` overlong paragraph (both off by default, they did not separate human from AI
  writing), `CLR010` bold density, `CLR011` wall of text, `CLR012` slide load (off by default).
- Rhythm rules for polished AI prose that has no classic tropes: `CLR004` repeated contrast frame
  ("instead of", "rather than", "not just X, but Y"), `CLR005` uniform sentence length, and `CLR006`
  uniform paragraph length, plus `CLR007` paragraphs that keep closing on a "So…" or "which is why…"
  takeaway. Thresholds are calibrated on public human technical posts.
- `JEV013` uniform front-loading: AI drafts state the point in the first sentence of nearly every
  paragraph, human posts do not. It is the first aggregate Jev rule: the block question is asked of every
  paragraph and the document is flagged once (`share_below`).
- Rules ported from the [declauding](https://github.com/oaustegard/claude-skills) register (Austegard,
  MIT). All are **off by default** until they are probed against the live model and benched; enable them
  with `--extend-select`. Each Jev question carries the register's "earned when" case as `not_for`.
  - The draft's point: `JEV012` no-discernible-point (a reader could not say what the piece wants them to
    know) and `JEV014` contents-list-standfirst ("X, plus the part the docs skip").
  - Flat certainty, the register of the fastest-growing cluster of GitHub PR descriptions (0.70% of early
    2025, 39.5% of August 2026, in Louis Abraham's load-bearing corpus): `JEV309` certainty-adverb
    ("plainly", "provably"), `JEV310` verification-compound ("byte-identical", "re-derived"), `JEV311`
    juridical-register ("refuses", "carve-out"), `JEV312` privative-coinage ("ungated", "vacuous"),
    `JEV209` exhaustive-negation, and `CLR013` flat-certainty-register, the cluster's top-150 vocabulary
    per 100 words (a register locator, not an authorship detector).
  - Compressed syntax (Clark, Martin & Mahowald): `JEV405` noun-stack, `JEV406` verbed-noun, `JEV407`
    dropped-that, `JEV408` distant-verb.
  - Staging and substance: `JEV113` stranded-auxiliary ("The tool died; the data didn't."), `JEV114`
    welded-epigram, `JEV115` spec-ese, `JEV210` totalizing-designation ("that's the whole point"), `JEV211`
    retroactive-significance ("that's why X mattered"), `JEV212` speculative-gap-filling, and `JEV603`
    diff-anchored-docs (documentation that narrates the change instead of the current state).
  - Headings in docs and posts: `JEV704` verdict-heading (coy, thesis-shaped, or "X is dead") and `JEV705`
    abstract-heading ("Spawn availability"). Decks keep `JEV701`, which wants claims.
  - Counting checks: `CLR014` echoed-skeleton (adjacent sentences on one word-for-word template), `CLR015`
    anaphora-run (three sentences or clauses opening on the same two words), and `RIF010` predicate-hyphen
    ("the team is cross-functional", flagged at two or more). The repetition checks skip documentation,
    release notes, notes, resumes, decks, poems and scripts.
- `riff --compare SOURCE REWRITE` checks that an edit kept every claim: numbers, names, quotations, code
  and link targets lost or invented, and lost superlative, scope, negation and hedge constructions. Exit `1`
  on a finding; `--waive TOKEN` for rephrasings. Ported from declauding's `declaude_diff.py`.
- A false-positive budget: `tests/test_false_positives.py` requires every offline rule, on or off by
  default, to report nothing on the clean controls in `tests/fixtures/human/` and on the Python standard
  library's own docstrings.
- `scripts/probe_rules.py` prints a Jev rule's probability on its own examples and on a plain control, the
  probe CONTRIBUTING asks for before a rule is turned on.
- `scripts/bench_structure.py` benchmarks rules over a labelled human/AI corpus.

### Fixed
- Main-content extraction crashed on nested elements with chrome roles.
- README: install from PyPI (`riff-lint`); the repository is public; document the OpenAI Decisions API
  backend, the `extend-ignore`, `classify`, `type` and `jev-concurrency` settings, and the flags the usage
  list left out; the by-type source table is now generated from the rules, so it lists only sources a
  rule cites. The example `riff.toml` no longer names a `WRD` rule prefix that does not exist.

## [0.2.0] - 2026-10-05

### Added
- **Documents are read as a hierarchy**: document > sections > titles and blocks > sentences.
  Markdown, HTML and Word headings nest into sections; a deck's slides are its sections, with the
  slide title as the section title and speaker notes inside it. Every rule declares the level it
  judges (`scope`: `sentence`, `block`, `title`, `section`, `document`), and Jev makes one call per
  unit at that level. Document-scope rules choose a `view`: the prose, the outline of titles, or each
  section's title with its opening line. `riff --outline FILE` prints the hierarchy as riff reads it.
- Narrative rules on the new levels: `JEV701` label-title (a slide title naming a topic instead of
  a claim), `JEV702` title-not-delivered (a section's body doesn't support its title), `JEV711`
  ghost-deck (a deck's titles, read alone, don't tell its argument), `JEV703` two-points-one-slide
  (opt-in), and `RIF005` out-of-order-parts, a static check for a numbered step or part that comes
  after a later one -- comparing numbers is arithmetic, so it stays in code.
- A `presentation` document type. A `.pptx` gets it from its format, with no classification call;
  `JEV001`, `JEV010`, `JEV111` and `JEV112` skip it, since an agenda, a cover's presenter-and-date
  line and a "Thank you" close are deck conventions, not tells.
- `jev-min-words` / `--jev-min-words`: the shortest paragraph or sentence sent to Jev. Defaults to 8,
  and 4 for `.pptx`, where three quarters of the text blocks are under eight words. Blocks under eight
  words are asked only the rules marked `fragments` (word choice, inflated stakes, vague
  abstraction); discourse rules need full paragraphs.
- Slide titles in decks built from text boxes (no title placeholder): the largest type on a slide, at
  least 20pt and two words, and not a display figure, is its title.
- Custom rules: `type = "regex"` (case-sensitive unless `ignore-case = true`), `case-sensitive` phrase
  rules, `blocks = "all"` to include titles and headings, and Jev custom rules at any `scope`, with
  `view` and `fragments`.
- Lint a web page by URL: `riff https://…` fetches the page and lints only its article body (largest
  `<article>`, else `<main>`, else `<body>`, minus nav/header/footer/sidebar chrome). Findings are
  labelled `block N`. HTML only; no new dependencies.
- Revision-artifact detection: flags notes about the document's own edits that leak in from a chat
  revision ("Portfolio overview (+2 companies added)", "updated to include Acme", "per your feedback").
  `RIF004` is a static check for the short badge forms in titles, bullets, and table cells, which the
  per-block Jev pass skips; `JEV011` asks Jev about longer asides ("previously this said X"). Both skip
  `release_notes` and `notes`. `static_rule` now accepts `skip_for`.

### Changed
- riff talks to its model through Pydantic AI's decision models instead of `typesafe-sdk`.
  `--model` / `model =` accepts `jev-latest` (as before), `typesafe:<name>`, and
  `system-one:<name>` for any server speaking `POST /v1/systemone` (set `SYSTEM_ONE_BASE_URL`).
  A language model is rejected: riff needs calibrated probabilities. Thresholds remain tuned to
  Jev. Transient failures (429, 5xx, transport errors) are retried three times, then counted.
  The cost estimate shows only for Jev. When a prompt exceeds a model's context window (Ollama's
  wording), riff warns with the model's limit and the largest prompt instead of failing: those
  rules did not run and the results are weaker, which is expected of small-context models.
  `JevUnavailable` is now an alias of `riff.backend.BackendUnavailable`.
- `JEV001`, `JEV010`, `JEV111` and `JEV112` skip the new `presentation` type.
- `--list-rules` and the README rule table show each rule's level; `--explain` shows its level, view,
  and type gating.

### Fixed
- `RIF001` no longer flags a pair of typographic quotes that encloses a whole block: a pull quote
  set by a layout (a slide library's statement slide wraps every quote in them), not a tell the
  writer typed; so is a block that is nothing but a quote mark (a hanging quote set as its own
  text box). Curly quotes inside a sentence are still flagged.
- Title and section rules (`JEV701`, `JEV702`, `JEV703`) skip section dividers: a section whose
  opening numbers a part ("Part 01", "Section 2", "Chapter III") or that has nothing under its
  title. A divider's title is a label by design. `Section.is_divider` exposes the test.

## [0.1.0] - 2026-09-18

### Changed
- Raised the `JEV502` (vague-abstraction) threshold to 0.85. On a corpus of real professional
  documents it was the most-fired rule and flagged concrete text, so it now triggers only on
  strong cases; egregious vagueness still fires.

### Added
- PyPI publish workflow: a GitHub release (tag `vX.Y.Z`) builds and publishes to PyPI via Trusted Publishing.
- Tuned rules from a full per-type dogfood: `JEV304` (promotional) skips ad-copy types where
  selling is the point; `JEV207` (boilerplate) and `JEV502` (abstraction) skip terse genres
  (notes, SMS, chat, script) and no longer flag conventional sign-offs or functional lines.
  Cleared the false positives this surfaced on riff's own README (35 to 1).
- Calibrated the documentation rules against riff's own README (dogfooding): `JEV601` and
  `JEV602` are now opt-in (they over-fired on real docs), `JEV001` skips `documentation`, and
  `samples/types/` now holds a neutral public example of every supported document type.
- Type-specific rules mined from seminal style texts (JEV601-JEV670): task orientation and
  undefined terms (docs), buried conclusion (report/memo), editorializing (news), feature-not-
  benefit (marketing), on-the-nose dialogue (script), forced rhyme (poem), vague changelog entry
  (release notes), and weak resume bullets. Each cites its source(s); the README maps sources by type.
- Document-type classification: riff detects the kind of writing (email, memo, SMS, essay,
  blog post, report, and ~20 more) with one Jev pass, and rules can gate on it via
  `applies_to` / `skip_for`. New `JEV112` flags a greeting or sign-off outside an email or
  letter. Force the type with `--type`, or turn classification off with `--no-classify`;
  custom rules can gate on type too.
- Test-quality pass: broader unit coverage (extraction for every format, reporter,
  text metrics, rule-registry helpers, and offline `jev` helpers), a 90% coverage
  floor enforced in CI, and a mutmut mutation-testing setup with docs.

### Fixed
- The summary no longer reports "All checks passed" when Jev requests failed; a
  keyless-or-errored run with zero findings is now flagged as incomplete.

### Added
- Generic message-level rules: `JEV010` formulaic (template) structure, `JEV111`
  canned low-pressure sign-off, `JEV207` interchangeable boilerplate, and `JEV208`
  faux-personalization. These catch AI-shaped outreach that is clean sentence by
  sentence.
- Document-scope Jev rules: a rule can be asked once over the whole text (`scope =
  "document"`), not just per paragraph.
- Custom rules: define your own `[[custom_rules]]` in `riff.toml` (a Jev question or
  a list of banned phrases) without touching the codebase. Firm- or domain-specific
  checks live here; the built-in rules stay generic.
- Initial release: a prose linter with ruff-style rule codes over Markdown, plain
  text, HTML, Word (`.docx`), and PowerPoint (`.pptx`).
- 48 rules: 42 semantic rules answered by TypeSafe's Jev model and 6 deterministic
  code rules (glyphs, structure, and clarity metrics).
- Rule sources: [tropes.fyi](https://tropes.fyi/tropes-md) AI-writing tells,
  Williams' *Style: Lessons in Clarity and Grace*, and Strunk & White's
  *The Elements of Style*.
- Configuration via `riff.toml` or `[tool.riff]` with ruff-style
  `select`/`ignore`/`extend-select`, per-rule Jev thresholds, and metric limits.
- CLI: `--list-rules`, `--explain CODE`, `--no-jev`, `--format json`,
  `--debug-jev`, and both `riff FILE` and `riff -f FILE` forms.
