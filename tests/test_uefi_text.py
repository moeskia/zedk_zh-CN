import csv
import sys
import unicodedata
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from uefi_text import NARROW_CHAR, WIDE_CHAR, console_text, display_cells, plain_cells
from unifont_bitmap import load_glyphs


class UefiTextTests(unittest.TestCase):
    def test_mixed_width_runs(self):
        self.assertEqual(console_text("AMD CBS 123"), "AMD CBS 123")
        self.assertEqual(console_text("AMD 中文 16GB"),
                         "AMD " + WIDE_CHAR + "中文" + NARROW_CHAR + " 16GB")
        self.assertEqual(console_text("中文A文"),
                         WIDE_CHAR + "中文" + NARROW_CHAR + "A" + WIDE_CHAR + "文" + NARROW_CHAR)
        self.assertEqual(console_text("中文")[-1], NARROW_CHAR)
        self.assertEqual(console_text(""), "")

    def test_controls_and_escape_sequences(self):
        value = "中\r\n文\tASCII\x1b[31m文\x1b[0m"
        encoded = console_text(value)
        self.assertEqual(encoded.replace(NARROW_CHAR, "").replace(WIDE_CHAR, ""), value)
        self.assertIn("\x1b[31m", encoded)
        self.assertIn("\x1b[0m", encoded)
        self.assertEqual(display_cells("\x1b[31mabc\x1b[0m"), 3)
        self.assertEqual(plain_cells("中\tA"), 9)
        self.assertEqual(plain_cells("中文\r\nABC"), 4)

    def test_explicit_width_measurement(self):
        self.assertEqual(display_cells("中文"), 2)
        self.assertEqual(plain_cells("中文"), 4)
        self.assertEqual(display_cells("A" + WIDE_CHAR + "中文" + NARROW_CHAR + "!"), 6)
        self.assertEqual(display_cells(WIDE_CHAR + "AB" + NARROW_CHAR), 4)
        self.assertEqual(display_cells(console_text("中文\nABCDE")), 5)

    def test_canonicalization_is_idempotent(self):
        for value in ("", "ASCII", "中文A文", "中\r\n文",
                      WIDE_CHAR + WIDE_CHAR + "ASCII" + NARROW_CHAR,
                      NARROW_CHAR + "中文" + WIDE_CHAR):
            encoded = console_text(value)
            self.assertEqual(console_text(encoded), encoded)

    def test_translation_widths_match_font(self):
        glyphs = load_glyphs()
        for table in sorted((ROOT / "i18n/oem").glob("*.csv")):
            with table.open(encoding="utf-8-sig", newline="") as handle:
                for row in csv.DictReader(handle):
                    value = row["translation"]
                    self.assertEqual(console_text(console_text(value)), console_text(value))
                    for char in value:
                        if not char.isprintable():
                            continue
                        expected = 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1
                        self.assertEqual(len(glyphs[ord(char)]) // 16, expected,
                                         f"{table.name}: U+{ord(char):04X}")
                        self.assertEqual(display_cells(console_text(char)), expected)


if __name__ == "__main__":
    unittest.main()
