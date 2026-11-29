import copy
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import native_hii_catalog as native
from runtime_strings import load_source_translations, load_translations, write_header

CATALOG = ROOT / "i18n/native-generic-hii.json"
EDK = ROOT / "dependencies/edk2"


class NativeHiiCatalogTests(unittest.TestCase):
    def setUp(self):
        if not (EDK / "MdePkg/MdePkg.dec").is_file():
            self.skipTest("Initialized pinned EDK II source is required")

    def test_frozen_catalog_exactly_covers_locked_uni_tokens(self):
        pairs = native.load_catalog(EDK, CATALOG)
        self.assertEqual(len(pairs), 183)
        self.assertIn(("Secure Boot Configuration", "安全启动配置"), pairs)
        self.assertIn(("Driver Health Manager", "驱动程序健康管理器"), pairs)
        self.assertIn(("OVMF Platform Configuration", "OVMF 平台配置"), pairs)
        self.assertIn(("iSCSI Configuration", "iSCSI 配置"), pairs)
        self.assertIn(("VARIABLE_AUTHENTICATION_2", "VARIABLE_AUTHENTICATION_2"), pairs)
        self.assertTrue(any("\r\n" in source and "\r\n" in translated for source, translated in pairs))

    def test_hash_token_text_placeholders_and_commit_drift_fail_closed(self):
        original = json.loads(CATALOG.read_text(encoding="utf-8"))
        resource = native.SOURCES[0]
        for kind in ("hash", "token", "source", "format", "commit", "guid", "registration", "dynamic"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as directory:
                data = copy.deepcopy(original)
                content = data["sources"][resource]
                if kind == "hash":
                    content["sha256"] = "0" * 64
                elif kind == "token":
                    del content["strings"]["STR_SECUREBOOT_TITLE"]
                elif kind == "source":
                    content["strings"]["STR_SECUREBOOT_TITLE"]["source"] += " "
                elif kind == "format":
                    content["strings"]["STR_SIGNATURE_LIST_NAME_FORMAT"]["translation"] = "丢失占位符"
                elif kind == "guid":
                    content["package_guid"] = "00000000-0000-0000-0000-000000000000"
                elif kind == "registration":
                    content["registration"]["symbol"] = "WrongPackageGuid"
                elif kind == "dynamic":
                    content["dynamic_strings"]["STR_SECURE_BOOT_STATE_CONTENT"][0]["source"] = "WrongState"
                else:
                    data["source_commit"] = "0" * 40
                catalog = Path(directory) / "catalog.json"
                catalog.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                with self.assertRaises(ValueError):
                    native.load_catalog(EDK, catalog)

    def test_oem_id_rows_stay_identical_and_generic_pairs_are_fallback_only(self):
        tables = sorted((ROOT / "i18n/oem").glob("*.csv"))
        rows, _ = load_translations(tables)
        original_rows = list(rows)
        pairs = native.load_catalog(EDK, CATALOG)
        fallback, ambiguous = load_source_translations(tables, pairs)
        mapping = dict(fallback)
        self.assertIn("Secure Boot Configuration", mapping)
        self.assertIn("Enabled", ambiguous)
        self.assertNotIn("Enabled", mapping)
        self.assertNotIn("VARIABLE_AUTHENTICATION_2", mapping)
        with tempfile.TemporaryDirectory() as directory:
            header = Path(directory) / "RuntimeStrings.h"
            write_header(rows, header, fallback, pairs)
            text = header.read_text(encoding="ascii")
        self.assertEqual(rows, original_rows)
        self.assertIn("    {0,", text)
        self.assertIn("#define RUNTIME_MAX_STRING_ID 1270", text)

    def test_id_zero_never_uses_firmware_id_index(self):
        compiler = shutil.which("gcc")
        if not compiler:
            self.skipTest("GCC is required for the production runtime probe")
        include = [EDK / "MdePkg/Include", EDK / "MdePkg/Include/X64",
                   EDK / "MdeModulePkg/Include", ROOT / "src/efi/Zedk/Include"]
        production = ROOT / "src/efi/Zedk/Localization/RuntimeHii.c"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "Generated").mkdir()
            (path / "RuntimeHii.c").write_text(production.read_text(encoding="utf-8"), encoding="utf-8")
            (path / "Generated/OwnedGuids.h").write_text(
                "static CONST EFI_GUID gRuntimeOwnedGuids[] = {{0}};\n#define RUNTIME_OWNED_GUID_COUNT 0\n", encoding="ascii")
            (path / "Generated/RuntimeStrings.h").write_text(
                'static const RT_TRANSLATION gRuntimeTranslations[] = {{0,L"Poison",L"X"},{2,L"Menu",L"Y"}};\n'
                'static const UINT16 gRuntimeOffsets[] = {0,1,1,2};\n'
                'static const UINT16 gRuntimeSourceIndex[] = {0};\n'
                '#define RUNTIME_MAX_STRING_ID 2\n#define RUNTIME_SOURCE_COUNT 0\n'
                '#define RUNTIME_SOURCE_BYTES 16\n#define RUNTIME_TRANSLATION_BYTES 4\n', encoding="ascii")
            probe = path / "probe.c"
            probe.write_text('#include <assert.h>\n#include "RuntimeHii.c"\nint main(void) { '
                             'assert(!RuntimeLookupText(0,L"Poison")); '
                             'assert(!RuntimeLookupText(1,L"Poison")); '
                             'assert(RuntimeLookupText(2,L"Menu")); return 0; }\n', encoding="ascii")
            binary = path / ("probe.exe" if Path(compiler).suffix == ".exe" else "probe")
            command = [compiler, "-fshort-wchar", "-Wno-incompatible-pointer-types", "-Wno-discarded-qualifiers"]
            command += [item for folder in include for item in ("-I", str(folder))]
            command += [str(probe), str(ROOT / "tests/native_support.c"), "-o", str(binary)]
            built = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stderr)
            result = subprocess.run([str(binary)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_scoped_ambiguity_and_unchanged_rows_are_rejected_per_package(self):
        guid = "5daf50a5-ea81-4de2-8f9b-cabda9cf5c14"
        other = "4b47d616-a8d6-4552-9d44-ccad2e0f4cf9"
        scoped = [(guid, "Ambiguous", "有歧义"), (guid, "Ambiguous", "其他译文"),
                  (guid, "Protocol", "协议"), (guid, "Protocol", "Protocol"),
                  (guid, "English", "英语"),
                  (guid, "State", "状态"), (other, "State", "状态项")]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "RuntimeStrings.h"
            write_header([(2, "Other", "Other translation")], output, [], [], scoped)
            text = output.read_text(encoding="ascii")
        self.assertIn("#define RUNTIME_SCOPED_COUNT 2", text)

    def test_scoped_options_require_exact_package_guid_and_handle_export_errors(self):
        compiler = shutil.which("gcc")
        if not compiler:
            self.skipTest("GCC is required for the production runtime probe")
        include = [EDK / "MdePkg/Include", EDK / "MdePkg/Include/X64",
                   EDK / "MdeModulePkg/Include", ROOT / "src/efi/Zedk/Include"]
        pairs, scoped = native.load_catalogs(EDK, CATALOG)
        self.assertEqual(len({guid for guid, _, _ in scoped}), 4)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "Generated").mkdir()
            (path / "RuntimeHii.c").write_text((ROOT / "src/efi/Zedk/Localization/RuntimeHii.c").read_text(encoding="utf-8"), encoding="utf-8")
            (path / "Generated/OwnedGuids.h").write_text(
                "static CONST EFI_GUID gRuntimeOwnedGuids[] = {{0}};\n#define RUNTIME_OWNED_GUID_COUNT 0\n", encoding="ascii")
            write_header([(2, "Other", "Other translation")], path / "Generated/RuntimeStrings.h", [], [], scoped)
            shutil.copyfile(ROOT / "tests/runtime_hii_scoped_probe.c", path / "probe.c")
            binary = path / ("probe.exe" if Path(compiler).suffix == ".exe" else "probe")
            command = [compiler, "-fshort-wchar", "-Wno-incompatible-pointer-types", "-Wno-discarded-qualifiers"]
            command += [item for folder in include for item in ("-I", str(folder))]
            command += [str(path / "probe.c"), str(ROOT / "tests/native_support.c"), "-o", str(binary)]
            built = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stderr)
            result = subprocess.run([str(binary)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("SCOPED ALL PASS", result.stdout)


if __name__ == "__main__":
    unittest.main()
