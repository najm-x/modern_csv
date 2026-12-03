"""modern-csv: Audit CSV files and generate Markdown error reports."""

__version__ = "0.5.0"

from .auditor import audit_csv
from .models import AuditOptions, AuditReport, CheckResult, Issue
from .reporter import render_markdown
from .tags import ALL_TAGS, CATEGORY_TAGS, resolve_tags

__all__ = [
    "__version__",
    "ALL_TAGS",
    "CATEGORY_TAGS",
    "AuditOptions",
    "AuditReport",
    "CheckResult",
    "Issue",
    "audit_csv",
    "render_markdown",
    "resolve_tags",
]
