"""Category 2: Missing Values & Duplication Issue checks."""

from __future__ import annotations

import re
from collections import Counter

from ..models import AuditOptions, CheckResult, Issue, ParsedCSV
from ..tags import TAG_MAP

_AUTO_KEY_RE = re.compile(
    r"^(?:id|uuid|guid|pk|sku|email|e[-_]?mail|code|key|primary[-_]?key|"
    r"[a-z0-9]+[-_]id|id[-_][a-z0-9]+|account[-_]?(?:id|no|num|number))$",
    re.IGNORECASE,
)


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


def check_nulls(parsed: ParsedCSV, options: AuditOptions) -> CheckResult:
    """2.1 Null & Missing Values."""
    result = _make_result("nulls")
    issues: list[Issue] = []
    null_set = {tok.strip().lower() for tok in options.null_tokens}
    by_column: Counter[str] = Counter()

    for row_num, row in parsed.data_rows:
        if not row or all(cell.strip() == "" for cell in row):
            continue
        for idx, cell in enumerate(row):
            stripped = cell.strip()
            if stripped.lower() in null_set:
                col = _col_name(parsed.headers, idx)
                by_column[col] += 1
                if stripped == "":
                    detail = "Empty cell (missing value)."
                    subtype = "empty"
                else:
                    detail = f"Null placeholder token {stripped!r} detected."
                    subtype = "null-token"
                issues.append(
                    Issue(
                        row=row_num,
                        column=col,
                        value=stripped,
                        details=detail,
                        subtype=subtype,
                    )
                )

    result.issues = issues
    result.summary = {"by_column": dict(by_column.most_common())}
    return result


def check_duplicate_rows(parsed: ParsedCSV, options: AuditOptions) -> CheckResult:
    """2.2 Exact Duplicate Rows."""
    result = _make_result("duplicate-rows")
    issues: list[Issue] = []

    seen: dict[tuple[str, ...], int] = {}
    for row_num, row in parsed.data_rows:
        if not row or all(cell.strip() == "" for cell in row):
            continue
        key = tuple(row)
        if key in seen:
            first_row = seen[key]
            issues.append(
                Issue(
                    row=row_num,
                    column=None,
                    value=", ".join(row[:5])[:80],
                    details=f"Exact duplicate of row {first_row}.",
                    subtype="duplicate-row",
                )
            )
        else:
            seen[key] = row_num

    result.issues = issues
    result.summary = {"duplicate_rows": len(issues)}
    return result


def _resolve_single_column(headers: list[str], spec: str) -> tuple[int, str]:
    """Resolve a column name (case-insensitive) or 1-based index to (0-based idx, display name)."""
    # Exact match first
    for idx, h in enumerate(headers):
        if h.strip() == spec.strip():
            return idx, h.strip() or f"col_{idx + 1}"
    # Case-insensitive match
    low = spec.strip().lower()
    for idx, h in enumerate(headers):
        if h.strip().lower() == low:
            return idx, h.strip() or f"col_{idx + 1}"
    # 1-based numeric index
    if spec.strip().isdigit():
        num = int(spec.strip())
        if 1 <= num <= len(headers):
            return num - 1, _col_name(headers, num - 1)
    raise ValueError(f"Key column {spec!r} not found in headers: {headers}")


def check_duplicate_keys(parsed: ParsedCSV, options: AuditOptions) -> CheckResult:
    """2.3 Duplicate Primary Keys / Unique Identifiers."""
    result = _make_result("duplicate-keys")
    issues: list[Issue] = []

    if not parsed.headers or not parsed.data_rows:
        return result

    key_groups: list[tuple[list[int], str]] = []
    mode = "user" if options.key_columns else "auto"

    if options.key_columns:
        for raw_key in options.key_columns:
            # Support composite keys via "col1+col2"
            parts = [p.strip() for p in raw_key.split("+") if p.strip()]
            indices: list[int] = []
            names: list[str] = []
            for part in parts:
                idx, name = _resolve_single_column(parsed.headers, part)
                indices.append(idx)
                names.append(name)
            key_groups.append((indices, "+".join(names)))
    else:
        for idx, header in enumerate(parsed.headers):
            if _AUTO_KEY_RE.match(header.strip()):
                key_groups.append(([idx], header.strip()))

    null_set = {tok.strip().lower() for tok in options.null_tokens}

    for indices, label in key_groups:
        seen: dict[tuple[str, ...], int] = {}
        for row_num, row in parsed.data_rows:
            if not row or all(cell.strip() == "" for cell in row):
                continue
            if any(idx >= len(row) for idx in indices):
                continue
            vals = tuple(row[idx].strip() for idx in indices)
            # Skip rows where all key components are null/empty
            if all(v.lower() in null_set for v in vals):
                continue
            if vals in seen:
                first_row = seen[vals]
                display_val = " + ".join(vals)
                issues.append(
                    Issue(
                        row=row_num,
                        column=label,
                        value=display_val,
                        details=f"Duplicate key value {display_val!r} in column {label!r} (first seen at row {first_row}).",
                        subtype="duplicate-key",
                    )
                )
            else:
                seen[vals] = row_num

    result.issues = issues
    result.summary = {
        "mode": mode,
        "checked_columns": [label for _, label in key_groups],
    }
    return result
