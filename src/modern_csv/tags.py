"""Tag definitions and resolution for selecting CSV error checks."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable


@dataclass(frozen=True)
class TagSpec:
    """Metadata describing an individual check tag."""

    tag: str
    category_key: str
    category_title: str
    title: str
    description: str


TAG_SPECS: tuple[TagSpec, ...] = (
    # 1. Structure & Encoding Issues
    TagSpec(
        tag="encoding",
        category_key="structure",
        category_title="1. Structure & Encoding Issues",
        title="File Encoding Mismatches",
        description="Detects non-UTF-8 byte sequences, BOM markers, mojibake, replacement characters, and mixed line endings.",
    ),
    TagSpec(
        tag="delimiters",
        category_key="structure",
        category_title="1. Structure & Encoding Issues",
        title="Inconsistent Delimiters",
        description="Detects rows whose unquoted delimiter count diverges or uses a competing delimiter.",
    ),
    TagSpec(
        tag="columns",
        category_key="structure",
        category_title="1. Structure & Encoding Issues",
        title="Uneven Column Counts",
        description="Detects rows with fewer or more columns than the header row.",
    ),
    TagSpec(
        tag="empty-rows",
        category_key="structure",
        category_title="1. Structure & Encoding Issues",
        title="Empty Rows & Repeated Headers",
        description="Detects blank rows, all-empty cells rows, and repeated header rows inside data.",
    ),
    # 2. Missing Values & Duplication Issues
    TagSpec(
        tag="nulls",
        category_key="missing-duplicates",
        category_title="2. Missing Values & Duplication Issues",
        title="Null & Missing Values",
        description="Detects empty cells and common null placeholders (e.g., NULL, N/A, NaN, None).",
    ),
    TagSpec(
        tag="duplicate-rows",
        category_key="missing-duplicates",
        category_title="2. Missing Values & Duplication Issues",
        title="Exact Duplicate Rows",
        description="Detects data rows that are exact duplicates of an earlier row.",
    ),
    TagSpec(
        tag="duplicate-keys",
        category_key="missing-duplicates",
        category_title="2. Missing Values & Duplication Issues",
        title="Duplicate Primary Keys / Unique Identifiers",
        description="Detects duplicate values in user-specified key columns or auto-detected ID columns.",
    ),
    # 3. Data Types & Formatting Issues
    TagSpec(
        tag="numeric-text",
        category_key="formatting",
        category_title="3. Data Types & Formatting Issues",
        title="Numbers Stored as Text",
        description="Detects currency/comma/percent formatted numbers, leading apostrophes, or text values in numeric columns.",
    ),
    TagSpec(
        tag="dates",
        category_key="formatting",
        category_title="3. Data Types & Formatting Issues",
        title="Inconsistent Date Formats",
        description="Detects columns mixing multiple date formats or containing invalid calendar dates.",
    ),
    TagSpec(
        tag="whitespace-case",
        category_key="formatting",
        category_title="3. Data Types & Formatting Issues",
        title="Leading/Trailing Whitespace & Case Inconsistency",
        description="Detects cells with leading/trailing whitespace and columns with inconsistent casing.",
    ),
    TagSpec(
        tag="hidden-chars",
        category_key="formatting",
        category_title="3. Data Types & Formatting Issues",
        title="Hidden Characters & Embedded Newlines",
        description="Detects zero-width characters, non-breaking spaces, control characters, and embedded newlines.",
    ),
)

TAG_MAP: dict[str, TagSpec] = {spec.tag: spec for spec in TAG_SPECS}
ALL_TAGS: tuple[str, ...] = tuple(spec.tag for spec in TAG_SPECS)

CATEGORY_TAGS: dict[str, tuple[str, ...]] = {
    "structure": ("encoding", "delimiters", "columns", "empty-rows"),
    "missing-duplicates": ("nulls", "duplicate-rows", "duplicate-keys"),
    "duplicates": ("nulls", "duplicate-rows", "duplicate-keys"),
    "formatting": ("numeric-text", "dates", "whitespace-case", "hidden-chars"),
    "types": ("numeric-text", "dates", "whitespace-case", "hidden-chars"),
}


def resolve_tags(requested: Iterable[str]) -> list[str]:
    """Resolve user-supplied tag names, category tags, and 'all' into an ordered unique list."""
    tokens: list[str] = []
    for item in requested:
        for part in item.split(","):
            cleaned = part.strip().lower()
            if cleaned:
                tokens.append(cleaned)

    if not tokens or "all" in tokens:
        return list(ALL_TAGS)

    selected_set: set[str] = set()
    unknown: list[str] = []

    for token in tokens:
        if token in TAG_MAP:
            selected_set.add(token)
        elif token in CATEGORY_TAGS:
            selected_set.update(CATEGORY_TAGS[token])
        else:
            unknown.append(token)

    if unknown:
        valid = ", ".join(["all", *CATEGORY_TAGS.keys(), *ALL_TAGS])
        raise ValueError(
            f"Unknown tag(s): {', '.join(unknown)}. Valid tags: {valid}"
        )

    # Preserve canonical display order
    return [tag for tag in ALL_TAGS if tag in selected_set]
