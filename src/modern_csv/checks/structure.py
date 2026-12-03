"""Category 1: Structure & Encoding Issue checks."""

from __future__ import annotations

import re
from collections import Counter

from ..models import AuditOptions, CheckResult, Issue, ParsedCSV
from ..parser import CANDIDATE_DELIMITERS, count_unquoted_char
from ..tags import TAG_MAP

# Common UTF-8-decoded-as-Windows-1252/Latin-1 mojibake sequences
_MOJIBAKE_RE = re.compile(
    r"(?:Ã[\x80-\xbf]|Â[\xa0-\xbf]|â€[™œ\x9d–—¦•]|â„¢|Ã©|Ã¨|Ãª|Ã±|Ã¼|Ã¶|Ã¤)"
)


def _make_result(tag: str) -> CheckResult:
    spec = TAG_MAP[tag]
    return CheckResult(
        tag=spec.tag,
        title=spec.title,
        category=spec.category_title,
        description=spec.description,
    )


def _delimiter_label(delim: str) -> str:
    return {"\t": "TAB (\\t)", ",": "comma (,)", ";": "semicolon (;)", "|": "pipe (|)"}.get(
        delim, repr(delim)
    )


def check_encoding(parsed: ParsedCSV, options: AuditOptions) -> CheckResult:
    """1.1 File Encoding Mismatches."""
    result = _make_result("encoding")
    issues: list[Issue] = []

    if parsed.bom_type is not None:
        issues.append(
            Issue(
                row=1,
                column=None,
                value=parsed.bom_type,
                details=f"File starts with a {parsed.bom_type} byte order mark, which can corrupt the first header name in strict parsers.",
                subtype="bom",
            )
        )

    for err in parsed.utf8_errors:
        issues.append(
            Issue(
                row=err.line,
                column=None,
                value=err.hex_bytes,
                details=f"Invalid UTF-8 byte sequence at offset {err.byte_offset}: {err.reason} (fallback decoded as {parsed.detected_encoding}).",
                subtype="invalid-utf8",
            )
        )

    if len(parsed.line_endings) > 1:
        summary_str = ", ".join(f"{k}: {v}" for k, v in parsed.line_endings.items())
        issues.append(
            Issue(
                row=None,
                column=None,
                value=summary_str,
                details=f"Mixed line endings detected in file ({summary_str}).",
                subtype="mixed-line-endings",
            )
        )

    for line_idx, line in enumerate(parsed.raw_lines, start=1):
        if "\ufffd" in line:
            issues.append(
                Issue(
                    row=line_idx,
                    column=None,
                    value=line[:80],
                    details="Unicode replacement character (U+FFFD) found, indicating prior lossy decoding.",
                    subtype="replacement-char",
                )
            )
        match = _MOJIBAKE_RE.search(line)
        if match:
            issues.append(
                Issue(
                    row=line_idx,
                    column=None,
                    value=match.group(0),
                    details=f"Possible mojibake sequence {match.group(0)!r} detected (UTF-8 text likely mis-decoded as Latin-1/Windows-1252).",
                    subtype="mojibake",
                )
            )

    result.issues = issues
    result.summary = {
        "detected_encoding": parsed.detected_encoding,
        "bom": parsed.bom_type or "None",
        "line_endings": parsed.line_endings,
    }
    return result


def check_delimiters(parsed: ParsedCSV, options: AuditOptions) -> CheckResult:
    """1.2 Inconsistent Delimiters."""
    result = _make_result("delimiters")
    issues: list[Issue] = []

    expected_delim = parsed.delimiter
    non_empty_lines = [line for line in parsed.raw_lines if line.strip()]
    if not non_empty_lines:
        return result

    # Determine expected unquoted delimiter count per physical line (from header or mode)
    if parsed.header_row_num is not None and parsed.raw_lines:
        expected_count = count_unquoted_char(parsed.raw_lines[0], expected_delim)
    else:
        counts = [count_unquoted_char(line, expected_delim) for line in non_empty_lines[:100]]
        expected_count = Counter(counts).most_common(1)[0][0]

    other_delims = [d for d in CANDIDATE_DELIMITERS if d != expected_delim]

    # Track whether we are inside a multi-line quoted field so embedded newlines don't trigger false positives
    in_quotes = False
    for line_idx, line in enumerate(parsed.raw_lines, start=1):
        started_in_quotes = in_quotes
        # Update quote state across this line
        i = 0
        n = len(line)
        while i < n:
            if line[i] == '"':
                if in_quotes and i + 1 < n and line[i + 1] == '"':
                    i += 2
                    continue
                in_quotes = not in_quotes
            i += 1

        if started_in_quotes or in_quotes:
            continue
        if not line.strip():
            continue

        actual_count = count_unquoted_char(line, expected_delim)
        if actual_count == expected_count:
            continue

        # Check if a competing delimiter appears unquoted on this line
        alt_hits = [
            (d, count_unquoted_char(line, d))
            for d in other_delims
            if count_unquoted_char(line, d) > 0
        ]

        if alt_hits:
            alt_desc = ", ".join(f"{_delimiter_label(d)} x{c}" for d, c in alt_hits)
            issues.append(
                Issue(
                    row=line_idx,
                    column=None,
                    value=line[:80],
                    details=(
                        f"Expected {expected_count} {_delimiter_label(expected_delim)} delimiter(s), "
                        f"found {actual_count}; competing unquoted delimiter(s) found: {alt_desc}."
                    ),
                    subtype="competing-delimiter",
                )
            )
        elif expected_count > 0 and actual_count == 0:
            issues.append(
                Issue(
                    row=line_idx,
                    column=None,
                    value=line[:80],
                    details=(
                        f"Expected {expected_count} {_delimiter_label(expected_delim)} delimiter(s), "
                        f"but found none on this line."
                    ),
                    subtype="missing-delimiter",
                )
            )

    result.issues = issues
    result.summary = {
        "expected_delimiter": _delimiter_label(expected_delim),
        "expected_per_row": expected_count,
    }
    return result


def check_columns(parsed: ParsedCSV, options: AuditOptions) -> CheckResult:
    """1.3 Uneven Column Counts."""
    result = _make_result("columns")
    issues: list[Issue] = []

    if not parsed.all_rows:
        return result

    if parsed.header_row_num is not None:
        expected_cols = len(parsed.headers)
    else:
        lengths = [len(r) for _, r in parsed.all_rows if r]
        expected_cols = Counter(lengths).most_common(1)[0][0] if lengths else 0

    for row_num, row in parsed.data_rows:
        if not row:
            # Completely blank lines are reported by empty-rows
            continue
        actual_cols = len(row)
        if actual_cols != expected_cols:
            diff = actual_cols - expected_cols
            direction = f"{diff} extra" if diff > 0 else f"{-diff} missing"
            issues.append(
                Issue(
                    row=row_num,
                    column=None,
                    value=", ".join(row[:5])[:80],
                    details=f"Expected {expected_cols} columns, found {actual_cols} ({direction}).",
                    subtype="extra-columns" if diff > 0 else "missing-columns",
                )
            )

    result.issues = issues
    result.summary = {"expected_columns": expected_cols}
    return result


def check_empty_rows(parsed: ParsedCSV, options: AuditOptions) -> CheckResult:
    """1.4 Empty Rows & Repeated Headers."""
    result = _make_result("empty-rows")
    issues: list[Issue] = []

    normalized_header = (
        [h.strip().lower() for h in parsed.headers]
        if parsed.header_row_num is not None and any(h.strip() for h in parsed.headers)
        else None
    )

    empty_count = 0
    repeated_header_count = 0

    for row_num, row in parsed.data_rows:
        if len(row) == 0 or all(cell.strip() == "" for cell in row):
            empty_count += 1
            issues.append(
                Issue(
                    row=row_num,
                    column=None,
                    value="",
                    details="Empty or whitespace-only row.",
                    subtype="empty-row",
                )
            )
            continue

        if normalized_header is not None and len(row) == len(normalized_header):
            if [cell.strip().lower() for cell in row] == normalized_header:
                repeated_header_count += 1
                issues.append(
                    Issue(
                        row=row_num,
                        column=None,
                        value=", ".join(row[:5])[:80],
                        details=f"Row repeats the header row (row {parsed.header_row_num}).",
                        subtype="repeated-header",
                    )
                )

    result.issues = issues
    result.summary = {
        "empty_rows": empty_count,
        "repeated_headers": repeated_header_count,
    }
    return result
