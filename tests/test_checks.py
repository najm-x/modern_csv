"""Unit tests for all 11 CSV error checks and tag resolution."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from modern_csv import ALL_TAGS, AuditOptions, audit_csv, render_markdown, resolve_tags


class TestTagResolution(unittest.TestCase):
    def test_all_tags(self) -> None:
        self.assertEqual(resolve_tags(["all"]), list(ALL_TAGS))
        self.assertEqual(resolve_tags([]), list(ALL_TAGS))

    def test_category_tags(self) -> None:
        self.assertEqual(
            resolve_tags(["structure"]),
            ["encoding", "delimiters", "columns", "empty-rows"],
        )
        self.assertEqual(
            resolve_tags(["duplicates"]),
            ["nulls", "duplicate-rows", "duplicate-keys"],
        )
        self.assertEqual(
            resolve_tags(["formatting"]),
            ["numeric-text", "dates", "whitespace-case", "hidden-chars"],
        )

    def test_comma_and_individual_tags(self) -> None:
        self.assertEqual(
            resolve_tags(["nulls,encoding", "dates"]),
            ["encoding", "nulls", "dates"],
        )

    def test_unknown_tag_raises(self) -> None:
        with self.assertRaises(ValueError):
            resolve_tags(["nonexistent-tag"])


class TestCSVChecks(unittest.TestCase):
    def _write_temp(self, content: bytes | str, name: str = "sample.csv") -> Path:
        tmpdir = tempfile.TemporaryDirectory()
        self.addCleanup(tmpdir.cleanup)
        path = Path(tmpdir.name) / name
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
        return path

    def test_encoding_bom_invalid_utf8_and_mixed_line_endings(self) -> None:
        # UTF-8 BOM + invalid UTF-8 byte (0xE9 = é in cp1252) + mixed CRLF/LF
        raw = b"\xef\xbb\xbfid,name\r\n1,Ren\xe9\n2,Alice\r\n"
        path = self._write_temp(raw)
        report = audit_csv(path, AuditOptions(tags=("encoding",)))
        res = report.results[0]
        subtypes = {i.subtype for i in res.issues}
        self.assertIn("bom", subtypes)
        self.assertIn("invalid-utf8", subtypes)
        self.assertIn("mixed-line-endings", subtypes)

    def test_encoding_mojibake_and_replacement_char(self) -> None:
        path = self._write_temp("id,name\n1,CafÃ©\n2,Bad\ufffdChar\n")
        report = audit_csv(path, AuditOptions(tags=("encoding",)))
        subtypes = {i.subtype for i in report.results[0].issues}
        self.assertIn("mojibake", subtypes)
        self.assertIn("replacement-char", subtypes)

    def test_inconsistent_delimiters(self) -> None:
        csv_text = "id,name,city\n1,Alice,Paris\n2;Bob;London\n3,Charlie,Berlin\n"
        path = self._write_temp(csv_text)
        report = audit_csv(path, AuditOptions(tags=("delimiters",)))
        res = report.results[0]
        self.assertEqual(res.issue_count, 1)
        self.assertEqual(res.issues[0].row, 3)
        self.assertEqual(res.issues[0].subtype, "competing-delimiter")

    def test_uneven_columns(self) -> None:
        csv_text = "id,name,city\n1,Alice,Paris\n2,Bob\n3,Charlie,Berlin,Extra\n"
        path = self._write_temp(csv_text)
        report = audit_csv(path, AuditOptions(tags=("columns",)))
        res = report.results[0]
        self.assertEqual(res.issue_count, 2)
        self.assertEqual([i.row for i in res.issues], [3, 4])

    def test_empty_rows_and_repeated_headers(self) -> None:
        csv_text = "id,name\n1,Alice\n\n   ,   \nid,name\n2,Bob\n"
        path = self._write_temp(csv_text)
        report = audit_csv(path, AuditOptions(tags=("empty-rows",)))
        res = report.results[0]
        self.assertEqual(res.summary["empty_rows"], 2)
        self.assertEqual(res.summary["repeated_headers"], 1)

    def test_null_and_missing_values(self) -> None:
        csv_text = "id,name,score\n1,Alice,\n2,N/A,95\n3,Charlie,NULL\n"
        path = self._write_temp(csv_text)
        report = audit_csv(path, AuditOptions(tags=("nulls",)))
        res = report.results[0]
        self.assertEqual(res.issue_count, 3)
        self.assertEqual(res.summary["by_column"], {"score": 2, "name": 1})

    def test_exact_duplicate_rows(self) -> None:
        csv_text = "id,name\n1,Alice\n2,Bob\n1,Alice\n"
        path = self._write_temp(csv_text)
        report = audit_csv(path, AuditOptions(tags=("duplicate-rows",)))
        res = report.results[0]
        self.assertEqual(res.issue_count, 1)
        self.assertEqual(res.issues[0].row, 4)

    def test_duplicate_keys_auto_and_explicit_composite(self) -> None:
        csv_text = "id,org,email\n1,acme,a@x.com\n1,beta,b@x.com\n2,acme,a@x.com\n"
        path = self._write_temp(csv_text)
        # Auto-detects id and email
        report_auto = audit_csv(path, AuditOptions(tags=("duplicate-keys",)))
        res_auto = report_auto.results[0]
        self.assertEqual(res_auto.issue_count, 2)
        self.assertEqual(set(res_auto.summary["checked_columns"]), {"id", "email"})

        # Composite key id+org has no duplicates here
        report_comp = audit_csv(
            path, AuditOptions(tags=("duplicate-keys",), key_columns=("id+org",))
        )
        self.assertTrue(report_comp.results[0].passed)

    def test_numeric_stored_as_text(self) -> None:
        csv_text = (
            "id,price,qty\n"
            "1,$1,200.50,10\n"
            "2,\"1,500\",20\n"
            "3,'0042,30\n"
            "4,100,forty\n"
            "5,200,50\n"
        )
        # Keep clean 3 columns using proper quoting for comma-grouped numbers
        csv_text = (
            "id,price,qty\n"
            '1,"$1,200.50",10\n'
            '2,"1,500",20\n'
            "3,'0042,30\n"
            "4,100,forty\n"
            "5,200,50\n"
        )
        path = self._write_temp(csv_text)
        report = audit_csv(path, AuditOptions(tags=("numeric-text",)))
        res = report.results[0]
        values = {i.value for i in res.issues}
        self.assertIn("$1,200.50", values)
        self.assertIn("1,500", values)
        self.assertIn("'0042", values)
        self.assertIn("forty", values)

    def test_inconsistent_date_formats_and_invalid_dates(self) -> None:
        csv_text = (
            "id,created_at\n"
            "1,2026-01-15\n"
            "2,2026-02-20\n"
            "3,03/25/2026\n"
            "4,2026-02-30\n"
        )
        path = self._write_temp(csv_text)
        report = audit_csv(path, AuditOptions(tags=("dates",)))
        res = report.results[0]
        subtypes = {i.subtype for i in res.issues}
        self.assertIn("mixed-date-format", subtypes)
        self.assertIn("invalid-date", subtypes)

    def test_whitespace_and_case_inconsistency(self) -> None:
        csv_text = (
            "id, status \n"
            "1,Active\n"
            "2, Active\n"
            "3,active\n"
            "4,ACTIVE\n"
        )
        path = self._write_temp(csv_text)
        report = audit_csv(path, AuditOptions(tags=("whitespace-case",)))
        res = report.results[0]
        subtypes = {i.subtype for i in res.issues}
        self.assertIn("whitespace", subtypes)
        self.assertIn("case-inconsistency", subtypes)

    def test_hidden_chars_and_embedded_newlines(self) -> None:
        csv_text = 'id,notes\n1,"Line 1\nLine 2"\n2,Hello\u200bWorld\n3,Ctrl\x07Char\n'
        path = self._write_temp(csv_text)
        report = audit_csv(path, AuditOptions(tags=("hidden-chars",)))
        res = report.results[0]
        subtypes = {i.subtype for i in res.issues}
        self.assertIn("embedded-newline", subtypes)
        self.assertIn("hidden-char", subtypes)
        self.assertEqual(res.issue_count, 3)

    def test_clean_csv_passes_all_checks(self) -> None:
        csv_text = (
            "id,name,amount,created_at,status\n"
            "1,Alice,100.50,2026-01-10,Active\n"
            "2,Bob,250.00,2026-01-11,Active\n"
            "3,Charlie,75.25,2026-01-12,Inactive\n"
        )
        path = self._write_temp(csv_text)
        report = audit_csv(path, AuditOptions(tags=("all",)))
        self.assertEqual(report.total_issues, 0)
        md = render_markdown(report)
        self.assertIn("**Total Issues** | **0**", md)


if __name__ == "__main__":
    unittest.main()
