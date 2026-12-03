"""Check registry mapping each tag to its audit function."""

from __future__ import annotations

from typing import Callable

from ..models import AuditOptions, CheckResult, ParsedCSV
from .formatting import (
    check_dates,
    check_hidden_chars,
    check_numeric_text,
    check_whitespace_case,
)
from .missing_duplicates import (
    check_duplicate_keys,
    check_duplicate_rows,
    check_nulls,
)
from .structure import (
    check_columns,
    check_delimiters,
    check_empty_rows,
    check_encoding,
)

CheckFn = Callable[[ParsedCSV, AuditOptions], CheckResult]

CHECK_REGISTRY: dict[str, CheckFn] = {
    "encoding": check_encoding,
    "delimiters": check_delimiters,
    "columns": check_columns,
    "empty-rows": check_empty_rows,
    "nulls": check_nulls,
    "duplicate-rows": check_duplicate_rows,
    "duplicate-keys": check_duplicate_keys,
    "numeric-text": check_numeric_text,
    "dates": check_dates,
    "whitespace-case": check_whitespace_case,
    "hidden-chars": check_hidden_chars,
}
