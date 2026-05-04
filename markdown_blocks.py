"""Utilities for splitting markdown answers into citation-aware blocks."""

from __future__ import annotations

import re
from typing import Any, Dict, List


CITATION_MARKER_PATTERN = re.compile(r"(\[资料\d+\])")
HEADING_PATTERN = re.compile(r"^(#{1,6})\s+.+$")
THEMATIC_BREAK_PATTERN = re.compile(r"^(?:-{3,}|_{3,}|\*{3,})\s*$")
TABLE_LINE_PATTERN = re.compile(r"^\|.+\|\s*$")
ORDERED_LIST_PATTERN = re.compile(r"^\d+[.)]\s+")
UNORDERED_LIST_PATTERN = re.compile(r"^[-*+]\s+")
REFERENCE_BLOCK_PATTERN = re.compile(r"\n+\s*(参考资料：|参考来源：)\s*\n", re.MULTILINE)


def strip_reference_block(text: str) -> str:
    stripped = str(text or "").strip()
    if not stripped:
        return ""

    match = REFERENCE_BLOCK_PATTERN.search(stripped)
    if match is None:
        return stripped
    return stripped[: match.start()].strip()


def dedupe_markers(markers: List[str]) -> List[str]:
    ordered: List[str] = []
    for marker in markers:
        marker_text = str(marker or "").strip()
        if marker_text and marker_text not in ordered:
            ordered.append(marker_text)
    return ordered


def extract_markers(text: str) -> List[str]:
    return dedupe_markers(CITATION_MARKER_PATTERN.findall(str(text or "")))


def strip_inline_markers(text: str) -> str:
    stripped = CITATION_MARKER_PATTERN.sub("", str(text or ""))
    return re.sub(r"[ \t]{2,}", " ", stripped).strip()


def block_to_plain_text(markdown: str) -> str:
    text = str(markdown or "")
    if not text.strip():
        return ""

    text = re.sub(r"^#{1,6}\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\d+[.)]\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"^[-*+]\s+", "", text, flags=re.MULTILINE)
    table_lines = []
    for line in text.splitlines():
        stripped_line = line.strip()
        if TABLE_LINE_PATTERN.match(stripped_line):
            cells = [cell.strip() for cell in stripped_line.strip("|").split("|")]
            table_lines.append(" | ".join(cell for cell in cells if cell))
        else:
            table_lines.append(stripped_line)
    text = "\n".join(table_lines)
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"__(.+?)__", r"\1", text)
    text = re.sub(r"`(.+?)`", r"\1", text)
    text = re.sub(r"\[(.+?)\]\((.+?)\)", r"\1", text)
    text = re.sub(r"\n{2,}", "\n", text)
    return re.sub(r"\s+", " ", text).strip()


def classify_markdown_line(line: str) -> str:
    stripped = str(line or "").strip()
    if not stripped:
        return "blank"
    if THEMATIC_BREAK_PATTERN.match(stripped):
        return "thematic_break"
    if HEADING_PATTERN.match(stripped):
        return "heading"
    if TABLE_LINE_PATTERN.match(stripped):
        return "table"
    if ORDERED_LIST_PATTERN.match(stripped) or UNORDERED_LIST_PATTERN.match(stripped):
        return "list_item"
    return "paragraph"


def build_markdown_blocks(answer_text: str) -> List[Dict[str, Any]]:
    body = strip_reference_block(answer_text)
    if not body:
        return []

    raw_blocks: List[Dict[str, str]] = []
    paragraph_lines: List[str] = []
    current_type = "paragraph"

    def flush_paragraph() -> None:
        nonlocal paragraph_lines
        if paragraph_lines:
            raw_blocks.append(
                {
                    "block_type": current_type,
                    "markdown": "\n".join(paragraph_lines).strip(),
                }
            )
            paragraph_lines = []

    for raw_line in body.splitlines():
        line = raw_line.rstrip()
        line_type = classify_markdown_line(line)
        if line_type == "blank":
            flush_paragraph()
            continue
        if line_type == "paragraph":
            current_type = "paragraph"
            paragraph_lines.append(line)
            continue

        flush_paragraph()
        if line_type == "table" and raw_blocks and raw_blocks[-1]["block_type"] == "table":
            raw_blocks[-1]["markdown"] = "{}\n{}".format(raw_blocks[-1]["markdown"], line).strip()
            continue

        raw_blocks.append({"block_type": line_type, "markdown": line.strip()})

    flush_paragraph()

    blocks: List[Dict[str, Any]] = []
    for raw_block in raw_blocks:
        markdown = str(raw_block.get("markdown", "")).strip()
        block_type = str(raw_block.get("block_type", "paragraph")).strip() or "paragraph"
        markers = extract_markers(markdown)
        cleaned_markdown = strip_inline_markers(markdown)
        if not cleaned_markdown and markers and blocks:
            blocks[-1]["markers"] = dedupe_markers(list(blocks[-1].get("markers", [])) + markers)
            continue
        if not cleaned_markdown:
            continue
        blocks.append(
            {
                "block_type": block_type,
                "markdown": cleaned_markdown,
                "text": block_to_plain_text(cleaned_markdown),
                "markers": markers,
                "is_heading": block_type == "heading" or cleaned_markdown.startswith("主题"),
            }
        )
    return blocks


def render_markdown_blocks(blocks: List[Dict[str, Any]]) -> str:
    rendered: List[str] = []
    for block in blocks:
        markdown = str(block.get("markdown", "")).strip()
        if not markdown:
            continue
        markers = dedupe_markers(block.get("markers", []))
        block_type = str(block.get("block_type", "paragraph")).strip() or "paragraph"
        if markers:
            marker_text = "".join(markers)
            if block_type == "table":
                rendered.append(markdown)
                rendered.append(marker_text)
            else:
                rendered.append("{} {}".format(markdown, marker_text).strip())
        else:
            rendered.append(markdown)
    return "\n\n".join(item for item in rendered if item).strip()
