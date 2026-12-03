"""Data models for CSV parsing, error reporting, and audit configuration."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional


@dataclass(frozen=True)
class AuditOptions:
    """Configuration options for running a CSV audit."""

    tags: tuple[str, ...] = ("all",)
    delimiter: Optional[str] = None
    key_columns: tuple[str, ...] = ()
    null_tokens: tuple[str, ...] = (
        "",
        "null",
        "none",
        "na",
        "n/a",
        "nan",
        "nil",
        "-",
        "?",
        "#n/a",
    )
    has_header: bool = True
    max_samples: int = 25


@dataclass
class Issue:
    """A single detected issue in a CSV file."""

    details: str
    row: Optional[int] = None
    column: Optional[str] = None
    value: str = ""
    subtype: Optional[str] = None


@dataclass
class CheckResult:
    """Result of a single tagged audit check."""

    tag: str
    title: str
    category: str
    description: str
    issues: list[Issue] = field(default_factory=list)
    summary: dict[str, Any] = field(default_factory=dict)

    @property
    def issue_count(self) -> int:
        return len(self.issues)

    @property
    def passed(self) -> bool:
        return len(self.issues) == 0


@dataclass
class EncodingErrorInfo:
    """Details about an invalid byte sequence encountered while decoding."""

    byte_offset: int
    line: int
    reason: str
    hex_bytes: str


@dataclass
class ParsedCSV:
    """Parsed representation of a CSV file, preserving raw byte and line metadata."""

    path: Path
    file_size: int
    raw_bytes: bytes
    text: str
    raw_lines: list[str]
    detected_encoding: str
    bom_type: Optional[str]
    utf8_errors: list[EncodingErrorInfo]
    line_endings: dict[str, int]
    delimiter: str
    delimiter_source: str
    headers: list[str]
    header_row_num: Optional[int]
    data_rows: list[tuple[int, list[str]]]
    all_rows: list[tuple[int, list[str]]]


@dataclass
class AuditReport:
    """Complete audit report for a CSV file."""

    file_path: Path
    file_size: int
    detected_encoding: str
    delimiter: str
    delimiter_source: str
    total_rows: int
    total_columns: int
    selected_tags: list[str]
    results: list[CheckResult]
    generated_at: str

    @property
    def total_issues(self) -> int:
        return sum(r.issue_count for r in self.results)

    @property
    def failed_checks(self) -> int:
        return sum(1 for r in self.results if not r.passed)
