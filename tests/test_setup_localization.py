import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'tools'))
from localize_setup import CD, DE, UI, POPUP_ELLIPSIS_BEFORE, POPUP_ELLIPSIS_AFTER, checksum, localized
from localize_sources import uni_entries

CATALOG = json.loads((REPO / 'i18n/native-setup.json').read_text(encoding='utf-8'))
MANIFEST = json.loads((REPO / 'patches/setup-baselines.json').read_text(encoding='utf-8'))
EDK = REPO / 'dependencies/edk2'


def original(revision, relative):
    return subprocess.check_output(['git', '-C', str(EDK), 'show', revision + ':' + relative]).decode('utf-8-sig').replace('\r\n', '\n')


def extract_function(text, name):
    start = text.index(name + ' (')
    start = text.rfind('\n', 0, start - 1) + 1
    return text[start:text.index('\n}', text.index('\n{', start)) + 2]


class SetupLocalizationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (EDK / 'MdePkg/MdePkg.dec').exists():
            raise unittest.SkipTest('Initialize the pinned EDK II submodule to run Setup source tests.')
        cls.sources = {relative: original(MANIFEST['revisions'][0], relative) for relative in MANIFEST['files']}
        cls.outputs = {relative: localized(relative, text, CATALOG) for relative, text in cls.sources.items()}

    def test_both_pinned_source_revisions_match_manifest(self):
        for revision in MANIFEST['revisions']:
            for relative, record in MANIFEST['files'].items():
                source = original(revision, relative)
                self.assertIn(checksum(source), record['source'], (revision, relative))
                self.assertIn(checksum(localized(relative, source, CATALOG)), record['localized'], (revision, relative))

    def test_all_setup_english_tokens_have_native_chinese_resources(self):
        for relative, translations in CATALOG['uni'].items():
            entries = list(uni_entries(self.outputs[relative]))
            self.assertIn('#langdef zh-CN "简体中文"', self.outputs[relative])
            self.assertEqual(set(translations), {item[0] for item in entries}, relative)
            for token, values, _, _ in entries:
                self.assertEqual(values['zh-CN'], translations[token], (relative, token))
                self.assertIn('en-US', values)

    def test_legacy_generated_resources_upgrade_without_repeating_structure(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for relative, output in self.outputs.items():
                record = MANIFEST['files'][relative]
                if record.get('legacy_localized'):
                    if relative == DE + 'Popup.c':
                        output = output.replace(POPUP_ELLIPSIS_AFTER, POPUP_ELLIPSIS_BEFORE)
                        output = output.replace('      StrnCpyS (TempString, Length + 4, OutputString, Length);\n      StrnCatS (TempString, Length + 4, L"...", MIN (3, gMaxRowWidth));',
                                                '      StrnCpyS (TempString, Length + 1, OutputString, Length - 3);\n      StrCatS (TempString, Length + 1, L"...");')
                    else:
                        output = output.replace('\n#langdef zh-CN "简体中文"\n', '', 1)
                    self.assertIn(checksum(output), record['legacy_localized'], relative)
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(output, encoding='utf-8')
            command = [sys.executable, str(REPO / 'tools/localize_setup.py'), '--edk2', str(root)]
            result = subprocess.run(command, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
            for relative, output in self.outputs.items():
                self.assertEqual((root / relative).read_text(encoding='utf-8'), output)

    def test_language_is_single_native_chinese_and_does_not_touch_nvram(self):
        source = self.outputs[UI + 'FrontPageCustomizedUiSupport.c']
        menu = extract_function(source, 'UiCreateLanguageMenu')
        self.assertEqual(menu.count('HiiCreateOneOfOptionOpCode ('), 1)
        self.assertIn('STR_ZEDK_LANGUAGE_NAME', menu)
        self.assertNotIn('PlatformLang', source)
        self.assertNotIn('SetVariable', extract_function(source, 'LanguageChangeHandler'))

    def test_previous_read_string_resources_upgrade_with_exact_hashes(self):
        relative = DE + 'InputHandler.c'
        for revision in MANIFEST['revisions']:
            current = localized(relative, original(revision, relative), CATALOG)
            previous = current.replace(
                'MAX (StrLen (StringPtr), MAX (Maximum, ScreenSize)) + 1', 'ScreenSize + 1')
            self.assertIn(checksum(previous), MANIFEST['files'][relative]['previous_localized'])
            with tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                for name, output in self.outputs.items():
                    path = root / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(previous if name == relative else output, encoding='utf-8')
                command = [sys.executable, str(REPO / 'tools/localize_setup.py'), '--edk2', str(root)]
                self.assertNotEqual(subprocess.run(command + ['--check'], capture_output=True).returncode, 0)
                subprocess.run(command, check=True, capture_output=True)
                subprocess.run(command + ['--check'], check=True, capture_output=True)
                self.assertEqual((root / relative).read_text(encoding='utf-8'), current)
                path = root / relative
                path.write_text(previous + '/* unexpected */', encoding='utf-8')
                result = subprocess.run(command, capture_output=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(b'Pinned Setup source mismatch', result.stderr)

    def test_launcher_session_owns_fonts_and_shell_navigation(self):
        source = self.outputs[UI + 'FrontPage.c']
        self.assertIn('if (ZedkUiSession () == NULL)', source)
        self.assertIn('if (HiiHandle != NULL)', source)
        callbacks = self.outputs[UI + 'FrontPageCustomizedUiSupport.c']
        self.assertIn('Session->Action = ZedkSessionContinue;', callbacks)
        self.assertIn('Session->Action = ZedkSessionShell;', callbacks)

    def test_popup_measurement_uses_columns_and_truncates_by_code_unit(self):
        source = self.outputs[DE + 'InputHandler.c']
        self.assertIn('Index3 = ZedkTextPrefix (StringPtr, PopUpWidth - 5);', source)
        self.assertIn('PopUpWidth = ZedkTextColumns (StringPtr, MAX_UINTN);', source)
        editor = extract_function(source, 'ReadString')
        self.assertIn('Length = StrLen (StringPtr);', editor)
        self.assertNotIn('GetStringWidth (StringPtr)', editor)
        self.assertIn('ZedkTextColumns (StringPtr + First, Cursor - First)', editor)
        popup = self.outputs[DE + 'Popup.c']
        self.assertIn('gMaxRowWidth > 3 ? gMaxRowWidth - 3 : 0', popup)
        self.assertNotIn('OutputString, Length - 3', popup)

    def test_both_line_endings_and_idempotence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for i, (relative, source) in enumerate(self.sources.items()):
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(source.replace('\n', '\r\n' if i % 2 else '\n').encode('utf-8'))
            command = [sys.executable, str(REPO / 'tools/localize_setup.py'), '--edk2', str(root)]
            subprocess.run(command, check=True, capture_output=True)
            before = {p: p.read_bytes() for p in root.rglob('*') if p.is_file()}
            subprocess.run(command, check=True, capture_output=True)
            subprocess.run(command + ['--check'], check=True, capture_output=True)
            self.assertEqual(before, {p: p.read_bytes() for p in root.rglob('*') if p.is_file()})
            path = root / (UI + 'FrontPage.c')
            path.write_bytes(path.read_bytes() + b'/* unexpected */')
            result = subprocess.run(command, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b'Pinned Setup source mismatch', result.stderr)

    def test_real_c_width_wrap_and_print_helpers(self):
        compiler = shutil.which('gcc')
        if compiler is None and Path('D:/msys64/mingw64/bin/gcc.exe').exists():
            compiler = 'D:/msys64/mingw64/bin/gcc.exe'
        if compiler is None:
            self.skipTest('GCC is required for the native Setup width probe.')
        with tempfile.TemporaryDirectory(prefix='zedk_setup_') as directory:
            root = Path(directory)
            (root / 'ZedkSetupText.h').write_bytes((REPO / 'patches/setup-text.h').read_bytes())
            form = self.outputs[DE + 'FormDisplay.c']
            probe = (REPO / 'tests/setup_width_probe.c').read_text(encoding='utf-8')
            probe = probe.replace('/* SOURCE_WIDTH */', extract_function(form, 'GetStringWidth'))
            probe = probe.replace('/* SOURCE_WRAP */', extract_function(form, 'GetLineByWidth'))
            probe = probe.replace('/* SOURCE_PRINT */', (REPO / 'patches/setup-print-internal.c').read_text(encoding='utf-8'))
            (root / 'probe.c').write_text(probe, encoding='utf-8')
            executable = root / ('probe.exe' if sys.platform == 'win32' else 'probe')
            compiled = subprocess.run([compiler, '-std=c11', '-Wall', '-Wextra', '-Werror', str(root / 'probe.c'), '-o', str(executable)], capture_output=True)
            self.assertEqual(compiled.returncode, 0, compiled.stderr.decode(errors='replace'))
            subprocess.run([str(executable)], check=True, capture_output=True)


if __name__ == '__main__':
    unittest.main()
