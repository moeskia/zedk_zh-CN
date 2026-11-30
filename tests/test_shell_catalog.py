import copy
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
EDK = REPO / 'dependencies/edk2'
sys.path.insert(0, str(REPO / 'tools'))
from localize_sources import apply_catalog, apply_patches, digest, read_pinned_source, translate_literals, translate_uni, uni_entries
from shell_catalog import COMMANDS, FORMAT_TOKEN, format_cells, preserve_layout, protect, protocol_uni_tokens, restore, sfo_literals, technical
from shell_width_patches import input_bar_changes


class ShellCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = json.loads((REPO / 'i18n/native-shell.json').read_text(encoding='utf-8'))
        cls.originals = {}
        for relative in cls.catalog['uni']:
            _, source, _ = read_pinned_source(EDK, cls.catalog['source_commit'], relative)
            cls.originals[relative] = {key: values['en-US'] for key, values, _, _ in uni_entries(source)}

    def test_protocol_names_are_lookup_keys(self):
        relative = 'ShellPkg/Library/UefiHandleParsingLib/UefiHandleParsingLib'
        _, source, _ = read_pinned_source(EDK, self.catalog['source_commit'], relative + '.c')
        tokens = protocol_uni_tokens(source)
        self.assertGreater(len(tokens), 150)
        for token in tokens:
            self.assertEqual(self.catalog['uni'][relative + '.uni'][token], self.originals[relative + '.uni'][token], token)

    def test_sfo_memory_type_literals_remain_unchanged(self):
        relative = 'ShellPkg/Library/UefiShellDebug1CommandsLib/MemMap.c'
        _, source, _ = read_pinned_source(EDK, self.catalog['source_commit'], relative)
        expected = sfo_literals(source)
        self.assertIn('Reserved', expected)
        self.assertIn('Available', expected)
        translated = translate_literals(source, self.catalog['literals'][relative])
        self.assertEqual(sfo_literals(translated), expected)
        for name in expected:
            self.assertNotIn(name, self.catalog['literals'][relative])

    def test_syntax_protection(self):
        source = '%Hedit%N  -? hd cd fp exist(s), exist [y/n]'
        prepared, tokens = protect(source)
        for token in ('edit', '  ', '-?', 'hd', 'cd', 'fp', 'exist(s)', 'exist', '[y/n]'):
            self.assertIn(token, tokens)
        self.assertEqual(restore(prepared, tokens), source)
        for command in COMMANDS:
            for color in ('H', 'E', 'N', 'V', 'B'):
                prepared, tokens = protect('%' + color + command + '%N')
                self.assertIn(command, tokens, (command, color))
                self.assertEqual(restore(prepared, tokens), '%' + color + command + '%N')
        self.assertTrue(technical('exist(s)'))
        with self.assertRaisesRegex(ValueError, 'lost all prose'):
            restore('。', [])

    def test_flags_keywords_and_confirmation_keys(self):
        for relative, entries in self.catalog['uni'].items():
            for token, translated in entries.items():
                source = self.originals[relative][token]
                self.assertEqual(source.count('-?'), translated.count('-?'), token)
                self.assertNotIn('-？', translated, token)
                self.assertFalse(any(line.strip() in {'.', '。'} for line in translated.splitlines()), token)
        entries = self.catalog['uni']['ShellPkg/Library/UefiShellLevel2CommandsLib/UefiShellLevel2CommandsLib.uni']
        for kind in ('hd', 'cd', 'fp'):
            self.assertRegex(entries['STR_GET_HELP_MAP'], r'(?m)^\s+' + kind + r' - ')
        prompt = self.catalog['uni']['ShellPkg/Library/UefiShellDriver1CommandsLib/UefiShellDriver1CommandsLib.uni']['STR_UNLOAD_CONF']
        self.assertIn('[y/n]', prompt)
        self.assertNotIn('exist(s)', self.catalog['literals']['ShellPkg/Library/UefiShellLevel1CommandsLib/If.c'])

    def test_whitespace_and_help_overlay_widths(self):
        checked = 0
        for relative, entries in self.catalog['uni'].items():
            for token, translated in entries.items():
                source = self.originals[relative][token]
                for left, right in zip(source.splitlines(), translated.splitlines()):
                    if re.sub(r'\s+', '', left) == re.sub(r'\s+', '', right):
                        self.assertEqual(left, right, token)
                    if '_HELP_' in token and ('/Edit/' in relative or '/HexEdit/' in relative):
                        self.assertEqual(format_cells(left), format_cells(right), token)
                        checked += 1
        self.assertGreater(checked, 25)
        self.assertEqual(preserve_layout('Label       %d\r\n', '标签 %d\r\n'), '标签        %d\r\n')

    def test_fixed_header_columns(self):
        cases = {'STR_MEMMAP_LIST_HEAD': ['类型', '起始地址', '结束地址', '页数', '属性'], 'STR_PCI_TITLE': ['段', '总线', '设备', '功能'], 'STR_PCIRB_DUMP_TITLE': ['类型', '标志', '基址', '上限', '粒度']}
        for relative, entries in self.catalog['uni'].items():
            for token, labels in cases.items():
                if token not in entries:
                    continue
                source, target = self.originals[relative][token].splitlines()[0], entries[token].splitlines()[0]
                fields = list(re.finditer(r'\S(?:.*?\S)?(?= {2,}|$)', source))
                self.assertEqual(len(fields), len(labels))
                for field, label in zip(fields, labels):
                    self.assertEqual(format_cells(source[:field.start()]), format_cells(target[:target.index(label)]), (token, label))

    def test_all_padded_numeric_columns(self):
        checked = 0
        for kind in ('uni', 'literals'):
            for relative, entries in self.catalog[kind].items():
                for key, translated in entries.items():
                    source = self.originals[relative][key] if kind == 'uni' else key
                    for left, right in zip(source.splitlines(), translated.splitlines()):
                        old, new = list(FORMAT_TOKEN.finditer(left)), list(FORMAT_TOKEN.finditer(right))
                        self.assertEqual([m[0] for m in old], [m[0] for m in new], (relative, key))
                        for before, after in zip(old, new):
                            if re.search(r'(?:\S {2,}|\.{2,})[^%]*$', left[:before.start()]):
                                self.assertEqual(format_cells(left[:before.start()]), format_cells(right[:after.start()]), (relative, key))
                                checked += 1
        self.assertGreater(checked, 400)

    def test_known_localization_upgrade_rejects_unknown_edits(self):
        relative = 'ShellPkg/Library/UefiShellDebug1CommandsLib/MemMap.c'
        _, source, encoding = read_pinned_source(EDK, self.catalog['source_commit'], relative)
        previous = source.replace('L"Reserved"', 'L"保留"').encode(encoding)
        catalog = copy.deepcopy(self.catalog)
        for key in ('uni', 'literals', 'docs', 'sha256', 'localized_sha256', 'patched_sha256'):
            catalog[key] = {relative: catalog[key][relative]} if relative in catalog[key] else {}
        catalog['previous_sha256'] = {relative: [digest(previous)]}
        expected = translate_literals(source, catalog['literals'][relative]).encode(encoding)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / relative
            path.parent.mkdir(parents=True)
            path.write_bytes(previous)
            with self.assertRaisesRegex(ValueError, 'requires upgrade'):
                apply_catalog(root, catalog, True)
            self.assertEqual(apply_catalog(root, catalog), (1, 1))
            self.assertEqual(path.read_bytes(), expected)
            self.assertEqual(apply_catalog(root, catalog, True), (1, 0))
            path.write_bytes(previous + b'/* user edit */')
            with self.assertRaisesRegex(ValueError, 'SHA256 mismatch'):
                apply_catalog(root, catalog)

    def test_old_patch_upgrades_among_already_applied_files(self):
        relative, _, current = input_bar_changes()
        previous = current.replace('if (StringSize == 1)', 'if (StrStr (mPrompt, L"Yes/No"))')
        self.assertNotEqual(previous, current)
        self.assertIn(digest(previous.encode('utf-8')), self.catalog['previous_sha256'][relative])
        paths = set()
        for pattern in ('shell*.patch', 'terminal*.patch'):
            for patch in (REPO / 'patches').glob(pattern):
                paths.update(re.findall(r'^--- a/(.*)$', patch.read_text(encoding='utf-8'), re.M))
        for lf in (False, True):
            with self.subTest(lf=lf), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                for name in paths:
                    _, source, encoding = read_pinned_source(EDK, self.catalog['source_commit'], name)
                    if lf: source = source.replace('\r\n', '\n')
                    if name in self.catalog['uni']: source = translate_uni(source, self.catalog['uni'][name])
                    if name in self.catalog['literals']: source = translate_literals(source, self.catalog['literals'][name])
                    path = root / name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(source.encode(encoding))
                apply_patches(root, 'edk2', False)
                target = root / relative
                fresh = target.read_bytes()
                target.write_bytes(fresh.replace(b'if (StringSize == 1)', b'if (StrStr (mPrompt, L"Yes/No"))'))
                with self.assertRaisesRegex(ValueError, 'requires upgrade'):
                    apply_patches(root, 'edk2', True)
                apply_patches(root, 'edk2', False)
                self.assertEqual(target.read_text(encoding='utf-8'), current)
                self.assertEqual(target.read_bytes(), fresh)
                apply_patches(root, 'edk2', True)
                target.write_bytes(target.read_bytes() + b'/* unknown user edit */')
                with self.assertRaisesRegex(ValueError, 'SHA256 mismatch'):
                    apply_patches(root, 'edk2', True)


if __name__ == '__main__':
    unittest.main()
