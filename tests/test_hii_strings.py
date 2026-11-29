import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import hii_strings as hii


def package(language="zh-CN", body=None):
    lang = language.encode("ascii") + b"\0"
    size = 46 + len(lang)
    header = bytearray(size)
    body = body if body is not None else b"\x14" + "简体中文\0".encode("utf-16le") + b"\0"
    struct.pack_into("<III", header, 0, (size + len(body)) | (4 << 24), size, size)
    header[46:] = lang
    return bytes(header) + body


class ReadOnlyHiiTests(unittest.TestCase):
    def test_native_language_and_original_bytes(self):
        original = package()
        result = hii.parse_package(original, 0)
        self.assertEqual(result["language"], "zh-CN")
        self.assertEqual(hii.string_texts(result), {1: "简体中文"})
        self.assertEqual(original, package())

    def test_adjacent_packages_keep_languages(self):
        first, second = package("en-US"), package()
        found = hii.find_packages(first + second)
        self.assertEqual([item["language"] for item in found], ["en-US", "zh-CN"])
        self.assertEqual([item["offset"] for item in found], [0, len(first)])

    def test_skip_preserves_ids(self):
        body = b"\x21\x02\x00\x14" + "中文\0".encode("utf-16le") + b"\0"
        parsed = hii.parse_package(package(body=body), 0)
        self.assertEqual(hii.string_texts(parsed), {3: "中文"})

    def test_bad_length_and_language_are_rejected(self):
        data = bytearray(package())
        struct.pack_into("<I", data, 0, 0x04FFFFFF)
        with self.assertRaises(ValueError):
            hii.parse_package(bytes(data), 0)
        data = bytearray(package())
        data[46] = ord(";")
        with self.assertRaises(ValueError):
            hii.parse_package(bytes(data), 0)

    def test_truncated_blocks_are_not_discovered(self):
        for body in (b"\x14A", b"\xFF\0", b"\x21\x02"):
            self.assertEqual(hii.find_packages(package(body=body)), [])
