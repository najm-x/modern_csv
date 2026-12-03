"""Category 3: Data Types & Formatting Issue checks."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from datetime import datetime
from typing import Optional

from ..models import AuditOptions, CheckResult, Issue, ParsedCSV
from ..tags import TAG_MAP

# Plain number regex (integer, float, scientific notation)
_PLAIN_NUMBER_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?$")

# Formatted numeric strings stored as text
_APOSTROPHE_NUM_RE = re.compile(r"^'[+-]?(?:\d+(?:[.,]\d+)*)$")
_CURRENCY_NUM_RE = re.compile(
    r"^[+-]?(?:[\$€£¥₹]|USD|EUR|GBP)\s*\d{1,3}(?:,\d{3})*(?:\.\d+)?$|^[+-]?\d{1,3}(?:,\d{3})*(?:\.\d+)?\s*(?:[\$€£¥₹]|USD|EUR|GBP)$"
)
_COMMA_GROUP_NUM_RE = re.compile(r"^[+-]?\d{1,3}(?:,\d{3})+(?:\.\d+)?$")
_PERCENT_NUM_RE = re.compile(r"^[+-]?\d+(?:\.\d+)?\s*%$")
_ACCOUNTING_NEG_RE = re.compile(r"^\(\s*[\$€£¥₹]?\s*\d{1,3}(?:,\d{3})*(?:\.\d+)?\s*\)$")
_SPACED_NUM_RE = re.compile(r"^[+-]?\d{1,3}(?: \d{3})+(?:\.\d+)?$")

# Date pattern definitions
_ISO_DATE_RE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})$")
_ISO_DATETIME_RE = re.compile(r"^(\d{4})-(\d{1,2})-(\d{1,2})[T ](\d{1,2}):(\d{2})(?::(\d{2}))?(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?$")
_SLASH_YMD_RE = re.compile(r"^(\d{4})/(\d{1,2})/(\d{1,2})$")
_SLASH_DMY_MDY_RE = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")
_DASH_DMY_MDY_RE = re.compile(r"^(\d{1,2})-(\d{1,2})-(\d{4})$")
_NAMED_DMY_RE = re.compile(r"^(\d{1,2})[- ]([A-Za-z]{3,9})[- ](\d{4})$")
_NAMED_MDY_RE = re.compile(r"^([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(\d{4})$")

_ZERO_WIDTH_CHARS: dict[str, str] = {
    "\u200b": "ZERO WIDTH SPACE",
    "\u200c": "ZERO WIDTH NON-JOINER",
    "\u200d": "ZERO WIDTH JOINER",
    "\u2060": "WORD JOINER",
    "\ufeff": "ZERO WIDTH NO-BREAK SPACE (BOM)",
    "\u00a0": "NO-BREAK SPACE",
    "\u00ad": "SOFT HYPHEN",
}


def _make_result(tag: str) -> CheckResult:
    spec = TAG_MAP[tag]
    return CheckResult(
        tag=spec.tag,
        title=spec.title,
        category=spec.category_title,
        description=spec.description,
    )


def _col_name(headers: list[str], idx: int) -> str:
    if idx < len(headers) and headers[idx].strip():
        return headers[idx].strip()
    return f"col_{idx + 1}"


def _classify_numeric_text(val: str) -> Optional[str]:
    """Return a reason string if val is a formatted number stored as text, else None."""
    if _APOSTROPHE_NUM_RE.match(val):
        return "Leading apostrophe forcing numeric value to text"
    if _CURRENCY_NUM_RE.match(val):
        return "Currency-formatted number stored as text"
    if _ACCOUNTING_NEG_RE.match(val):
        return "Accounting-formatted negative number stored as text"
    if _PERCENT_NUM_RE.match(val):
        return "Percentage-formatted number stored as text"
    if _COMMA_GROUP_NUM_RE.match(val):
        return "Thousands-separated number stored as text"
    if _SPACED_NUM_RE.match(val):
        return "Space-grouped number stored as text"
    return None


def check_numeric_text(parsed: ParsedCSV, options: AuditOptions) -> CheckResult:
    """3.1 Numbers Stored as Text."""
    result = _make_result("numeric-text")
    issues: list[Issue] = []
    null_set = {tok.strip().lower() for tok in options.null_tokens}

    # Collect per-column non-null values
    col_cells: dict[int, list[tuple[int, str]]] = defaultdict(list)
    for row_num, row in parsed.data_rows:
        if not row or all(cell.strip() == "" for cell in row):
            continue
        for idx, cell in enumerate(row):
            val = cell.strip()
            if val.lower() in null_set:
                continue
            col_cells[idx].append((row_num, val))

    for idx, entries in sorted(col_cells.items()):
        col = _col_name(parsed.headers, idx)
        plain_count = 0
        formatted_rows: set[int] = set()
        other_entries: list[tuple[int, str]] = []

        for row_num, val in entries:
            if _PLAIN_NUMBER_RE.match(val):
                plain_count += 1
                continue
            reason = _classify_numeric_text(val)
            if reason is not None:
                formatted_rows.add(row_num)
                issues.append(
                    Issue(
                        row=row_num,
                        column=col,
                        value=val,
                        details=f"{reason}: {val!r}.",
                        subtype="formatted-number",
                    )
                )
            else:
                other_entries.append((row_num, val))

        total_non_null = len(entries)
        numeric_like = plain_count + len(formatted_rows)
        # If column is predominantly numeric (>= 60% and at least 3 numeric values), flag stray text
        if numeric_like >= 3 and total_non_null > 0 and (numeric_like / total_non_null) >= 0.6:
            for row_num, val in other_entries:
                issues.append(
                    Issue(
                        row=row_num,
                        column=col,
                        value=val,
                        details=f"Non-numeric text {val!r} in a predominantly numeric column ({numeric_like}/{total_non_null} numeric).",
                        subtype="text-in-numeric-column",
                    )
                )

    result.issues = issues
    return result


def _valid_ymd(year: int, month: int, day: int) -> bool:
    try:
        datetime(year, month, day)
        return True
    except ValueError:
        return False


def _parse_named_date(val: str, pattern_kind: str) -> Optional[bool]:
    """Return True if valid named-month date, False if looks like date but invalid, None if not a month name."""
    fmts = (
        ("%d-%b-%Y", "%d-%B-%Y", "%d %b %Y", "%d %B %Y")
        if pattern_kind == "dmy"
        else ("%b %d, %Y", "%B %d, %Y", "%b %d %Y", "%B %d %Y")
    )
    for fmt in fmts:
        try:
            datetime.strptime(val, fmt)
            return True
        except ValueError:
            continue
    # Check if the month token is actually a valid month name (then day is invalid, e.g. Feb 30, 2026)
    month_names = {
        "jan", "feb", "mar", "apr", "may", "jun",
        "jul", "aug", "sep", "oct", "nov", "dec",
        "january", "february", "march", "april", "june",
        "july", "august", "september", "october", "november", "december",
    }
    tokens = re.findall(r"[A-Za-z]+", val)
    if any(t.lower() in month_names for t in tokens):
        return False
    return None


def _classify_date(val: str) -> tuple[Optional[str], bool]:
    """Return (format_label, is_valid_calendar_date). Returns (None, True) if not a date."""
    m = _ISO_DATE_RE.match(val)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        return "YYYY-MM-DD", _valid_ymd(y, mo, d)

    m = _ISO_DATETIME_RE.match(val)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        hh, mm = int(m.group(4)), int(m.group(5))
        ss = int(m.group(6)) if m.group(6) else 0
        valid = _valid_ymd(y, mo, d) and 0 <= hh <= 23 and 0 <= mm <= 59 and 0 <= ss <= 59
        return "ISO-DATETIME", valid

    m = _SLASH_YMD_RE.match(val)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        return "YYYY/MM/DD", _valid_ymd(y, mo, d)

    m = _SLASH_DMY_MDY_RE.match(val)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if a > 12 and b <= 12:
            return "DD/MM/YYYY", _valid_ymd(y, b, a)
        if b > 12 and a <= 12:
            return "MM/DD/YYYY", _valid_ymd(y, a, b)
        if a > 12 and b > 12:
            return "SLASH-DATE", False
        return "AMBIGUOUS-SLASH", True

    m = _DASH_DMY_MDY_RE.match(val)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if a > 12 and b <= 12:
            return "DD-MM-YYYY", _valid_ymd(y, b, a)
        if b > 12 and a <= 12:
            return "MM-DD-YYYY", _valid_ymd(y, a, b)
        if a > 12 and b > 12:
            return "DASH-DATE", False
        return "AMBIGUOUS-DASH", True

    if _NAMED_DMY_RE.match(val):
        res = _parse_named_date(val, "dmy")
        if res is not None:
            return "DD-Mon-YYYY", res

    if _NAMED_MDY_RE.match(val):
        res = _parse_named_date(val, "mdy")
        if res is not None:
            return "Mon DD, YYYY", res

    return None, True


def check_dates(parsed: ParsedCSV, options: AuditOptions) -> CheckResult:
    """3.2 Inconsistent Date Formats."""
    result = _make_result("dates")
    issues: list[Issue] = []
    null_set = {tok.strip().lower() for tok in options.null_tokens}

    col_cells: dict[int, list[tuple[int, str]]] = defaultdict(list)
    for row_num, row in parsed.data_rows:
        if not row or all(cell.strip() == "" for cell in row):
            continue
        for idx, cell in enumerate(row):
            val = cell.strip()
            if val.lower() in null_set:
                continue
            col_cells[idx].append((row_num, val))

    formats_by_col: dict[str, list[str]] = {}

    for idx, entries in sorted(col_cells.items()):
        col = _col_name(parsed.headers, idx)
        classified: list[tuple[int, str, str, bool]] = []
        for row_num, val in entries:
            fmt, is_valid = _classify_date(val)
            if fmt is not None:
                classified.append((row_num, val, fmt, is_valid))

        if not classified:
            continue

        # Report invalid calendar dates immediately
        valid_entries: list[tuple[int, str, str]] = []
        for row_num, val, fmt, is_valid in classified:
            if not is_valid:
                issues.append(
                    Issue(
                        row=row_num,
                        column=col,
                        value=val,
                        details=f"Invalid calendar date {val!r} (matched pattern {fmt}).",
                        subtype="invalid-date",
                    )
                )
            else:
                valid_entries.append((row_num, val, fmt))

        if not valid_entries:
            continue

        # Disambiguate AMBIGUOUS-SLASH and AMBIGUOUS-DASH using unambiguous evidence in the same column
        observed_fmts = {fmt for _, _, fmt in valid_entries}
        resolved: list[tuple[int, str, str]] = []
        for row_num, val, fmt in valid_entries:
            if fmt == "AMBIGUOUS-SLASH":
                if "MM/DD/YYYY" in observed_fmts and "DD/MM/YYYY" not in observed_fmts:
                    fmt = "MM/DD/YYYY"
                elif "DD/MM/YYYY" in observed_fmts and "MM/DD/YYYY" not in observed_fmts:
                    fmt = "DD/MM/YYYY"
                else:
                    fmt = "MM/DD/YYYY or DD/MM/YYYY"
            elif fmt == "AMBIGUOUS-DASH":
                if "MM-DD-YYYY" in observed_fmts and "DD-MM-YYYY" not in observed_fmts:
                    fmt = "MM-DD-YYYY"
                elif "DD-MM-YYYY" in observed_fmts and "MM-DD-YYYY" not in observed_fmts:
                    fmt = "DD-MM-YYYY"
                else:
                    fmt = "MM-DD-YYYY or DD-MM-YYYY"
            resolved.append((row_num, val, fmt))

        fmt_counts = Counter(fmt for _, _, fmt in resolved)
        if len(fmt_counts) > 1:
            dominant_fmt, _ = fmt_counts.most_common(1)[0]
            formats_by_col[col] = sorted(fmt_counts.keys())
            for row_num, val, fmt in resolved:
                if fmt != dominant_fmt:
                    issues.append(
                        Issue(
                            row=row_num,
                            column=col,
                            value=val,
                            details=(
                                f"Inconsistent date format: found {fmt}, "
                                f"expected dominant format {dominant_fmt}."
                            ),
                            subtype="mixed-date-format",
                        )
                    )

    result.issues = issues
    result.summary = {"mixed_columns": formats_by_col}
    return result


def check_whitespace_case(parsed: ParsedCSV, options: AuditOptions) -> CheckResult:
    """3.3 Leading/Trailing Whitespace & Case Inconsistency."""
    result = _make_result("whitespace-case")
    issues: list[Issue] = []
    null_set = {tok.strip().lower() for tok in options.null_tokens}

    # Track casing variants per column: col_idx -> lower_val -> {exact_val: [row_nums]}
    col_variants: dict[int, dict[str, dict[str, list[int]]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(list))
    )
    col_lengths: dict[int, list[int]] = defaultdict(list)

    # Also inspect headers for leading/trailing whitespace
    if parsed.header_row_num is not None:
        for idx, h in enumerate(parsed.headers):
            if h and h != h.strip(" \t"):
                issues.append(
                    Issue(
                        row=parsed.header_row_num,
                        column=h.strip() or f"col_{idx + 1}",
                        value=repr(h),
                        details=f"Header name has leading or trailing whitespace: {h!r}.",
                        subtype="whitespace",
                    )
                )

    for row_num, row in parsed.data_rows:
        if not row or all(cell.strip() == "" for cell in row):
            continue
        for idx, cell in enumerate(row):
            stripped = cell.strip()
            if cell and stripped and cell != cell.strip(" \t"):
                col = _col_name(parsed.headers, idx)
                issues.append(
                    Issue(
                        row=row_num,
                        column=col,
                        value=repr(cell),
                        details=f"Cell has leading or trailing whitespace: {cell!r}.",
                        subtype="whitespace",
                    )
                )

            if stripped and stripped.lower() not in null_set:
                # Only track values containing letters for case inconsistency
                if any(ch.isalpha() for ch in stripped):
                    col_variants[idx][stripped.lower()][stripped].append(row_num)
                    col_lengths[idx].append(len(stripped))

    # Flag case inconsistencies in non-prose columns
    for idx, groups in sorted(col_variants.items()):
        lengths = col_lengths[idx]
        if lengths and (sum(lengths) / len(lengths)) > 60:
            continue
        col = _col_name(parsed.headers, idx)
        for _, variant_map in groups.items():
            if len(variant_map) < 2:
                continue
            # Dominant casing = highest count (tie-break alphabetically for determinism)
            ordered = sorted(variant_map.items(), key=lambda kv: (-len(kv[1]), kv[0]))
            dominant_val, dominant_rows = ordered[0]
            all_variants = ", ".join(f"{v!r} ({len(r)})" for v, r in ordered)
            for variant_val, row_nums in ordered[1:]:
                for rnum in row_nums:
                    issues.append(
                        Issue(
                            row=rnum,
                            column=col,
                            value=variant_val,
                            details=(
                                f"Inconsistent casing: {variant_val!r} vs dominant {dominant_val!r} "
                                f"(variants in column: {all_variants})."
                            ),
                            subtype="case-inconsistency",
                        )
                    )

    result.issues = issues
    return result


def check_hidden_chars(parsed: ParsedCSV, options: AuditOptions) -> CheckResult:
    """3.4 Hidden Characters & Embedded Newlines."""
    result = _make_result("hidden-chars")
    issues: list[Issue] = []

    for row_num, row in parsed.all_rows:
        for idx, cell in enumerate(row):
            if not cell:
                continue
            col = _col_name(parsed.headers, idx)

            if "\n" in cell or "\r" in cell:
                nl_count = cell.count("\r\n") + cell.replace("\r\n", "").count("\n") + cell.replace("\r\n", "").count("\r")
                issues.append(
                    Issue(
                        row=row_num,
                        column=col,
                        value=repr(cell[:60]),
                        details=f"Embedded newline character(s) ({nl_count}) inside quoted cell.",
                        subtype="embedded-newline",
                    )
                )

            found_hidden: list[str] = []
            seen_chars: set[str] = set()
            for ch in cell:
                if ch in seen_chars:
                    continue
                if ch in _ZERO_WIDTH_CHARS:
                    seen_chars.add(ch)
                    found_hidden.append(f"U+{ord(ch):04X} ({_ZERO_WIDTH_CHARS[ch]})")
                elif (ord(ch) < 0x20 and ch not in ("\t", "\n", "\r")) or ord(ch) == 0x7F:
                    seen_chars.add(ch)
                    name = unicodedata.name(ch, "CONTROL CHARACTER")
                    found_hidden.append(f"U+{ord(ch):04X} ({name})")

            if found_hidden:
                issues.append(
                    Issue(
                        row=row_num,
                        column=col,
                        value=repr(cell[:60]),
                        details=f"Hidden/control character(s) detected: {', '.join(found_hidden)}.",
                        subtype="hidden-char",
                    )
                )

    result.issues = issues
    return result
