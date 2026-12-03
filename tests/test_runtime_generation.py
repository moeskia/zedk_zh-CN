import csv
import json
import re
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import generate_runtime as generator


def codes(path):
    data = bytes(int(value, 16) for value in re.findall(r"0x([0-9a-f]{2})", path.read_text(encoding="ascii")))
    _, narrow, wide = struct.unpack_from("<IHH", data)
    return ({int.from_bytes(data[offset:offset + 2], "little") for offset in range(8, 8 + narrow * 22, 22)} |
            {int.from_bytes(data[offset:offset + 2], "little") for offset in range(8 + narrow * 22, len(data), 44)})


class RuntimeGenerationTests(unittest.TestCase):
    def fixture(self, root):
        (root / "i18n/oem").mkdir(parents=True)
        with (root / "i18n/oem/a.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(("module", "string_id", "source_text", "translation"))
            writer.writerow(("test", 2, "Chinese", "中"))
        (root / "i18n/native-test.json").write_text(json.dumps({"translation": "龙", "literals": ["兔"]}), encoding="utf-8")
        (root / "i18n/oem/contextual-help.json").write_text(json.dumps({
            "firmware": {"image_version": "test", "bios_sha256": "0" * 64},
            "entries": [{"formset_guid": "12345678-1234-5678-9abc-def012345678",
                          "question_id": 1, "translation": "龙"}],
        }), encoding="utf-8")
        (root / "i18n/native-context-help.json").write_text(json.dumps({"entries": []}), encoding="utf-8")
        (root / "src/suite").mkdir(parents=True)
        (root / "src/native.c").write_text('CHAR16 *Text = L"狮";', encoding="utf-8")
        (root / "src/suite/test.nsh").write_text("echo 猫\n", encoding="utf-16")
        edk = root / "edk"
        (edk / "MdePkg").mkdir(parents=True)
        (edk / "MdePkg/MdePkg.dec").write_text("[Defines]\n", encoding="ascii")
        module = edk / "MdeModulePkg/Fake"
        module.mkdir(parents=True)
        (module / "Fake.uni").write_text('#langdef zh-CN "简体中文"\n#string TEST #language zh-CN "文"\n', encoding="utf-8")
        (module / "Fake.inf").write_text("FILE_GUID = 12345678-1234-5678-9abc-123456789abc\n", encoding="ascii")
        (module / "Fake.h").write_bytes(b"// legacy comment \x82\r\n#define TEST_GUID \\\r\n" +
                                         b" {0x98765432,0x1234,0x5678,{0x90,0xab,0x12,0x34,0x56,0x78,0x9a,0xbc}}\r\n")
        (module / "Fake.c").write_text("EFI_GUID mTest = TEST_GUID;\nVOID F(VOID) { HiiAddPackages (&mTest, 0, 0); }", encoding="ascii")
        return edk, module

    def test_source_generation_resolves_macro_alias_and_collects_all_text_sources(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            edk, _ = self.fixture(root)
            output = root / "generated"
            with patch.object(generator, "ROOT", root), patch.object(generator, "OUT", output):
                generator.generate([edk], [])
            self.assertTrue(set(map(ord, "中龙兔狮猫文简体中文")) <= codes(output / "FontData.c"))
            owned = (output / "OwnedGuids.h").read_text(encoding="ascii")
            self.assertIn("0x98765432", owned)
            self.assertIn("0x12345678", owned)
            self.assertIn("RUNTIME_OWNED_GUID_COUNT 2", owned)

    def test_unresolved_native_package_guid_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            edk, module = self.fixture(root)
            (module / "Fake.c").write_text("VOID F(VOID) { HiiAddPackages (&UnresolvedOwner, 0, 0); }", encoding="ascii")
            with patch.object(generator, "ROOT", root), patch.object(generator, "OUT", root / "generated"):
                with self.assertRaisesRegex(ValueError, "UnresolvedOwner"):
                    generator.generate([edk], [])
            self.assertFalse((root / "generated/OwnedGuids.h").exists())

    def test_non_bmp_or_surrogate_fonts_are_rejected(self):
        for code in (0x10000, 0xD800, 0x110000):
            with self.subTest(code=code), self.assertRaises(ValueError):
                generator.font_package({code})

    def test_generated_font_covers_all_catalogs_and_native_output(self):
        required = set()
        for table in (ROOT / "i18n").rglob("*.csv"):
            with table.open(encoding="utf-8-sig", newline="") as handle:
                for row in csv.DictReader(handle):
                    required.update(ord(ch) for ch in row.get("translation", "") if ord(ch) >= 0x80)
        for catalog in (ROOT / "i18n").glob("native-*.json"):
            for text in generator.strings(json.loads(generator.read_text(catalog))):
                required.update(ord(ch) for ch in text if ord(ch) >= 0x80)
        for entry in generator.load_entries(ROOT / "i18n/oem/contextual-help.json", ROOT / "i18n/native-context-help.json")[1]:
            required.update(ord(ch) for ch in entry["translation"] if ord(ch) >= 0x80)
        for text in generator.FALLBACK_HELP.values():
            required.update(ord(ch) for ch in text if ord(ch) >= 0x80)
        for source in (ROOT / "src").rglob("*"):
            if source.suffix.lower() in (".c", ".h", ".nsh", ".txt", ".rs"):
                required.update(ord(ch) for ch in generator.read_text(source) if ord(ch) >= 0x80)
        required.difference_update({0xFEFF, 0xFFF0, 0xFFF1})
        present = codes(ROOT / "src/efi/Zedk/Localization/Generated/FontData.c")
        missing = sorted(required - present)
        self.assertFalse(missing, "regenerate fonts after translation: " + ", ".join(f"U+{code:04X}" for code in missing[:32]))
        runtime = (ROOT / "src/efi/Zedk/Localization/Generated/RuntimeStrings.h").read_text(encoding="ascii")
        self.assertNotIn("\\xfff0", runtime)
        self.assertNotIn("\\xfff1", runtime)

    def test_unloaduuid_package_is_in_generated_owned_guids(self):
        owned = (ROOT / "src/efi/Zedk/Localization/Generated/OwnedGuids.h").read_text(encoding="ascii")
        self.assertIn("0x80e3f56,0xec77,0x461b,{0x9f,0xe5,0x6f,0xda,0xa4,0xa2,0x14,0xb1}", owned)

    def test_oem_csv_change_requires_font_regeneration(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            edk, _ = self.fixture(root)
            output = root / "src/efi/Zedk/Localization/Generated"
            with patch.object(generator, "ROOT", root), patch.object(generator, "OUT", output):
                generator.generate([edk], [])
            with patch(__name__ + ".ROOT", root):
                self.test_generated_font_covers_all_catalogs_and_native_output()
                with (root / "i18n/oem/a.csv").open("a", encoding="utf-8", newline="") as handle:
                    csv.writer(handle).writerow(("test", 3, "New glyph", "麤"))
                with self.assertRaisesRegex(AssertionError, r"U\+9EA4"):
                    self.test_generated_font_covers_all_catalogs_and_native_output()

    def test_runtime_has_no_legacy_slot_or_binary_patch_dependency(self):
        source = "\n".join(path.read_text(encoding="utf-8")
                           for folder in ("src/efi/Zedk/Localization", "src/efi/Zedk/ZedkLauncher")
                           for path in (ROOT / folder).glob("*.c"))
        for legacy in ("fr-FR", "BootCore.efi", "patch_static_pe", "AmiSetupFormSetVar", "PlatformLang"):
            self.assertNotIn(legacy, source)
        parser = (ROOT / "tools/hii_strings.py").read_text(encoding="utf-8")
        self.assertNotIn("def rebuild_package", parser)
        self.assertNotIn("def build(", parser)
