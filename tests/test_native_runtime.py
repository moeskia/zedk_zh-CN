import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class NativeRuntimeTests(unittest.TestCase):
    def test_native_runtime_probes(self):
        compiler = shutil.which("gcc")
        edk = ROOT / "dependencies/edk2/MdePkg/Include/Uefi.h"
        if not compiler or not edk.is_file():
            self.skipTest("GCC and initialized EDK II headers are required")
        include = ["dependencies/edk2/MdePkg/Include", "dependencies/edk2/MdePkg/Include/X64",
                   "dependencies/edk2/MdeModulePkg/Include", "src/efi/Zedk/Include"]
        probes = ("runtime_console_probe", "runtime_font_probe", "runtime_hii_read_probe", "runtime_hii_restore_probe", "launcher_probe")
        with tempfile.TemporaryDirectory(prefix="zedk-native-") as directory:
            for probe in probes:
                with self.subTest(probe=probe):
                    binary = Path(directory) / (probe + (".exe" if Path(compiler).suffix == ".exe" else ""))
                    command = [compiler, "-fshort-wchar", "-Wno-incompatible-pointer-types", "-Wno-discarded-qualifiers"]
                    command += [item for path in include for item in ("-I", path)]
                    command += [f"tests/{probe}.c", "tests/native_support.c", "-o", str(binary)]
                    built = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
                    self.assertEqual(built.returncode, 0, built.stderr)
                    result = subprocess.run([str(binary)], cwd=ROOT, capture_output=True, text=True)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertIn("ALL PASS", result.stdout)
