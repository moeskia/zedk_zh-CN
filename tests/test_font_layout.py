import csv
import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from generate_runtime import UEFI_UI_GLYPHS, font_package
from unifont_bitmap import TOP_PADDING, load_glyphs, narrow_rows


class FontLayoutTests(unittest.TestCase):
    def check_wide_record(self, codepoint, record):
        source = load_glyphs()[codepoint]
        rows = ([int.from_bytes(source[y:y + 2], "big") for y in range(0, 32, 2)]
                if len(source) == 32 else [value << 4 for value in source])
        rows = [0] * TOP_PADDING + rows + [0] * (3 - TOP_PADDING)
        decoded = [(left << 8) | right for left, right in zip(record[3:22], record[22:41])]
        self.assertEqual(len(record), 44)
        self.assertEqual(int.from_bytes(record[:2], "little"), codepoint)
        self.assertEqual(decoded, rows, f"U+{codepoint:04X}")
        self.assertEqual(record[41:44], bytes(3))

    def test_preview_package(self):
        chars = set(range(0x20, 0x7F)) | UEFI_UI_GLYPHS
        for table in (ROOT / "i18n/oem").glob("*.csv"):
            with table.open(encoding="utf-8-sig", newline="") as handle:
                for row in csv.DictReader(handle):
                    chars.update(ord(ch) for ch in row["translation"] if ord(ch) > 0x7F)
        package = font_package(chars)
        header, narrow_count, wide_count = struct.unpack_from("<IHH", package)
        self.assertEqual(header >> 24, 7)
        self.assertEqual(header & 0xFFFFFF, len(package))
        found = set()
        offset = 8
        for _ in range(narrow_count):
            record = package[offset:offset + 22]
            code = int.from_bytes(record[:2], "little")
            self.assertEqual(record[3:], narrow_rows(code))
            self.assertEqual(len(load_glyphs()[code]), 16)
            found.add(code)
            offset += 22
        previous = -1
        for _ in range(wide_count):
            record = package[offset:offset + 44]
            code = int.from_bytes(record[:2], "little")
            self.assertGreater(code, previous)
            previous = code
            self.assertEqual(record[2], 2)
            self.check_wide_record(code, record)
            found.add(code)
            offset += 44
        self.assertEqual(found, chars)
        self.assertEqual(offset, len(package))

    def test_console_graphics_cells(self):
        for char in "─│┌┐└┘╔╗╚╝═║█░▲►▼◄←↑→↓":
            self.assertIn(ord(char), UEFI_UI_GLYPHS)
            self.assertEqual(len(narrow_rows(ord(char))), 19)
        self.assertEqual(narrow_rows(ord("│")), bytes([0x08]) * 19)
        self.assertEqual(narrow_rows(ord("█")), bytes([0xFF]) * 19)
        self.assertEqual(narrow_rows(ord("░")), bytes([0x22, 0x88]) * 9 + bytes([0x22]))

    def test_native_required_glyphs(self):
        package = font_package({ord("中"), ord("文"), ord("A")})
        _, narrow, wide = struct.unpack_from("<IHH", package)
        self.assertEqual((narrow, wide), (1, 2))
        for offset in (30, 74):
            record = package[offset:offset + 44]
            self.check_wide_record(int.from_bytes(record[:2], "little"), record)
