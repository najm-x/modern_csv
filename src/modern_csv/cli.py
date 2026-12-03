"""Command-line interface for modern-csv."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Optional

from . import __version__
from .auditor import audit_csv
from .models import AuditOptions
from .reporter import render_markdown
from .tags import CATEGORY_TAGS, TAG_SPECS


def _format_tags_help() -> str:
    lines = ["Available tags:\n", "  all                 Run all 11 checks (default)\n"]
    lines.append("Category tags:")
    for cat, members in CATEGORY_TAGS.items():
        lines.append(f"  {cat:<20}{', '.join(members)}")
    lines.append("\nIndividual check tags:")
    current_cat = None
    for spec in TAG_SPECS:
        if spec.category_title != current_cat:
            current_cat = spec.category_title
            lines.append(f"\n  {current_cat}:")
        lines.append(f"    {spec.tag:<18}{spec.title}")
    return "\n".join(lines)


def _normalize_delimiter(raw: Optional[str]) -> Optional[str]:
    if raw is None:
        return None
    if raw in ("\\t", "tab", "TAB"):
        return "\t"
    if len(raw) != 1:
        raise ValueError(
            f"Delimiter must be a single character (or '\\t'/'tab'), got {raw!r}."
        )
    return raw


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="modern-csv",
        description="Audit a CSV file for structure, duplication, and formatting errors and generate a Markdown (.md) report.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  modern-csv data.csv\n"
            "  modern-csv data.csv -o report.md\n"
            "  modern-csv data.csv --tags encoding,delimiters,nulls\n"
            "  modern-csv data.csv --tags structure --key id\n"
            "  modern-csv data.csv --tags all -o -\n"
            "  modern-csv --list-tags"
        ),
    )
    parser.add_argument(
        "input_file",
        nargs="?",
        help="Path to the CSV file to audit.",
    )
    parser.add_argument(
        "-o",
        "--output",
        default=None,
        help="Output Markdown file path (default: <input_stem>_errors.md). Use '-' for stdout.",
    )
    parser.add_argument(
        "-t",
        "--tags",
        action="append",
        default=None,
        help="Comma-separated or repeatable check/category tags to run (default: all). Run --list-tags to see all options.",
    )
    parser.add_argument(
        "-k",
        "--key",
        action="append",
        default=[],
        dest="key_columns",
        help="Primary key / unique column name or 1-based index for duplicate-keys (repeatable; use 'col1+col2' for composite keys).",
    )
    parser.add_argument(
        "-d",
        "--delimiter",
        default=None,
        help="Override auto-detected CSV delimiter (e.g. ',', ';', '|', '\\t', or 'tab').",
    )
    parser.add_argument(
        "--no-header",
        action="store_true",
        help="Treat the first row as data instead of column headers.",
    )
    parser.add_argument(
        "--max-samples",
        type=int,
        default=25,
        help="Maximum issue rows displayed per check table in Markdown (default: 25; use 0 for unlimited).",
    )
    parser.add_argument(
        "--only-errors",
        action="store_true",
        help="Omit checks with 0 issues from the Detailed Findings section.",
    )
    parser.add_argument(
        "--fail-on-error",
        action="store_true",
        help="Exit with status code 1 if any CSV issues are detected.",
    )
    parser.add_argument(
        "--list-tags",
        action="store_true",
        help="List all supported tags and categories, then exit.",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list_tags:
        print(_format_tags_help())
        return 0

    if not args.input_file:
        parser.error("the following arguments are required: input_file")

    try:
        delimiter = _normalize_delimiter(args.delimiter)
        tags = tuple(args.tags) if args.tags else ("all",)
        options = AuditOptions(
            tags=tags,
            delimiter=delimiter,
            key_columns=tuple(args.key_columns),
            has_header=not args.no_header,
            max_samples=args.max_samples,
        )
        report = audit_csv(args.input_file, options=options)
    except (FileNotFoundError, IsADirectoryError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2

    markdown = render_markdown(
        report,
        max_samples=args.max_samples,
        only_errors=args.only_errors,
    )

    if args.output == "-":
        sys.stdout.write(markdown)
    else:
        input_path = Path(args.input_file)
        output_path = (
            Path(args.output)
            if args.output
            else input_path.with_name(f"{input_path.stem}_errors.md")
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(markdown, encoding="utf-8")
        print(
            f"Report written to {output_path} "
            f"({report.total_issues} issue(s) across {len(report.results)} check(s))."
        )

    if args.fail_on_error and report.total_issues > 0:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
