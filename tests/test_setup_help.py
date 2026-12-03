import sys
import shutil
import subprocess
import tempfile
import unittest
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from setup_help import load_entries, render_header


class SetupHelpTests(unittest.TestCase):
    def test_audited_question_contexts_render_deterministically(self):
        data, entries = load_entries()
        header = render_header()
        self.assertEqual(data["firmware"]["image_version"], "M6501RM.313")
        self.assertEqual(data["firmware"]["uefi_firmware_version"], "1.17")
        oem_count = len(json.loads((ROOT / "i18n/oem/contextual-help.json").read_text(encoding="utf-8"))["entries"])
        native_count = len(json.loads((ROOT / "i18n/native-context-help.json").read_text(encoding="utf-8"))["entries"])
        self.assertGreaterEqual(len(entries), 404)
        self.assertEqual(len(entries), oem_count + native_count)
        self.assertIn(f"#define ZEDK_OPTION_HELP_COUNT {oem_count + native_count}", header)
        self.assertEqual(header, render_header())

    def test_each_context_is_unique_and_has_explanatory_text(self):
        _, entries = load_entries()
        keys = [(item["formset_guid"], item["question_id"]) for item in entries]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertTrue(all(item["translation"].strip() for item in entries))
        self.assertTrue(all(0 < item["question_id"] <= 0xFFFF for item in entries))

    def test_native_help_resolver_uses_ifr_layout_and_preserves_ownership(self):
        compiler = shutil.which("gcc")
        if not compiler or not (ROOT / "dependencies/edk2/MdePkg/Include/Uefi.h").is_file():
            self.skipTest("GCC and initialized EDK II headers are required")
        with tempfile.TemporaryDirectory(prefix="zedk-help-") as directory:
            directory = Path(directory)
            (directory / "ZedkSetupHelpData.h").write_text(render_header(), encoding="ascii")
            binary = directory / ("setup-help.exe" if Path(compiler).suffix == ".exe" else "setup-help")
            command = [compiler, "-fshort-wchar", "-Wall", "-Wextra", "-Werror",
                       "-I", str(directory), "-I", "dependencies/edk2/MdePkg/Include",
                       "-I", "dependencies/edk2/MdePkg/Include/X64",
                       "tests/setup_help_probe.c", "tests/native_support.c", "-o", str(binary)]
            built = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stderr)
            result = subprocess.run([str(binary)], cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("ALL PASS", result.stdout)


if __name__ == "__main__":
    unittest.main()
