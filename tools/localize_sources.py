#!/usr/bin/env python3
"""Apply the reviewed, offline native source translations to pinned sources."""
import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
QUOTED = r'"(?:\\.|[^"\\])*"'
C_TOKEN = re.compile(r'/\*.*?\*/|//[^\n]*|(?:L)?' + QUOTED + r"|'(?:\\.|[^'\\])*'", re.S)
UNI_TOKEN = re.compile(r'^\s*#string\s+(\w+)\b', re.M)
LANG = re.compile(r'#language\s+([\w-]+)\s*')
FORMAT = re.compile(r'%(?:[-+ #0]*[\d*]*(?:\.[\d*]+)?(?:hh|ll|[hlLz])?[a-zA-Z%])')
ESCAPES = {'0': '\0', 'a': '\a', 'b': '\b', 'f': '\f', 'n': '\n', 'r': '\r', 't': '\t', 'v': '\v', '"': '"', "'": "'", '\\': '\\'}


def digest(data):
    if data.startswith(b'\xff\xfe'):
        data = data.replace(b'\r\x00\n\x00', b'\n\x00')
    else:
        data = data.replace(b'\r\n', b'\n')
    return hashlib.sha256(data).hexdigest()


def decode_string(text):
    text = re.sub(r'\\\r?\n', '', text)
    def unescape(match):
        value = match.group(1)
        if value.startswith('x'):
            return chr(int(value[1:], 16))
        if value.startswith('u{'):
            return chr(int(value[2:-1], 16))
        return ESCAPES.get(value, '\\' + value)
    return re.sub(r'\\(x[0-9a-fA-F]{1,4}|u\{[0-9a-fA-F]+\}|.)', unescape, text, flags=re.S)


def decode_uni(text):
    placeholder = '\x06'
    text = text.replace('\\\\', placeholder)
    text = text.replace(r'\wide', '\uFFF1')
    text = text.replace(r'\narrow', '\uFFF0')
    text = text.replace(r'\nbr', '\uFFF2')
    text = text.replace(r'\r\n', '\r\n')
    text = text.replace(r'\n', '\r\n')
    text = text.replace(r'\r', '\r')
    text = text.replace(r'\t', ' ')
    text = text.replace('\t', ' ')
    text = text.replace(r'\"', '"').replace(r"\'", "'")
    text = text.replace(placeholder, '\\')
    pattern = re.compile(r'\\x([0-9a-fA-F]{4})(?![0-9a-fA-F])')
    while True:
        match = pattern.search(text)
        if match is None:
            break
        text = text[:match.start()] + chr(int(match.group(1), 16)) + text[match.end():]
    return text


def quote_uni(text):
    text = text.replace('\\', '\\\\').replace('"', r'\"')
    text = text.replace('\r\n', r'\r\n').replace('\r', r'\r').replace('\n', r'\n')
    text = text.replace('\uFFF1', r'\wide').replace('\uFFF0', r'\narrow').replace('\uFFF2', r'\nbr')
    return '"' + text + '"'


def quote(text):
    return json.dumps(text, ensure_ascii=False).replace('\\u0000', '\\0')


def decode_source(raw):
    if raw.startswith(b'\xff\xfe'):
        encoding = 'utf-16'
    elif raw.startswith(b'\xef\xbb\xbf'):
        encoding = 'utf-8-sig'
    else:
        encoding = 'utf-8'
    return raw, raw.decode(encoding), encoding


def read_source(path):
    return decode_source(path.read_bytes())


def read_pinned_source(root, revision, relative):
    raw = subprocess.check_output(['git', '-C', str(root), 'show', revision + ':' + relative])
    return decode_source(raw)


def uni_entries(text):
    starts = list(UNI_TOKEN.finditer(text))
    counts = {}
    for i, match in enumerate(starts):
        end = starts[i + 1].start() if i + 1 < len(starts) else len(text)
        block = text[match.start():end]
        languages = list(LANG.finditer(block))
        values = {}
        for j, lang in enumerate(languages):
            stop = languages[j + 1].start() if j + 1 < len(languages) else len(block)
            strings = []
            for line in block[lang.end():stop].splitlines():
                if line.lstrip().startswith(('//', '/*', '*')):
                    continue
                first = line.find('"')
                last = line.rfind('"')
                if first >= 0 and last > first:
                    strings.append(decode_uni(line[first + 1:last]))
            values[lang.group(1)] = ''.join(strings)
        if 'en-US' in values:
            token = match.group(1)
            counts[token] = counts.get(token, 0) + 1
            key = token if counts[token] == 1 else f'{token}@{counts[token]}'
            yield key, values, match.start(), end


def translate_uni(text, translations):
    newline = '\r\n' if '\r\n' in text else '\n'
    if not re.search(r'^\s*#langdef\s+zh-CN\b', text, re.M):
        first = UNI_TOKEN.search(text)
        if first is None:
            raise ValueError('UNI source has no translatable strings')
        text = text[:first.start()] + newline + '#langdef zh-CN "简体中文"' + newline + text[first.start():]
    seen = set()
    replacements = []
    for token, values, start, end in uni_entries(text):
        if token not in translations:
            raise ValueError(f'Missing UNI token: {token}')
        seen.add(token)
        translated = translations[token]
        if FORMAT.findall(values['en-US']) != FORMAT.findall(translated):
            raise ValueError(f'Format placeholders differ: {token}')
        original_keys = re.findall(r'^\.(?:TH\s+\S+\s+\d+|SH\s+\S+)', values['en-US'], re.M)
        translated_keys = re.findall(r'^\.(?:TH\s+\S+\s+\d+|SH\s+\S+)', translated, re.M)
        if original_keys != translated_keys:
            raise ValueError(f'MAN parser keys differ: {token}')
        block = text[start:end]
        if 'zh-CN' in values:
            if values['zh-CN'] != translated:
                raise ValueError(f'Existing zh-CN differs: {token}')
            continue
        replacements.append((end, end, '#language zh-CN ' + quote_uni(translated) + newline + newline))
    if set(translations) != seen:
        raise ValueError('Unknown UNI tokens: ' + ', '.join(sorted(set(translations) - seen)))
    for start, end, replacement in reversed(replacements):
        text = text[:start] + replacement + text[end:]
    return text


def c_literals(text):
    tokens = list(C_TOKEN.finditer(text))
    i = 0
    while i < len(tokens):
        match = tokens[i]
        value = match.group()
        if not value.startswith(('L"', '"')):
            i += 1
            continue
        wide = value.startswith('L')
        start, end = match.span()
        pieces = [value[2:-1] if wide else value[1:-1]]
        i += 1
        while i < len(tokens):
            other = tokens[i]
            gap = text[end:other.start()]
            if gap.strip() or not other.group().startswith('L"' if wide else '"'):
                break
            pieces.append(other.group()[2:-1] if wide else other.group()[1:-1])
            end = other.end()
            i += 1
        yield start, end, ''.join(decode_string(s) for s in pieces), 'L' if wide else ''


def rust_literals(text):
    pattern = re.compile(r'/\*.*?\*/|//[^\n]*|r(?P<hash>\#*)"(?P<raw>.*?)"(?P=hash)|' + QUOTED, re.S)
    for match in pattern.finditer(text):
        value = match.group()
        if value.startswith(('//', '/*')):
            continue
        if value.startswith('r'):
            yield *match.span(), match.group('raw').replace('\r\n', '\n'), 'rust'
        elif value.startswith('"'):
            content = re.sub(r'\\\r?\n\s*', '', value[1:-1])
            yield *match.span(), decode_string(content.replace('\r\n', '\n')), 'rust'


def translate_literals(text, translations, rust=False):
    seen = set()
    edits = []
    for start, end, value, prefix in rust_literals(text) if rust else c_literals(text):
        if value not in translations:
            continue
        seen.add(value)
        translated = translations[value]
        if FORMAT.findall(value) != FORMAT.findall(translated):
            raise ValueError(f'Format placeholders differ: {value!r}')
        if rust and re.findall(r'\{[^{}]*\}', value) != re.findall(r'\{[^{}]*\}', translated):
            raise ValueError(f'Rust placeholders differ: {value!r}')
        if value != translated:
            edits.append((start, end, ('' if rust else prefix) + quote(translated)))
    unknown = set(translations) - seen
    if unknown:
        raise ValueError('Source literals not found: ' + repr(sorted(unknown)[:5]))
    for start, end, translated in reversed(edits):
        text = text[:start] + translated + text[end:]
    return text


def translate_docs(text, translations):
    newline = '\r\n' if '\r\n' in text else '\n'
    for source, translated in translations.items():
        source = source.replace('\r\n', '\n').replace('\n', newline)
        translated = translated.replace('\r\n', '\n').replace('\n', newline)
        if source not in text:
            raise ValueError(f'Document text not found: {source!r}')
        text = text.replace(source, translated)
    return text


def patched_text(relative, text):
    lines = text.replace('\r\n', '\n').splitlines(keepends=True)
    for patch in sorted((REPO / 'patches').glob('shell*.patch')):
        content = patch.read_text(encoding='utf-8').splitlines(keepends=True)
        active = False
        output = []
        cursor = 0
        index = 0
        changed = False
        while index < len(content):
            line = content[index]
            if line.startswith('--- a/'):
                active = line[6:].strip() == relative
                index += 1
                continue
            if active and line.startswith('@@ '):
                match = re.match(r'@@ -(\d+)(?:,\d+)? \+\d+(?:,\d+)? @@', line)
                if not match:
                    raise ValueError('Invalid pinned source patch')
                start = int(match[1]) - 1
                old = []
                new = []
                index += 1
                while index < len(content) and content[index][:1] in {' ', '+', '-'} and not content[index].startswith('--- a/'):
                    entry = content[index]
                    if entry[0] in {' ', '-'}:
                        old.append(entry[1:])
                    if entry[0] in {' ', '+'}:
                        new.append(entry[1:])
                    index += 1
                if lines[start:start + len(old)] != old:
                    raise ValueError(f'Pinned source patch context differs: {relative}')
                output.extend(lines[cursor:start])
                output.extend(new)
                cursor = start + len(old)
                changed = True
                continue
            index += 1
        if changed:
            output.extend(lines[cursor:])
            lines = output
    return ''.join(lines)


def apply_patches(root, target, check):
    catalog_path = REPO / 'i18n' / ('native-shell.json' if target == 'edk2' else f'native-shell-{target}.json')
    catalog = json.loads(catalog_path.read_text(encoding='utf-8'))
    for relative, hashes in catalog.get('patch_sha256', {}).items():
        path = root / relative
        if path.is_file() and digest(path.read_bytes()) not in {*hashes.values(), *catalog.get('previous_sha256', {}).get(relative, [])}:
            raise ValueError(f'Pinned source patch SHA256 mismatch: {relative}')
    names = ['shell*.patch', 'terminal*.patch'] if target == 'edk2' else ['setup-var*.patch'] if target == 'setup-var' else []
    for pattern in names:
        for patch in sorted((REPO / 'patches').glob(pattern)):
            command = ['git', '-C', str(root), 'apply', '--ignore-space-change']
            reverse = subprocess.run(command + ['--reverse', '--check', str(patch)], capture_output=True)
            if reverse.returncode == 0:
                continue
            parts = re.split(r'(?=^--- (?:a/|/dev/null))', patch.read_text(encoding='utf-8'), flags=re.M)
            pending = []
            for part in parts:
                if part.startswith('--- /dev/null\n'):
                    relative = re.search(r'^\+\+\+ b/(.*)$', part, re.M).group(1)
                    added = ''.join(line[1:] for line in part.splitlines(keepends=True) if line.startswith('+') and not line.startswith('+++'))
                    path = root / relative
                    if path.exists():
                        if digest(path.read_bytes()) != digest(added.encode('utf-8')):
                            raise ValueError(f'Generated patch file differs: {relative}')
                        continue
                elif part.startswith('--- a/'):
                    relative = part.splitlines()[0][6:]
                    reverse_part = subprocess.run(command + ['--reverse', '--check', '-'], input=part, capture_output=True, text=True, encoding='utf-8')
                    if reverse_part.returncode == 0:
                        continue
                    path = root / relative
                    if path.is_file() and digest(path.read_bytes()) in catalog.get('previous_sha256', {}).get(relative, []):
                        if check:
                            raise ValueError(f'Source patch requires upgrade: {relative}')
                        _, current, _ = read_source(path)
                        _, original, encoding = pinned_baseline(catalog, relative)
                        path.write_bytes(original.replace('\r\n', '\n').replace('\n', baseline_newline(current)).encode(encoding))
                pending.append(part)
            payload = ''.join(pending)
            if not payload.strip():
                continue
            forward = subprocess.run(command + ['--check', '-'], input=payload, capture_output=True, text=True, encoding='utf-8')
            if forward.returncode:
                raise ValueError(f'Pinned patch does not apply: {patch.name}: {forward.stderr}')
            if check:
                raise ValueError(f'Source patch is not applied: {patch.name}')
            subprocess.run(command + ['--whitespace=nowarn', '-'], input=payload, text=True, encoding='utf-8', check=True)


def baseline_newline(text):
    # Patched files on LF trees carry a few CRLF lines from the patch, so use the majority ending.
    return '\r\n' if text.count('\r\n') * 2 > text.count('\n') else '\n'


def pinned_baseline(catalog, relative):
    source_root = {'edk2': REPO / 'dependencies/edk2', 'setup-var': REPO / 'dependencies/setup_var.efi', 'zedk': REPO}[catalog['target']]
    return read_pinned_source(source_root, catalog['source_commit'], relative)


def apply_catalog(root, catalog, check=False):
    baselines = catalog.get('sha256', {})
    localized = catalog.get('localized_sha256', {})
    final = catalog.get('patched_sha256', {})
    paths = sorted(set(catalog.get('uni', {})) | set(catalog.get('literals', {})) | set(catalog.get('docs', {})))
    checked = 0
    changed = 0
    for relative in paths:
        path = root / relative
        raw, text, encoding = read_source(path)
        actual = digest(raw)
        if actual in {localized.get(relative), final.get(relative)}:
            checked += 1
            continue
        if actual in catalog.get('previous_sha256', {}).get(relative, []):
            if check:
                raise ValueError(f'Source localization requires upgrade: {relative}')
            baseline, original, encoding = pinned_baseline(catalog, relative)
            if digest(baseline) != baselines.get(relative):
                raise ValueError(f'Pinned source SHA256 mismatch: {relative}')
            text = original.replace('\r\n', '\n').replace('\n', baseline_newline(text))
        elif actual != baselines.get(relative):
            raise ValueError(f'Pinned source SHA256 mismatch: {relative} ({actual})')
        if relative in catalog.get('uni', {}):
            text = translate_uni(text, catalog['uni'][relative])
        if relative in catalog.get('literals', {}):
            text = translate_literals(text, catalog['literals'][relative], path.suffix == '.rs')
        if relative in catalog.get('docs', {}):
            text = translate_docs(text, catalog['docs'][relative])
        result = text.encode(encoding)
        if digest(result) != localized.get(relative):
            raise ValueError(f'Localized source SHA256 mismatch: {relative}')
        if check:
            raise ValueError(f'Source is not localized: {relative}')
        path.write_bytes(result)
        checked += 1
        changed += 1
    return checked, changed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--edk2', type=Path)
    parser.add_argument('--setup-var', type=Path)
    parser.add_argument('--zedk', type=Path)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    if not any((args.edk2, args.setup_var, args.zedk)):
        parser.error('specify --edk2, --setup-var, or --zedk')
    roots = {'edk2': args.edk2, 'setup-var': args.setup_var, 'zedk': args.zedk}
    total = changed = 0
    for path in sorted((REPO / 'i18n').glob('native-shell*.json')):
        catalog = json.loads(path.read_text(encoding='utf-8-sig'))
        root = roots.get(catalog.get('target', 'edk2'))
        if root is None:
            continue
        count, writes = apply_catalog(root.resolve(), catalog, args.check)
        total += count
        changed += writes
    for target, root in roots.items():
        if root is not None:
            apply_patches(root.resolve(), target, args.check)
    print(f'Native localization: {total} files verified, {changed} files changed.')


if __name__ == '__main__':
    main()
