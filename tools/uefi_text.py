"""Encode UEFI console width runs and measure their character-cell layout."""
import re
import unicodedata

NARROW_CHAR = "\ufff0"
WIDE_CHAR = "\ufff1"
TOKENS = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|.)|.", re.DOTALL)


def console_text(text: str) -> str:
    """Canonicalize width controls; return to narrow mode before the next string."""
    result = []
    width = 1
    for token in TOKENS.findall(text):
        if token in (NARROW_CHAR, WIDE_CHAR):
            continue
        if len(token) == 1 and unicodedata.category(token) not in ("Cc", "Cf"):
            next_width = 2 if unicodedata.east_asian_width(token) in ("W", "F") else 1
            if next_width != width:
                result.append(WIDE_CHAR if next_width == 2 else NARROW_CHAR)
                width = next_width
        result.append(token)
    if width == 2:
        result.append(NARROW_CHAR)
    return "".join(result)


def display_cells(text: str) -> int:
    """Measure explicit UEFI width runs (initially narrow), returning the widest line."""
    width = 1
    column = 0
    longest = 0
    for token in TOKENS.findall(text):
        if token == NARROW_CHAR:
            width = 1
        elif token == WIDE_CHAR:
            width = 2
        elif token in ("\r", "\n"):
            column = 0
        elif token == "\t":
            column = (column // 8 + 1) * 8
        elif token == "\b":
            column = max(0, column - 1)
        elif len(token) == 1 and unicodedata.category(token) not in ("Cc", "Cf"):
            column += width
        longest = max(longest, column)
    return longest


def plain_cells(text: str) -> int:
    """Measure unencoded Unicode text by native wide/narrow character widths."""
    return display_cells(console_text(text))
