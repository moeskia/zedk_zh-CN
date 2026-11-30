import json
import ntpath
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

REPO = Path(__file__).resolve().parents[1]
EDK = REPO / 'dependencies/edk2'
sys.path.insert(0, str(REPO / 'tools'))
from localize_sources import decode_uni, quote_uni, read_pinned_source, read_source, translate_uni, uni_entries
from shell_acpi_patch import acpi_parser
from shell_width_patches import WIDTH_HEADER, stdin_width_changes


class ShellLocalizationTests(unittest.TestCase):
    def test_compiled_cjk_input_and_utf8_output_paths(self):
        compiler = shutil.which('gcc')
        if compiler is None:
            self.skipTest('GCC is required for the compiled Shell display probe')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / 'width.h').write_text(WIDTH_HEADER, encoding='utf-8')
            source = stdin_width_changes()[2]
            start = source.index('EFI_STATUS\nEFIAPI\nFileInterfaceStdInRead (')
            (root / 'shell_stdin.c').write_text(source[start:source.index('\n}\n', start) + 3], encoding='utf-8')
            source = acpi_parser()[2]
            start = source.index('UINTN\nEFIAPI\nZedkUtf8ToChar16 (')
            (root / 'acpi_utf8.c').write_text(source[start:source.index('\n}\n', start) + 3], encoding='utf-8')
            binary = root / ('shell-probe.exe' if Path(compiler).suffix == '.exe' else 'shell-probe')
            command = [compiler, '-fshort-wchar', '-I', str(root), '-I', str(EDK / 'MdePkg/Include'), '-I', str(EDK / 'MdePkg/Include/X64'), str(REPO / 'tests/shell_display_probe.c'), '-o', str(binary)]
            result = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            result = subprocess.run([str(binary)], capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn('ALL PASS', result.stdout)

    def test_uni_escapes_follow_edk_semantics(self):
        cases = {
            r'fs0:\efi\boot': 'fs0:\\efi\\boot',
            r'keep \b \f \v': 'keep \\b \\f \\v',
            r'first\nsecond': 'first\r\nsecond',
            r'A\wide中\narrow文\nbrB': 'A\uFFF1中\uFFF0文\uFFF2B',
            r'"inside"': '"inside"',
            r'\"inside\"': '"inside"',
        }
        for raw, expected in cases.items():
            self.assertEqual(decode_uni(raw), expected)
            self.assertEqual(decode_uni(quote_uni(expected)[1:-1]), expected)
        source = '#langdef en-US "English"\n#string HELP #language en-US ".TH date 0 "Shows the date"\\r\\n"\n'
        self.assertEqual(list(uni_entries(source))[0][1]['en-US'], '.TH date 0 "Shows the date"\r\n')

    def test_catalog_controls_and_interface_tokens(self):
        for path in sorted((REPO / 'i18n').glob('native-shell*.json')):
            catalog = json.loads(path.read_text(encoding='utf-8'))
            for kind in ('uni', 'literals', 'docs'):
                for relative, entries in catalog.get(kind, {}).items():
                    for token, translated in entries.items():
                        self.assertIsNone(re.search(r'[\x00-\x08\x0B\x0C\x0E-\x1F]', translated), (relative, token))
            if catalog['target'] == 'setup-var':
                args = catalog['literals']['src/args.rs']
                usage = next(key for key in args if key.startswith('Usage:'))
                self.assertEqual(usage.splitlines()[1], args[usage].splitlines()[1])
                for option in ('--help', '-r=auto', '--reboot=auto', '--reboot', '--write_on_demand'):
                    self.assertEqual(args[option], option)
                header = 'ID\tVarName\t\t\t\tSize\t'
                self.assertEqual(catalog['literals']['src/utils.rs'][header].count('\t'), header.count('\t'))
            if catalog['target'] != 'edk2':
                continue
            for relative, entries in catalog['uni'].items():
                _, source, _ = read_pinned_source(EDK, catalog['source_commit'], relative)
                originals = {key: values['en-US'] for key, values, _, _ in uni_entries(source)}
                for token, translated in entries.items():
                    if 'SFO' in token:
                        self.assertEqual(translated, originals[token], (relative, token))
                    for brief in re.findall(r'^\.TH\s+\S+\s+\d+\s+"(.*)"', translated, re.M):
                        self.assertTrue(brief.strip(), (relative, token))
                        self.assertRegex(brief, r'[\u3400-\u9FFF]', (relative, token))
            handle = catalog['literals']['ShellPkg/Library/UefiHandleParsingLib/UefiHandleParsingLib.c']
            self.assertNotIn('EDIDDiscovered', handle)
            self.assertNotIn('EDIDActive', handle)
            level2 = catalog['uni']['ShellPkg/Library/UefiShellLevel2CommandsLib/UefiShellLevel2CommandsLib.uni']
            self.assertIn('File', level2['STR_GET_HELP_LOAD'])

    def test_apply_is_strict_idempotent_and_line_ending_portable(self):
        roots = {'edk2': EDK, 'setup-var': REPO / 'dependencies/setup_var.efi', 'zedk': REPO}
        for catalog_path in sorted((REPO / 'i18n').glob('native-shell*.json')):
            catalog = json.loads(catalog_path.read_text(encoding='utf-8'))
            source_root = roots[catalog['target']]
            for newline in ('\n', '\r\n'):
                with tempfile.TemporaryDirectory() as directory:
                    root = Path(directory)
                    paths = set(catalog.get('uni', {})) | set(catalog.get('literals', {})) | set(catalog.get('docs', {}))
                    patterns = ['shell*.patch', 'terminal*.patch'] if catalog['target'] == 'edk2' else ['setup-var*.patch'] if catalog['target'] == 'setup-var' else []
                    for pattern in patterns:
                        for patch in (REPO / 'patches').glob(pattern):
                            paths.update(re.findall(r'^--- a/(.*)$', patch.read_text(encoding='utf-8'), re.M))
                    for relative in sorted(paths):
                        raw, source, encoding = read_pinned_source(source_root, catalog['source_commit'], relative)
                        source = source.replace('\r\n', '\n')
                        source = source.replace('\n', newline)
                        target = root / relative
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(source.encode(encoding))
                    original_files = {p.relative_to(root): p.read_bytes() for p in root.rglob('*') if p.is_file()}
                    command = [sys.executable, str(REPO / 'tools/localize_sources.py'), '--' + catalog['target'], str(root)]
                    first = subprocess.run(command, capture_output=True)
                    self.assertEqual(first.returncode, 0, first.stderr.decode(errors='replace'))
                    before = {p.relative_to(root): p.read_bytes() for p in root.rglob('*') if p.is_file()}
                    for suffix in ([], ['--check']):
                        result = subprocess.run(command + suffix, capture_output=True)
                        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
                    self.assertEqual(before, {p.relative_to(root): p.read_bytes() for p in root.rglob('*') if p.is_file()})
                    if catalog['target'] == 'edk2':
                        self.check_edk_uni_parser(root, catalog)
                        for relative, original in original_files.items():
                            (root / relative).write_bytes(original)
                        result = subprocess.run(command, capture_output=True)
                        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
                        self.assertEqual(before, {p.relative_to(root): p.read_bytes() for p in root.rglob('*') if p.is_file()})
                    relative = next(iter(catalog['sha256']))
                    target = root / relative
                    target.write_bytes(target.read_bytes() + b'/* unexpected source change */')
                    result = subprocess.run(command + ['--check'], capture_output=True)
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(b'SHA256 mismatch', result.stderr)

    def check_edk_uni_parser(self, root, catalog):
        sys.path.insert(0, str(EDK / 'BaseTools/Source/Python'))
        from AutoGen import UniClassObject
        from Common.Misc import PathClass
        for relative, entries in catalog['uni'].items():
            source = PathClass(str(root / relative))
            if sys.platform == 'win32':
                # MSYS paths cannot follow the Win32 extended-path prefix verbatim.
                source.Path = source.Path.replace('\\', '/')
                with patch.object(UniClassObject, 'LongFilePath', ntpath.normpath):
                    parser = UniClassObject.UniFileClassObject([source])
            else:
                parser = UniClassObject.UniFileClassObject([source])
            actual = {item.StringName: item.StringValue.rstrip('\0') for item in parser.OrderedStringList['zh-CN']}
            expected = {key.split('@')[0]: value for key, value in entries.items()}
            for token, value in expected.items():
                self.assertEqual(actual[token], value, (relative, token))


if __name__ == '__main__':
    unittest.main()
