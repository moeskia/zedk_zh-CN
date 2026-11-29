import hashlib
import json
import struct
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import oem_forms

GUID = uuid.UUID("b04535e3-3004-4946-9eb7-149428983053").bytes_le
END = b"\x29\x02"


def op(code, data=b"", scope=False):
    return bytes((code, len(data) + 2 | (0x80 if scope else 0))) + data


def package(body):
    return (len(body) + 4).to_bytes(3, "little") + b"\x02" + body


def forms(questions=b"", size=16, store=None):
    if store is None:
        store = op(0x24, GUID + struct.pack("<HH", 1, size) + b"Test\0")
    return package(op(0x0E, GUID + struct.pack("<HHB", 1, 2, 0), True) + store +
                   op(1, struct.pack("<HH", 1, 1), True) + questions + END + END)


def question(code=7, offset=0, width=1, minimum=0, maximum=20, body=b"", qid=1, store=1):
    kind = {1: 0, 2: 1, 4: 2, 8: 3}[width]
    data = struct.pack("<HHHHHB", 1, 2, qid, store, offset, 0) + bytes((0x10 | kind,))
    data += minimum.to_bytes(width, "little") + maximum.to_bytes(width, "little") + bytes(width)
    return op(code, data, True) + body + END


def option(value, width=1, flags=0):
    return op(9, struct.pack("<HBB", 1, flags, {1: 0, 2: 1, 4: 2, 8: 3}[width]) +
              value.to_bytes(width, "little"))


def default(value, width=1, default_id=0):
    return op(0x5B, struct.pack("<HB", default_id, {1: 0, 2: 1, 4: 2, 8: 3}[width]) +
              value.to_bytes(width, "little"))


def strings():
    data = bytearray(52)
    data[3] = 4
    struct.pack_into("<II", data, 4, 52, 52)
    data[46:52] = b"en-US\0"
    data.extend(b"\x14A\0\0\0\0")
    data[:3] = len(data).to_bytes(3, "little")
    return bytes(data)


class IfrSeedTests(unittest.TestCase):
    def test_numeric_minimum_and_first_option_seed_only_question_bytes(self):
        raw = forms(question(offset=2, width=2, minimum=0x123, maximum=0xFFF) +
                    question(5, offset=7, qid=2, body=option(4) + option(2)), size=10)
        result = oem_forms.parse_forms(raw)
        self.assertEqual(result["memory"], b"\0\0\x23\x01\0\0\0\x04\0\0")
        self.assertEqual(result["seed_operations"], {"numeric_min": 1, "first_oneof_option": 1})
        self.assertEqual(result["question_count"], 2)

    def test_explicit_standard_default_wins_regardless_of_later_options(self):
        for body in (default(3) + option(1) + option(2, flags=0x10) + option(3),
                     option(1) + option(2, flags=0x10) + option(3) + default(3)):
            with self.subTest(body=body.hex()):
                result = oem_forms.parse_forms(forms(question(5, body=body)))
                self.assertEqual(result["memory"][0], 3)
                self.assertEqual(result["seed_operations"], {"explicit_standard_default": 1})

    def test_option_flag_0x10_and_standard_default_id_zero(self):
        oneof = question(5, body=option(1, flags=0x20) + option(2, flags=0x10) +
                         option(3) + default(3, default_id=1))
        numeric = question(offset=1, qid=2, minimum=7, body=default(9, default_id=1))
        result = oem_forms.parse_forms(forms(oneof + numeric))
        self.assertEqual(result["memory"][:2], b"\x02\x07")

    def test_nested_scope_keeps_the_owning_question(self):
        body = op(0x0A, scope=True) + option(2, flags=0x10) + END + option(3)
        result = oem_forms.parse_forms(forms(question(5, body=body)))
        self.assertEqual(result["memory"][0], 2)

    def test_u64_boundary_and_default_preserve_exact_width(self):
        raw = forms(question(offset=2, width=8, maximum=2**64 - 1,
                             body=default(0xABCDEF0198765432, width=8)), size=10)
        self.assertEqual(oem_forms.parse_forms(raw)["memory"],
                         b"\0\0" + bytes.fromhex("3254769801efcdab"))

    def test_package_and_opcode_boundaries_fail_closed(self):
        good = forms(question())
        bad_length = bytearray(good)
        bad_length[0] ^= 1
        cases = [b"", good[:-1], bytes(bad_length), package(good[4:] + END),
                 package(good[4:-1]), package(good[4:-2]),
                 package(good[4:-4] + b"\x07\x00" + END + END),
                 package(good[4:-4] + b"\x07\x7f" + END + END)]
        for raw in cases:
            with self.subTest(raw=raw.hex()):
                with self.assertRaises(ValueError):
                    oem_forms.parse_forms(raw)

    def test_scope_and_store_constraints_fail_closed(self):
        examples = [
            forms(question(offset=16), size=16),
            forms(question(offset=15, width=2), size=16),
            forms(question(store=2)),
            forms(question(qid=0)),
            forms(question() + question(qid=2)),
            forms(question() + question(offset=2)),
            forms(question(), store=op(0x26, GUID + bytes(12))),
            forms(question(), store=op(0x25, GUID + bytes(2))),
            forms(question(), store=op(0x24, GUID + struct.pack("<HH", 1, 16) + b"Bad")),
            forms(question(), store=b""),
            forms(default(2)),
            forms(option(2)),
            forms(question(6)),
        ]
        for raw in examples:
            with self.subTest(raw=raw.hex()):
                with self.assertRaises(ValueError):
                    oem_forms.parse_forms(raw)

    def test_invalid_or_ambiguous_defaults_are_rejected(self):
        examples = [
            question(body=default(3, width=2)),
            question(body=default(21)),
            question(body=default(3) + default(4)),
            question(body=option(2)),
            question(5),
            question(5, body=option(2, flags=0x10) + option(3, flags=0x10)),
            question(5, body=option(2) + default(3)),
            question(5, body=option(2, width=2)),
            question(body=op(0x5B, struct.pack("<HB", 0, 8), scope=True) + END),
        ]
        for raw in examples:
            with self.subTest(raw=raw.hex()):
                with self.assertRaises(ValueError):
                    oem_forms.parse_forms(forms(raw))

    def test_refs_must_target_local_forms(self):
        reference = op(0x0F, struct.pack("<HHHHHBH", 1, 2, 1, 0, 0, 0, 2))
        with self.assertRaisesRegex(ValueError, "REF"):
            oem_forms.parse_forms(forms(reference))
        reference = op(0x0F, struct.pack("<HHHHHBH", 1, 2, 1, 0, 0, 0, 1))
        self.assertEqual(oem_forms.parse_forms(forms(reference))["form_ids"], [1])

    def test_package_discovery_requires_unique_complete_packages(self):
        form = forms(question())
        string = strings()
        first, second, parsed, offsets = oem_forms.extract_packages(b"MZ" + form + string)
        self.assertEqual(first, form)
        self.assertEqual(second, string)
        self.assertEqual(parsed["memory"], bytes(16))
        self.assertEqual(offsets["forms_pe32_offset"], 2)
        for raw in (form, string, form + form + string, form + string + string, form + string[:-1]):
            with self.subTest(raw=raw.hex()):
                with self.assertRaises(ValueError):
                    oem_forms.extract_packages(raw)


class FirmwareTests(unittest.TestCase):
    def test_wrong_bios_is_rejected_before_loading_parser(self):
        with mock.patch("oem_forms.importlib.metadata.version", side_effect=AssertionError("parser dependency touched")):
            with self.assertRaisesRegex(ValueError, "unsupported BIOS"):
                oem_forms.extract_firmware(b"wrong BIOS")

    def test_input_path_cannot_be_overwritten_by_header_or_report(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "bios.bin"
            source.write_bytes(b"original")
            with self.assertRaisesRegex(ValueError, "overwrite"):
                oem_forms.generate(source, source)
            json_source = Path(directory) / "bios.json"
            json_source.write_bytes(b"original")
            with self.assertRaisesRegex(ValueError, "overwrite"):
                oem_forms.generate(json_source, Path(directory) / "bios.h")
            self.assertEqual(source.read_bytes(), b"original")
            self.assertEqual(json_source.read_bytes(), b"original")

    def test_original_private_bios_and_deterministic_generation(self):
        source = ROOT / "inputs" / "bios" / "M6501RMAS.313"
        if not source.is_file():
            self.skipTest("private original BIOS is not present")
        before = hashlib.sha256(source.read_bytes()).hexdigest()
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "oem_forms_data.h"
            report = oem_forms.generate(source, output)
            first = output.read_bytes()
            first_report = output.with_suffix(".json").read_bytes()
            self.assertNotIn(b"\r", first)
            self.assertNotIn(b"\r", first_report)
            self.assertEqual(json.loads(first_report), report)
            oem_forms.generate(source, output)
            self.assertEqual(output.read_bytes(), first)
            self.assertEqual(output.with_suffix(".json").read_bytes(), first_report)
            for name, count in (("CBS", 84), ("PBS", 24)):
                module = report["modules"][name]
                self.assertEqual(len(module["form_ids"]), count)
                self.assertTrue(module["original_package_bytes_preserved"])
                for kind in ("Forms", "Strings", "Memory"):
                    self.assertIn(f"static const UINT8 g{name}{kind}[]".encode(), first)
                for key in ("forms_sha256", "strings_sha256", "pe32_sha256"):
                    self.assertEqual(module[key], oem_forms.MODULES[name][key])
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), before)


if __name__ == "__main__":
    unittest.main()
