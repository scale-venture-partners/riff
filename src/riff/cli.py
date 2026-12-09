"""riff command-line entry point."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from riff import __version__
from riff.doctype import TYPE_NAMES, is_valid_type
from riff.engine import lint_document, lint_path
from riff.extract import SUPPORTED
from riff.jev import JevUnavailable
from riff.report import render_json, render_text
from riff.rules import load_rules
from riff.rules.base import REGISTRY
from riff.settings import Settings, find_config, load_settings
from riff.web import extract_url, is_url


def _split_list(value: str | None) -> tuple[str, ...]:
    if not value:
        return ()
    return tuple(part.strip() for part in value.split(",") if part.strip())


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="riff",
        description="A small, fast prose linter. Flags AI writing tells and clarity problems with "
        "ruff-style rule codes, backed by TypeSafe's Jev model for the semantic rules.",
        epilog="Examples:\n  riff doc.md\n  riff -f report.docx --no-jev\n  riff *.md --select JEV,RIF1 --format json\n"
        "  riff --list-rules\n  riff --explain JEV001\n  riff --compare draft.md edited.md",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("paths", nargs="*", help="files or http(s) URLs to lint (.md .txt .html .docx .pptx)")
    p.add_argument("-f", "--file", action="append", default=[], metavar="FILE",
                   help="a file to lint (repeatable); same as a positional path")
    p.add_argument("--select", type=_split_list, help="only these rule codes/prefixes (comma-separated)")
    p.add_argument("--ignore", type=_split_list, help="disable these rule codes/prefixes")
    p.add_argument("--extend-select", type=_split_list, help="enable these on top of the defaults/select")
    p.add_argument("--no-jev", action="store_true", help="skip semantic (Jev) rules; static rules only")
    p.add_argument("--type", dest="doc_type", metavar="TYPE",
                   help="force the document type (e.g. email, memo, sms); skips classification, works with --no-jev")
    p.add_argument("--no-classify", action="store_true",
                   help="do not classify the document type (type-specific rules then run everywhere)")
    p.add_argument("--model", help="decision model: jev-latest, typesafe:<name>, openai:gpt-6-luna, or system-one:<name> (default from config, else jev-latest)")
    p.add_argument("--max-sentence-words", type=int, help="word limit for CLR001 (default 45)")
    p.add_argument("--target-minutes", type=float, metavar="M",
                   help="speaking-time budget for CLR014 on speeches and voiceovers (off unless set)")
    p.add_argument("--jev-min-words", type=int, metavar="N",
                   help="shortest paragraph or sentence sent to Jev (default 8; 4 for .pptx)")
    p.add_argument("--outline", action="store_true",
                   help="print each file's structure as riff reads it -- sections, titles, blocks -- and exit")
    p.add_argument("--format", choices=("text", "json"), default="text", help="output format")
    p.add_argument("--config", type=Path, help="path to a riff.toml or pyproject.toml")
    p.add_argument("--debug-jev", action="store_true",
                   help="print every Jev probability per block (to tune thresholds), even below threshold")
    p.add_argument("--compare", nargs=2, metavar=("SOURCE", "REWRITE"),
                   help="check an edit kept every claim: report numbers, names, quotes and code the rewrite lost "
                   "or invented, and lost superlative, scope, negation and hedge constructions; exit 1 if any")
    p.add_argument("--waive", action="append", default=[], metavar="TOKEN",
                   help="with --compare: ignore findings whose token contains TOKEN (repeatable)")
    p.add_argument("--list-rules", action="store_true", help="print the rule catalog and exit")
    p.add_argument("--explain", metavar="CODE", help="print one rule's full explanation and exit")
    p.add_argument("--no-color", action="store_true", help="disable ANSI color")
    p.add_argument("-q", "--quiet", action="store_true", help="findings only, no summary line")
    p.add_argument("--version", action="version", version=f"riff {__version__}")
    return p


def _apply_overrides(settings: Settings, args: argparse.Namespace) -> Settings:
    if args.select:
        settings.select = args.select
    if args.ignore:
        settings.ignore = settings.ignore + args.ignore
    if args.extend_select:
        settings.extend_select = settings.extend_select + args.extend_select
    if args.no_jev:
        settings.jev = False
    if args.model:
        settings.model = args.model
    if args.max_sentence_words is not None:
        settings.max_sentence_words = args.max_sentence_words
    if args.target_minutes is not None:
        if args.target_minutes <= 0:
            raise ValueError(f"--target-minutes must be positive, not {args.target_minutes}")
        settings.target_minutes = args.target_minutes
    if args.jev_min_words is not None:
        if args.jev_min_words < 1:
            raise ValueError(f"--jev-min-words must be at least 1, not {args.jev_min_words}")
        settings.jev_min_words = args.jev_min_words
    if args.no_classify:
        settings.classify = False
    if args.doc_type:
        settings.forced_type = args.doc_type
    return settings


def cmd_list_rules(stream=None) -> int:
    stream = stream or sys.stdout
    load_rules()
    by_prefix: dict[str, list] = {}
    for rule in REGISTRY.values():
        by_prefix.setdefault(rule.prefix, []).append(rule)
    for prefix in sorted(by_prefix):
        print(f"\n{prefix} rules", file=stream)
        for rule in by_prefix[prefix]:
            kind = "jev " if rule.kind == "jev" else "    "
            star = " " if rule.default else "·"
            print(f"  {star}{rule.code}  {kind} {rule.scope:<8} {rule.name:<26} {rule.summary}", file=stream)
    print("\n· = off by default (enable with --select or --extend-select). jev = needs a decision model (TYPESAFE_API_KEY, OPENAI_API_KEY with --model openai:gpt-6-luna, or SYSTEM_ONE_BASE_URL with --model system-one:<name>).", file=stream)
    print("Scope is the level a rule judges: sentence, block (a paragraph), title, section, or document.",
          file=stream)
    return 0


def cmd_explain(code: str, stream=None) -> int:
    stream = stream or sys.stdout
    load_rules()
    rule = REGISTRY.get(code.upper())
    if rule is None:
        print(f"unknown rule {code!r}. Run `riff --list-rules` for the catalog.", file=sys.stderr)
        return 2
    print(f"{rule.code}  {rule.name}  [{rule.kind}, {rule.category}]", file=stream)
    print(f"source: {rule.source}", file=stream)
    print(f"default: {'on' if rule.default else 'off'}   severity: {rule.severity}   scope: {rule.scope}"
          + (f" ({rule.view} view)" if rule.view != "text" else ""), file=stream)
    if rule.applies_to:
        print(f"applies to: {', '.join(rule.applies_to)}", file=stream)
    if rule.skip_for:
        print(f"skipped for: {', '.join(rule.skip_for)}", file=stream)
    if rule.kind == "jev":
        print(f"threshold: {rule.threshold}", file=stream)
    print(f"\n{rule.summary}", file=stream)
    if rule.explanation:
        print(f"\n{rule.explanation}", file=stream)
    if rule.examples:
        print("\nExamples of what it flags:", file=stream)
        for ex in rule.examples:
            print(f"  - {ex}", file=stream)
    if rule.kind == "jev" and rule.question:
        print("\nJev question:", file=stream)
        for k, v in rule.question.items():
            print(f"  {k}: {v}", file=stream)
    return 0


def cmd_compare(source: str, rewrite: str, waive: list[str], fmt: str, stream=None) -> int:
    """Exit 0 when every claim in SOURCE survives in REWRITE, 1 when something was lost or invented."""
    import json

    from riff.compare import as_json, compare, read_for_compare, render

    stream = stream or sys.stdout
    try:
        changes = compare(read_for_compare(source), read_for_compare(rewrite), tuple(waive))
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        print(f"riff --compare: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    label = f"{source} -> {rewrite}"
    if fmt == "json":
        print(json.dumps(as_json(changes, label), indent=2), file=stream)
    else:
        print(render(changes, label), file=stream)
    return 1 if changes else 0


def cmd_outline(paths: list[str], stream=None) -> int:
    """The hierarchy riff reads, per file: what section- and document-scope rules will see."""
    from riff.extract import extract

    stream = stream or sys.stdout
    code = 0
    for path in paths:
        try:
            doc = extract(path)
        except Exception as exc:  # noqa: BLE001 - name the file and keep going
            print(f"{path}: {type(exc).__name__}: {exc}", file=sys.stderr)
            code = 2
            continue
        print(f"{doc.path} ({doc.format}: {len(doc.blocks)} blocks, {len(list(doc.walk_sections()))} sections)",
              file=stream)
        for section in doc.walk_sections():
            indent = "  " * max(section.level, 1)
            title = section.title.text if section.title else "(untitled)"
            print(f"{indent}{section.label}: {title}  [{len(section.blocks)} blocks, "
                  f"{len(section.body_text.split())} words]", file=stream)
    return code


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.list_rules:
        return cmd_list_rules()
    if args.explain:
        return cmd_explain(args.explain)
    if args.compare:
        return cmd_compare(*args.compare, waive=args.waive, fmt=args.format)

    if args.no_color:
        import os

        os.environ["NO_COLOR"] = "1"

    if args.doc_type and not is_valid_type(args.doc_type):
        print(f"--type {args.doc_type!r} is not a known document type. Valid: {', '.join(TYPE_NAMES)}", file=sys.stderr)
        return 2

    paths = list(args.paths) + list(args.file)
    if not paths:
        print("no files given. Usage: riff FILE [FILE ...]  (see --help, --list-rules)", file=sys.stderr)
        return 2
    if args.outline:
        return cmd_outline(paths)
    if args.jev_min_words is not None and args.jev_min_words < 1:
        print(f"--jev-min-words must be at least 1, not {args.jev_min_words}", file=sys.stderr)
        return 2

    # Config is resolved from each file's own directory upward (ruff semantics), cached per config root,
    # unless --config names one explicitly.
    settings_cache: dict[object, Settings] = {}

    def settings_for(p: Path) -> Settings:
        key = args.config or find_config(p.resolve().parent)
        if key not in settings_cache:
            settings_cache[key] = _apply_overrides(load_settings(args.config, start=p.resolve().parent), args)
        return settings_cache[key]

    results = []
    any_error = False
    for path in paths:
        if is_url(path):
            try:
                results.append(lint_document(extract_url(path), settings_for(Path.cwd() / "_"), debug_jev=args.debug_jev))
            except JevUnavailable as exc:
                print(f"riff: {exc}", file=sys.stderr)
                return 2
            except Exception as exc:  # noqa: BLE001 - report the URL that failed and keep going
                print(f"{path}: failed to lint: {type(exc).__name__}: {exc}", file=sys.stderr)
                any_error = True
            continue
        p = Path(path)
        if not p.exists():
            print(f"{path}: no such file", file=sys.stderr)
            any_error = True
            continue
        if p.suffix.lower() not in SUPPORTED:
            print(f"{path}: unsupported type {p.suffix!r} (supported: {', '.join(sorted(SUPPORTED))})", file=sys.stderr)
            any_error = True
            continue
        try:
            results.append(lint_path(str(p), settings_for(p), debug_jev=args.debug_jev))
        except JevUnavailable as exc:
            print(f"riff: {exc}", file=sys.stderr)
            return 2
        except Exception as exc:  # noqa: BLE001 - report the file that failed and keep going
            print(f"{path}: failed to lint: {type(exc).__name__}: {exc}", file=sys.stderr)
            any_error = True

    if not results:
        return 2

    if args.debug_jev:
        for r in results:
            for line, code, prob in r.jev_stats.get("probabilities", []):
                print(f"{r.document.path}:{line}: {code} p={prob}", file=sys.stderr)

    if args.format == "json":
        render_json(results)
    else:
        render_text(results, summary=not args.quiet)

    jev_errors = any(r.jev_stats.get("errors") for r in results)
    for r in results:
        for detail in r.jev_stats.get("error_detail", []):
            print(f"{r.document.path}:{detail}", file=sys.stderr)

    has_findings = any(r.findings for r in results)
    if any_error or jev_errors:
        return 2
    return 1 if has_findings else 0


if __name__ == "__main__":
    sys.exit(main())
