"""Generate the native HII dictionary, owned-package GUIDs, and bitmap font."""
from __future__ import annotations

import argparse
import csv
import json
import re
import struct
import uuid
from pathlib import Path

from runtime_strings import load_source_translations, load_translations, write_header
from native_hii_catalog import load_catalogs
from setup_help import FALLBACK_HELP, load_entries, render_header
from unifont_bitmap import load_glyphs, narrow_rows, wide_rows

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "src/efi/Zedk/Localization/Generated"
GUID = re.compile(r"\{\s*(0x[0-9a-f]+)\s*,\s*(0x[0-9a-f]+)\s*,\s*(0x[0-9a-f]+)\s*,\s*\{\s*"
                  + r"\s*,\s*".join([r"(0x[0-9a-f]+)"] * 8) + r"\s*\}\s*\}", re.I)
UI = {0x2500, 0x2502, 0x250C, 0x2510, 0x2514, 0x2518, 0x251C, 0x2524,
      0x252C, 0x2534, 0x253C, *range(0x2550, 0x256D), 0x2588, 0x2591,
      0x25B2, 0x25BA, 0x25BC, 0x25C4, 0x2190, 0x2191, 0x2192, 0x2193, 0xFFFD}
UEFI_UI_GLYPHS = UI


def read_text(path: Path, legacy: bool = False) -> str:
    data = path.read_bytes()
    return data.decode("utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig",
                       errors="replace" if legacy else "strict")


def strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


def font_package(chars: set[int]) -> bytes:
    glyphs = load_glyphs()
    missing = sorted(code for code in chars if code > 0xFFFF or 0xD800 <= code <= 0xDFFF or code not in glyphs)
    if missing:
        raise ValueError("missing BMP bitmap glyphs: " + ", ".join(f"U+{code:04X}" for code in missing))
    narrow = [code for code in sorted(chars) if len(glyphs[code]) == 16]
    wide = [code for code in sorted(chars) if len(glyphs[code]) == 32]
    ndata = b"".join(struct.pack("<HB", code, 0) + narrow_rows(code) for code in narrow)
    wdata = b"".join(struct.pack("<HB", code, 2) + b"".join(wide_rows(code)) + b"\0" * 3 for code in wide)
    return struct.pack("<IHH", (8 + len(ndata) + len(wdata)) | (7 << 24), len(narrow), len(wide)) + ndata + wdata


def generate(edk_roots: list[Path], native_pairs: list[tuple[str, str]] | None = None) -> None:
    tables = sorted((ROOT / "i18n/oem").glob("*.csv"))
    rows, ambiguous = load_translations(tables)
    scoped_pairs = []
    if native_pairs is None:
        native_pairs, scoped_pairs = load_catalogs(edk_roots[0], ROOT / "i18n/native-generic-hii.json")
    fallback, ambiguous_sources = load_source_translations(tables, native_pairs)
    OUT.mkdir(parents=True, exist_ok=True)
    write_header(rows, OUT / "RuntimeStrings.h", fallback, native_pairs, scoped_pairs)
    contextual_path = ROOT / "i18n/oem/contextual-help.json"
    native_help_path = ROOT / "i18n/native-context-help.json"
    (OUT / "RuntimeOptionHelp.h").write_text(render_header(contextual_path, native_help_path), encoding="ascii", newline="\n")
    chars = set(range(0x20, 0x7F)) | UI
    for table in (ROOT / "i18n").rglob("*.csv"):
        with table.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                chars.update(ord(ch) for ch in row.get("translation", "") if ord(ch) >= 0x80)
    for catalog in (ROOT / "i18n").glob("native-*.json"):
        for text in strings(json.loads(read_text(catalog))):
            chars.update(ord(ch) for ch in text if ord(ch) >= 0x80)
    _, contextual_help = load_entries(contextual_path, native_help_path)
    for entry in contextual_help:
        chars.update(ord(ch) for ch in entry["translation"] if ord(ch) >= 0x80)
    for text in FALLBACK_HELP.values():
        chars.update(ord(ch) for ch in text if ord(ch) >= 0x80)
    for source in (ROOT / "src").rglob("*"):
        if source.suffix.lower() in (".c", ".h", ".nsh", ".txt", ".rs") and source.is_file():
            chars.update(ord(ch) for ch in read_text(source) if ord(ch) >= 0x80)
    guids = set()
    native = list((ROOT / "src").rglob("*.uni"))
    definitions = {}
    aliases = {}
    for edk in edk_roots:
        if not (edk / "MdePkg/MdePkg.dec").is_file():
            raise ValueError(f"not an initialized EDK II source tree: {edk}")
        for package in ("MdeModulePkg", "ShellPkg"):
            native.extend((edk / package).rglob("*.uni"))
        for package in ("MdePkg", "MdeModulePkg", "ShellPkg"):
            for source in (edk / package).rglob("*"):
                if source.suffix.lower() not in (".c", ".h", ".dec"):
                    continue
                text = re.sub(r"\\\r?\n", " ", read_text(source, legacy=True))
                for match in GUID.finditer(text):
                    prefix = text[max(0, match.start() - 150):match.start()]
                    name = re.search(r"(?:#define\s+|(?:EFI_GUID|GUID)\s+)?(\w+)\s*(?:=\s*)?$", prefix)
                    if name:
                        definitions[name[1]] = tuple(int(value, 16) for value in match.groups())
                for name, value in re.findall(r"(?:EFI_GUID|GUID)\s+(\w+)\s*=\s*(\w+)\s*;", text):
                    aliases[name] = value
    for _ in range(8):
        for name, value in aliases.items():
            if value in definitions:
                definitions[name] = definitions[value]
    directories = set()
    for uni in native:
        text = read_text(uni)
        if not re.search(r"#language\s+zh-CN\b", text, re.I):
            continue
        chars.update(ord(ch) for ch in text if ord(ch) >= 0x80)
        directory = uni.parent
        while not list(directory.glob("*.inf")) and directory.parent != directory:
            directory = directory.parent
        directories.add(directory)
    if not directories:
        raise ValueError("no native zh-CN string packages; apply source localization before generation")
    registrations = []
    unresolved = set()
    for directory in directories:
        caller_guids = []
        for inf in directory.glob("*.inf"):
            for value in re.findall(r"FILE_GUID\s*=\s*([0-9A-Fa-f-]{36})", read_text(inf)):
                data = uuid.UUID(value).bytes_le
                parts = (*struct.unpack("<IHH", data[:8]), *data[8:])
                guids.add(parts)
                caller_guids.append(parts)
        for source in directory.rglob("*"):
            if source.suffix.lower() not in (".c", ".h", ".inf"):
                continue
            text = read_text(source, legacy=True)
            for name in re.findall(r"HiiAddPackages\s*\(\s*&\s*(\w+)", text):
                if name == "gEfiCallerIdGuid":
                    registrations.append((str(source), name, bool(caller_guids)))
                elif name in definitions:
                    guids.add(definitions[name])
                    registrations.append((str(source), name, True))
                else:
                    unresolved.add(name)
                    registrations.append((str(source), name, False))
    if unresolved:
        raise ValueError("unresolved native HiiAddPackages GUIDs: " + ", ".join(sorted(unresolved)))
    with (OUT / "OwnedGuids.h").open("w", encoding="ascii", newline="\n") as handle:
        handle.write("static CONST EFI_GUID gRuntimeOwnedGuids[] = {\n")
        for parts in sorted(guids) or [(0,) * 11]:
            handle.write("  {0x%x,0x%x,0x%x,{%s}},\n" % (*parts[:3], ",".join("0x%02x" % n for n in parts[3:])))
        handle.write("};\n#define RUNTIME_OWNED_GUID_COUNT %d\n" % len(guids))
    chars.difference_update({0xFEFF, 0xFFF0, 0xFFF1})
    data = font_package(chars)
    narrow_count, wide_count = struct.unpack_from("<HH", data, 4)
    with (OUT / "FontData.c").open("w", encoding="ascii", newline="\n") as handle:
        handle.write("#include <Uefi.h>\nCONST UINT8 g_simple_font_pkg[] = {\n")
        for index in range(0, len(data), 16):
            handle.write("  " + ",".join("0x%02x" % n for n in data[index:index + 16]) + ",\n")
        handle.write("};\nCONST UINT32 g_simple_font_pkg_len = %d;\n" % len(data))
    print(f"runtime: {len(rows)} ID/source mappings; {len(fallback)} source fallbacks; "
          f"{len(ambiguous)} ambiguous IDs and {len(ambiguous_sources)} sources excluded")
    print(f"contextual option help: {len(contextual_help)} IFR question mappings")
    print(f"font: {narrow_count} narrow, {wide_count} wide; {len(guids)} owned GUID candidates")
    print(f"native packages: {len(directories)} translated module directories, {len(registrations)} resolved HiiAddPackages calls")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--edk2", type=Path, action="append")
    args = parser.parse_args()
    generate(args.edk2 or [ROOT / "dependencies/edk2"])
