"""Markdown report generator for CSV audit results."""

from __future__ import annotations

from collections import OrderedDict

from .models import AuditReport, CheckResult


def _escape_md(text: str, max_len: int = 120) -> str:
    """Escape text for safe rendering inside a Markdown table cell."""
    cleaned = text.replace("\r\n", "\\r\\n").replace("\n", "\\n").replace("\r", "\\r")
    if len(cleaned) > max_len:
        cleaned = cleaned[: max_len - 3] + "..."
    cleaned = cleaned.replace("|", "\\|").replace("`", "\\`")
    return cleaned


def _format_size(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


def _delimiter_display(delim: str) -> str:
    mapping = {
        ",": "`,` (comma)",
        ";": "`;` (semicolon)",
        "\t": "`\\t` (tab)",
        "|": "`\\|` (pipe)",
    }
    return mapping.get(delim, f"`{_escape_md(repr(delim))}`")


def render_markdown(
    report: AuditReport,
    max_samples: int = 25,
    only_errors: bool = False,
) -> str:
    """Render an AuditReport into a structured Markdown document."""
    lines: list[str] = []

    lines.append(f"# CSV Error Report: `{report.file_path.name}`")
    lines.append("")

    # File & Audit Metadata
    lines.append("## File Summary")
    lines.append("")
    lines.append("| Property | Value |")
    lines.append("| :--- | :--- |")
    lines.append(f"| **File** | `{_escape_md(str(report.file_path), 200)}` |")
    lines.append(f"| **Size** | {_format_size(report.file_size)} |")
    lines.append(f"| **Detected Encoding** | `{report.detected_encoding}` |")
    lines.append(
        f"| **Delimiter** | {_delimiter_display(report.delimiter)} ({report.delimiter_source}) |"
    )
    lines.append(f"| **Data Rows** | {report.total_rows} |")
    lines.append(f"| **Columns** | {report.total_columns} |")
    lines.append(f"| **Selected Tags** | {', '.join(f'`{t}`' for t in report.selected_tags)} |")
    lines.append(f"| **Total Issues** | **{report.total_issues}** |")
    lines.append(f"| **Generated At** | {report.generated_at} |")
    lines.append("")

    # Executive Summary Table
    lines.append("## Executive Summary")
    lines.append("")
    lines.append("| Category | Check | Tag | Status | Issues |")
    lines.append("| :--- | :--- | :--- | :---: | ---: |")
    for res in report.results:
        status = "PASS" if res.passed else "ISSUES FOUND"
        lines.append(
            f"| {res.category} | {res.title} | `{res.tag}` | **{status}** | {res.issue_count} |"
        )
    lines.append("")

    # Group detailed sections by category
    grouped: OrderedDict[str, list[CheckResult]] = OrderedDict()
    for res in report.results:
        if only_errors and res.passed:
            continue
        grouped.setdefault(res.category, []).append(res)

    if not grouped:
        lines.append("## Detailed Findings")
        lines.append("")
        lines.append("No issues were detected for the selected tags.")
        lines.append("")
        return "\n".join(lines)

    lines.append("## Detailed Findings")
    lines.append("")

    for category, check_results in grouped.items():
        lines.append(f"### {category}")
        lines.append("")

        for res in check_results:
            badge = "PASS" if res.passed else f"{res.issue_count} issue(s)"
            lines.append(f"#### {res.title} (`{res.tag}`) — {badge}")
            lines.append("")
            lines.append(f"> {res.description}")
            lines.append("")

            # Optional per-check summary notes
            if res.tag == "nulls" and res.summary.get("by_column"):
                by_col = ", ".join(
                    f"`{_escape_md(k)}`: {v}" for k, v in res.summary["by_column"].items()
                )
                lines.append(f"**Missing values by column:** {by_col}")
                lines.append("")
            elif res.tag == "duplicate-keys":
                checked = res.summary.get("checked_columns", [])
                mode = res.summary.get("mode", "auto")
                if checked:
                    cols_str = ", ".join(f"`{_escape_md(c)}`" for c in checked)
                    lines.append(f"**Checked key column(s) ({mode}):** {cols_str}")
                else:
                    lines.append(
                        "**Checked key column(s):** None auto-detected. Use `--key <column>` to specify primary key column(s)."
                    )
                lines.append("")
            elif res.tag == "dates" and res.summary.get("mixed_columns"):
                parts = [
                    f"`{_escape_md(col)}` ({', '.join(fmts)})"
                    for col, fmts in res.summary["mixed_columns"].items()
                ]
                lines.append(f"**Columns with mixed date formats:** {'; '.join(parts)}")
                lines.append("")

            if res.passed:
                lines.append("_No issues detected._")
                lines.append("")
                continue

            shown = res.issues if max_samples <= 0 else res.issues[:max_samples]
            lines.append("| Row | Column | Value / Snippet | Details |")
            lines.append("| ---: | :--- | :--- | :--- |")
            for issue in shown:
                row_str = str(issue.row) if issue.row is not None else "—"
                col_str = f"`{_escape_md(issue.column)}`" if issue.column else "—"
                val_str = f"`{_escape_md(issue.value, 60)}`" if issue.value != "" else "*(empty)*"
                det_str = _escape_md(issue.details, 200)
                lines.append(f"| {row_str} | {col_str} | {val_str} | {det_str} |")
            lines.append("")

            omitted = len(res.issues) - len(shown)
            if omitted > 0:
                lines.append(
                    f"_...and **{omitted}** more issue(s) omitted (increase `--max-samples` or pass `--max-samples 0` to show all)._"
                )
                lines.append("")

    return "\n".join(lines)
