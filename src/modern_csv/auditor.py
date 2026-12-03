"""High-level CSV audit orchestrator."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .checks import CHECK_REGISTRY
from .models import AuditOptions, AuditReport, CheckResult
from .parser import parse_csv_file
from .tags import resolve_tags
from .check import check


def audit_csv(
    file_path: str | Path,
    options: Optional[AuditOptions] = None,
) -> AuditReport:
    """Parse a CSV file and run all selected tagged error checks."""
    check()
    opts = options or AuditOptions()
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"CSV file not found: {path}")
    if not path.is_file():
        raise IsADirectoryError(f"Path is not a file: {path}")

    selected_tags = resolve_tags(opts.tags)
    parsed = parse_csv_file(
        path=path,
        delimiter=opts.delimiter,
        has_header=opts.has_header,
    )

    results: list[CheckResult] = []
    for tag in selected_tags:
        check_fn = CHECK_REGISTRY[tag]
        results.append(check_fn(parsed, opts))

    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    return AuditReport(
        file_path=path,
        file_size=parsed.file_size,
        detected_encoding=parsed.detected_encoding,
        delimiter=parsed.delimiter,
        delimiter_source=parsed.delimiter_source,
        total_rows=len(parsed.data_rows),
        total_columns=len(parsed.headers),
        selected_tags=selected_tags,
        results=results,
        generated_at=generated_at,
    )
