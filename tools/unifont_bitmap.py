from __future__ import annotations

import gzip
from functools import lru_cache
from pathlib import Path

FONT_DATA = Path(__file__).resolve().parent.parent / "assets" / "unifont-18.0.01.hex.gz"
CELL_HEIGHT = 19
TOP_PADDING = 1


@lru_cache(maxsize=1)
def load_glyphs() -> dict[int, bytes]:
    glyphs = {}
    with gzip.open(FONT_DATA, "rt", encoding="ascii") as handle:
        for line in handle:
            codepoint, bitmap = line.rstrip().split(":", 1)
            value = bytes.fromhex(bitmap)
            if len(value) not in (16, 32):
                raise ValueError(f"unsupported Unifont glyph width for U+{codepoint}")
            glyphs[int(codepoint, 16)] = value
    return glyphs


def wide_rows(codepoint: int) -> tuple[bytes, bytes]:
    bitmap = load_glyphs().get(codepoint)
    if bitmap is None:
        raise ValueError(f"Unifont has no glyph for U+{codepoint:04X}")
    left = bytearray(CELL_HEIGHT)
    right = bytearray(CELL_HEIGHT)
    if len(bitmap) == 32:
        for row in range(16):
            left[TOP_PADDING + row] = bitmap[row * 2]
            right[TOP_PADDING + row] = bitmap[row * 2 + 1]
    else:
        for row in range(16):
            centered = bitmap[row] << 4
            left[TOP_PADDING + row] = (centered >> 8) & 0xFF
            right[TOP_PADDING + row] = centered & 0xFF
    return bytes(left), bytes(right)


def narrow_rows(codepoint: int) -> bytes:
    bitmap = load_glyphs().get(codepoint)
    if bitmap is None or len(bitmap) != 16:
        raise ValueError(f"Unifont has no 8x16 glyph for U+{codepoint:04X}")
    bottom_padding = CELL_HEIGHT - TOP_PADDING - len(bitmap)
    if 0x2500 <= codepoint <= 0x259F:
        # 图形字格需上下衔接；只延伸边缘，不缩放 16 行原始点阵。
        if codepoint == 0x2591:
            return bitmap[-TOP_PADDING:] + bitmap + bitmap[:bottom_padding]
        return bitmap[:1] * TOP_PADDING + bitmap + bitmap[-1:] * bottom_padding
    return b"\0" * TOP_PADDING + bitmap + b"\0" * bottom_padding
