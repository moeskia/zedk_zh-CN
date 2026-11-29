import hashlib
import json
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import extract_oem_preview


class OemPreviewTests(unittest.TestCase):
    def test_binary_header_lengths_array_order_and_private_report(self):
        packages = {
            'CBS': {'Forms': b'CF', 'Strings': b'CS0', 'Memory': b'CM00'},
            'PBS': {'Forms': b'PF000', 'Strings': b'PS0000', 'Memory': b'PM00000'},
        }
        report = {'values_are_simulated': True, 'configuration_writes_allowed': False, 'title': '原始表单'}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'original BIOS.bin'
            source.write_bytes(b'BIOS INPUT')
            before = hashlib.sha256(source.read_bytes()).hexdigest()
            output = root / 'private data/oem-preview.bin'
            with patch.object(extract_oem_preview, 'extract_firmware', return_value=(packages, report)) as extract:
                self.assertEqual(extract_oem_preview.generate(source, output), report)
                extract.assert_called_once_with(b'BIOS INPUT')
            data = output.read_bytes()
            self.assertEqual(data[:8], b'ZEDKOEM1')
            self.assertEqual(struct.unpack_from('<6I', data, 8), (2, 3, 4, 5, 6, 7))
            self.assertEqual(data[32:], b'CFCS0CM00PF000PS0000PM00000')
            self.assertEqual(json.loads(output.with_suffix('.json').read_text(encoding='utf-8')), report)
            self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), before)

    def test_output_cannot_overwrite_original_or_its_own_report(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'original.bin'
            source.write_bytes(b'INPUT')
            for output in (source, root / 'metadata.json'):
                with self.subTest(output=output), self.assertRaises(ValueError):
                    extract_oem_preview.generate(source, output)
            report_input = root / 'firmware.json'
            report_input.write_bytes(b'ORIGINAL')
            with self.assertRaises(ValueError):
                extract_oem_preview.generate(report_input, root / 'firmware.bin')
            self.assertEqual(source.read_bytes(), b'INPUT')
            self.assertEqual(report_input.read_bytes(), b'ORIGINAL')

    def test_unsupported_bios_fails_before_creating_data(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / 'wrong.bin'
            source.write_bytes(b'WRONG BIOS')
            output = root / 'data/oem-preview.bin'
            with self.assertRaisesRegex(ValueError, 'unsupported BIOS'):
                extract_oem_preview.generate(source, output)
            self.assertFalse(output.exists())
            self.assertFalse(output.with_suffix('.json').exists())
            self.assertEqual(source.read_bytes(), b'WRONG BIOS')

    def test_official_edk2_c_preview_probe(self):
        compiler = shutil.which('gcc')
        if compiler is None and Path('D:/msys64/mingw64/bin/gcc.exe').is_file():
            compiler = 'D:/msys64/mingw64/bin/gcc.exe'
        if compiler is None or not (ROOT / 'dependencies/edk2/MdePkg/Include/Uefi.h').is_file():
            self.skipTest('GCC and initialized EDK II headers are required')
        with tempfile.TemporaryDirectory(prefix='zedk-oem-') as directory:
            binary = Path(directory) / ('oem_probe.exe' if sys.platform == 'win32' else 'oem_probe')
            command = [compiler, '-fshort-wchar', '-std=c11', '-Wall', '-Wextra', '-Werror',
                       '-Wno-unused-parameter', '-Wno-missing-field-initializers']
            for include in ('dependencies/edk2/MdePkg/Include', 'dependencies/edk2/MdePkg/Include/X64',
                            'dependencies/edk2/MdeModulePkg/Include'):
                command += ['-I', str(ROOT / include)]
            command += [str(ROOT / 'tests/oem_forms_preview_probe.c'), '-o', str(binary)]
            built = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(built.returncode, 0, built.stderr)
            ran = subprocess.run([str(binary)], cwd=ROOT, capture_output=True, text=True, timeout=10)
            self.assertEqual(ran.returncode, 0, ran.stdout + ran.stderr)
            self.assertIn('ALL PASS', ran.stdout)


if __name__ == '__main__':
    unittest.main()
