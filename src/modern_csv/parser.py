"""Low-level CSV file reading, encoding inspection, delimiter detection, and parsing."""

from __future__ import annotations

import codecs
import csv
import io
from collections import Counter
from pathlib import Path
from typing import Optional

from .models import EncodingErrorInfo, ParsedCSV

CANDIDATE_DELIMITERS: tuple[str, ...] = (",", ";", "\t", "|")


def _find_utf8_errors(raw_bytes: bytes, max_errors: int = 200) -> list[EncodingErrorInfo]:
    """Scan raw bytes for invalid UTF-8 sequences and map them to 1-based line numbers."""
    errors: list[EncodingErrorInfo] = []
    pos = 0
    length = len(raw_bytes)
    while pos < length and len(errors) < max_errors:
        try:
            raw_bytes[pos:].decode("utf-8")
            break
        except UnicodeDecodeError as exc:
            abs_start = pos + exc.start
            abs_end = pos + exc.end
            line_num = raw_bytes[:abs_start].count(b"\n") + 1
            bad_slice = raw_bytes[abs_start:abs_end]
            errors.append(
                EncodingErrorInfo(
                    byte_offset=abs_start,
                    line=line_num,
                    reason=exc.reason,
                    hex_bytes=" ".join(f"0x{b:02X}" for b in bad_slice),
                )
            )
            pos = max(abs_end, abs_start + 1)
    return errors


def _detect_bom(raw_bytes: bytes) -> Optional[str]:
    if raw_bytes.startswith(codecs.BOM_UTF8):
        return "UTF-8-BOM"
    if raw_bytes.startswith(codecs.BOM_UTF32_LE):
        return "UTF-32-LE-BOM"
    if raw_bytes.startswith(codecs.BOM_UTF32_BE):
        return "UTF-32-BE-BOM"
    if raw_bytes.startswith(codecs.BOM_UTF16_LE):
        return "UTF-16-LE-BOM"
    if raw_bytes.startswith(codecs.BOM_UTF16_BE):
        return "UTF-16-BE-BOM"
    return None


def _decode_bytes(raw_bytes: bytes) -> tuple[str, str, Optional[str], list[EncodingErrorInfo]]:
    """Decode bytes into text while capturing BOM and UTF-8 mismatch info."""
    bom = _detect_bom(raw_bytes)
    if bom == "UTF-16-LE-BOM":
        return raw_bytes.decode("utf-16-le", errors="replace").lstrip("\ufeff"), "utf-16-le", bom, []
    if bom == "UTF-16-BE-BOM":
        return raw_bytes.decode("utf-16-be", errors="replace").lstrip("\ufeff"), "utf-16-be", bom, []
    if bom == "UTF-32-LE-BOM":
        return raw_bytes.decode("utf-32-le", errors="replace").lstrip("\ufeff"), "utf-32-le", bom, []
    if bom == "UTF-32-BE-BOM":
        return raw_bytes.decode("utf-32-be", errors="replace").lstrip("\ufeff"), "utf-32-be", bom, []

    if bom == "UTF-8-BOM":
        payload = raw_bytes[len(codecs.BOM_UTF8) :]
        utf8_errors = _find_utf8_errors(payload)
        if not utf8_errors:
            return payload.decode("utf-8"), "utf-8-sig", bom, []
        return payload.decode("cp1252", errors="replace"), "cp1252 (with UTF-8 BOM)", bom, utf8_errors

    utf8_errors = _find_utf8_errors(raw_bytes)
    if not utf8_errors:
        return raw_bytes.decode("utf-8"), "utf-8", None, []

    # Try cp1252 fallback (common Excel CSV export encoding)
    try:
        text = raw_bytes.decode("cp1252")
        return text, "cp1252", None, utf8_errors
    except UnicodeDecodeError:
        text = raw_bytes.decode("latin-1")
        return text, "latin-1", None, utf8_errors


def _count_line_endings(text: str) -> dict[str, int]:
    """Count CRLF, LF, and standalone CR line endings."""
    crlf = text.count("\r\n")
    without_crlf = text.replace("\r\n", "")
    lf = without_crlf.count("\n")
    cr = without_crlf.count("\r")
    counts: dict[str, int] = {}
    if crlf:
        counts["CRLF"] = crlf
    if lf:
        counts["LF"] = lf
    if cr:
        counts["CR"] = cr
    return counts


def count_unquoted_char(line: str, char: str) -> int:
    """Count occurrences of char outside of double-quoted CSV fields."""
    count = 0
    in_quotes = False
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if ch == '"':
            if in_quotes and i + 1 < n and line[i + 1] == '"':
                i += 2
                continue
            in_quotes = not in_quotes
        elif ch == char and not in_quotes:
            count += 1
        i += 1
    return count


def detect_delimiter(raw_lines: list[str]) -> str:
    """Detect the dominant CSV delimiter from the first 50 non-empty lines."""
    sample = [line for line in raw_lines if line.strip()][:50]
    if not sample:
        return ","

    best_delim = ","
    best_score = -1.0

    for delim in CANDIDATE_DELIMITERS:
        counts = [count_unquoted_char(line, delim) for line in sample]
        positive = [c for c in counts if c > 0]
        if not positive:
            continue
        mode_count, mode_freq = Counter(positive).most_common(1)[0]
        coverage = len(positive) / len(sample)
        consistency = mode_freq / len(positive)
        # Prefer high coverage, high consistency, and reasonable column count
        score = (coverage * 0.55 + consistency * 0.45) * (1.0 + min(mode_count, 20) * 0.05)
        if score > best_score:
            best_score = score
            best_delim = delim

    return best_delim


def parse_csv_file(
    path: Path,
    delimiter: Optional[str] = None,
    has_header: bool = True,
) -> ParsedCSV:
    """Read, inspect, and parse a CSV file into a ParsedCSV structure."""
    raw_bytes = path.read_bytes()
    file_size = len(raw_bytes)
    text, detected_encoding, bom_type, utf8_errors = _decode_bytes(raw_bytes)
    line_endings = _count_line_endings(text)

    # Normalize line endings for csv.reader while keeping raw lines for delimiter inspection
    normalized_text = text.replace("\r\n", "\n").replace("\r", "\n")
    raw_lines = normalized_text.split("\n")
    if raw_lines and raw_lines[-1] == "":
        raw_lines = raw_lines[:-1]

    if delimiter is not None:
        chosen_delimiter = delimiter
        delimiter_source = "user"
    else:
        chosen_delimiter = detect_delimiter(raw_lines)
        delimiter_source = "auto"

    all_rows: list[tuple[int, list[str]]] = []
    if normalized_text:
        reader = csv.reader(io.StringIO(normalized_text, newline=""), delimiter=chosen_delimiter)
        prev_line_num = 0
        for row in reader:
            start_line = prev_line_num + 1
            all_rows.append((start_line, row))
            prev_line_num = reader.line_num

    headers: list[str] = []
    header_row_num: Optional[int] = None
    data_rows: list[tuple[int, list[str]]] = []

    if has_header and all_rows:
        header_row_num, headers = all_rows[0]
        data_rows = all_rows[1:]
    else:
        if all_rows:
            max_cols = max((len(r) for _, r in all_rows), default=0)
            headers = [f"col_{i + 1}" for i in range(max_cols)]
        data_rows = list(all_rows)

    return ParsedCSV(
        path=path,
        file_size=file_size,
        raw_bytes=raw_bytes,
        text=text,
        raw_lines=raw_lines,
        detected_encoding=detected_encoding,
        bom_type=bom_type,
        utf8_errors=utf8_errors,
        line_endings=line_endings,
        delimiter=chosen_delimiter,
        delimiter_source=delimiter_source,
        headers=headers,
        header_row_num=header_row_num,
        data_rows=data_rows,
        all_rows=all_rows,
    )
