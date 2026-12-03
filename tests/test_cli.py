"""End-to-end CLI tests for modern-csv."""

from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from modern_csv.cli import main


class TestCLI(unittest.TestCase):
    def test_list_tags(self) -> None:
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = main(["--list-tags"])
        self.assertEqual(code, 0)
        out = buf.getvalue()
        self.assertIn("encoding", out)
        self.assertIn("hidden-chars", out)
        self.assertIn("structure", out)

    def test_generates_default_markdown_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "sales.csv"
            csv_path.write_text("id,amount\n1,100\n1,$200\n", encoding="utf-8")

            buf = io.StringIO()
            with redirect_stdout(buf):
                code = main([str(csv_path), "--tags", "duplicate-keys,numeric-text"])
            self.assertEqual(code, 0)

            out_md = Path(tmp) / "sales_errors.md"
            self.assertTrue(out_md.exists())
            content = out_md.read_text(encoding="utf-8")
            self.assertIn("# CSV Error Report: `sales.csv`", content)
            self.assertIn("Duplicate Primary Keys / Unique Identifiers", content)
            self.assertIn("Numbers Stored as Text", content)
            self.assertNotIn("Inconsistent Date Formats", content)

    def test_stdout_output_and_fail_on_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "bad.csv"
            csv_path.write_text("id,name\n1,Alice\n1,Alice\n", encoding="utf-8")

            buf = io.StringIO()
            with redirect_stdout(buf):
                code = main([str(csv_path), "-o", "-", "--tags", "duplicate-rows", "--fail-on-error"])
            self.assertEqual(code, 1)
            self.assertIn("Exact Duplicate Rows", buf.getvalue())

    def test_invalid_tag_returns_exit_2(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "a.csv"
            csv_path.write_text("id\n1\n", encoding="utf-8")
            err = io.StringIO()
            with redirect_stderr(err):
                code = main([str(csv_path), "--tags", "does-not-exist"])
            self.assertEqual(code, 2)
            self.assertIn("Unknown tag(s)", err.getvalue())


if __name__ == "__main__":
    unittest.main()
