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
        for body in (b"\x14A", b"\xFF\0", b"\x21\x02", b"\x14A\0",
                     b"\x20\x01", b"\x22", b"\x11", b"\x16\x01"):
            self.assertEqual(hii.find_packages(package(body=body)), [])

    def test_duplicate_consumes_one_string_id_and_two_payload_bytes(self):
        body = b"\x14" + "甲\0".encode("utf-16le")
        body += b"\x20\x01\x00\x20\x02\x00\x14" + "乙\0".encode("utf-16le") + b"\0"
        parsed = hii.parse_package(package(body=body), 0)
        self.assertEqual(hii.string_texts(parsed), {1: "甲", 2: "甲", 3: "甲", 4: "乙"})
        self.assertEqual(parsed["blocks"][1]["raw"], b"\x20\x01\x00")

    def test_extensions_skip_their_full_length_without_consuming_string_ids(self):
        for kind, width in ((0x30, 1), (0x31, 2), (0x32, 4)):
            payload = b"\0\xff\x20\x14"
            length = 2 + width + len(payload)
            extension = bytes((kind, 0x40)) + length.to_bytes(width, "little") + payload
            body = extension + b"\x14" + "文\0".encode("utf-16le") + b"\0"
            with self.subTest(kind=kind):
                parsed = hii.parse_package(package(body=body), 0)
                self.assertEqual(hii.string_texts(parsed), {1: "文"})
                self.assertEqual(parsed["blocks"][0]["raw"], extension)

    def test_extension_length_and_payload_must_stay_inside_package(self):
        for kind, width in ((0x30, 1), (0x31, 2), (0x32, 4)):
            for length in (0, 1 + width, 30):
                body = bytes((kind, 0x40)) + length.to_bytes(width, "little") + b"\0"
                with self.subTest(kind=kind, length=length), self.assertRaises(ValueError):
                    hii.parse_package(package(body=body) + bytes(100), 0)

    def test_unterminated_ucs2_cannot_read_a_terminator_in_next_package(self):
        with self.assertRaises(ValueError):
            hii.parse_package(package(body=b"\x14A\0") + b"\0\0", 0)
