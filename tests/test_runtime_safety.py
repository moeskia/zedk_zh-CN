import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
EDK = REPO / 'dependencies/edk2'
sys.path.insert(0, str(REPO / 'tools'))
from shell_width_patches import WIDTH_HEADER, editor_changes, input_bar_changes


def function(source, name):
    start = source.index(name + ' (')
    start = source.rfind('\n', 0, start - 1) + 1
    return source[start:source.index('\n}\n', start) + 3]


class RuntimeSafetyTests(unittest.TestCase):
    def test_setup_browser_registers_before_display_engine(self):
        launcher = (REPO / 'src/efi/Zedk/ZedkLauncher/ZedkLauncher.c').read_text(encoding='utf-8')
        self.assertLess(launcher.index('StartFile (L"\\\\SetupBrowser.efi"'), launcher.index('StartFile (L"\\\\DisplayEngine.efi"'))
        error = next(line for line in launcher.splitlines() if 'Print (' in line and '%r\\r\\n' in line)
        self.assertTrue(error.isascii(), error)

    def test_editor_bounds_and_localized_single_key_prompts(self):
        compiler = shutil.which('gcc')
        if compiler is None:
            self.skipTest('GCC is required for the compiled editor safety probe')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            files = {
                'width.h': WIDTH_HEADER,
                'setup-text.h': (REPO / 'patches/setup-text.h').read_text(encoding='utf-8'),
                'editor_line.c': function(editor_changes()[2], 'FileBufferPrintLine'),
                'input_bar.c': function(input_bar_changes()[2], 'InputBarRefresh'),
                'read_string.c': (REPO / 'patches/setup-read-string.c').read_text(encoding='utf-8'),
            }
            for name, content in files.items():
                (root / name).write_text(content, encoding='utf-8')
            binary = root / ('probe.exe' if sys.platform == 'win32' else 'probe')
            result = subprocess.run([compiler, '-fshort-wchar', '-Wall', '-Wextra', '-I', str(root), '-I', str(EDK / 'MdePkg/Include'), '-I', str(EDK / 'MdePkg/Include/X64'), str(REPO / 'tests/editor_safety_probe.c'), '-o', str(binary)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([str(binary)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('ALL PASS', result.stdout)


if __name__ == '__main__':
    unittest.main()
