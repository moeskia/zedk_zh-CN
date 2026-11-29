#!/usr/bin/env python3
"""Extract original M6501RM.313 forms for read-only, simulated OVMF preview."""
from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import struct
import uuid
from pathlib import Path

import hii_strings

BIOS_SIZE = 33556480
BIOS_SHA256 = "e0e2c51da5b47b19809867339d331a341de84e5443b39870c4936ea0cab0454e"
FV_OFFSET = 0x18B0800
FV_SIZE = 0x350000
MODULES = {
    "CBS": {
        "ffs_guid": "372079f5-0070-4907-922a-4c18a1f562a2",
        "formset_guid": "b04535e3-3004-4946-9eb7-149428983053",
        "root_form": 0x7000,
        "varstore_guid": "3a997502-647a-4c82-998e-52ef9486a247",
        "varstore_id": 0x5000,
        "varstore_name": "AmdSetup",
        "memory_bytes": 1725,
        "pe32_sha256": "ef12e770cbc44d3b67f19db1ba239a1679e46dc486e22e49675f04d21e3e092e",
        "forms_sha256": "4946b1c2250d4ef29035283a9975e2dc4631036c294d45e73be59e0c14d707de",
        "strings_sha256": "25beb8b4a589487c475108793b6a34506e2524795dcee64f19440ecd669ed7d9",
    },
    "PBS": {
        "ffs_guid": "bbb77cb9-762d-436c-ac40-8ee4901c3446",
        "formset_guid": "b863b959-0ec6-4033-99c1-8fd89f040222",
        "root_form": 11,
        "varstore_guid": "a339d746-f678-49b3-9fc7-54ce0f9df226",
        "varstore_id": 1,
        "varstore_name": "AMD_PBS_SETUP",
        "memory_bytes": 1280,
        "pe32_sha256": "2bda3aa013e74b245e48e9fe7a9f6cb3d13fac11cb5f47703a86bc03f0a9606b",
        "forms_sha256": "f524f144f2254889bad1839813bb65229090cb70233c1c9b33c6848e1928a0b3",
        "strings_sha256": "3e02548f4dc055b527a3e7515e5ebf8102b1e3104b24b1c210d0b830558d652a",
    },
}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def u16(data: bytes, offset: int) -> int:
    return struct.unpack_from("<H", data, offset)[0]


def parse_forms(package: bytes) -> dict:
    if len(package) < 6 or package[3] != 2 or int.from_bytes(package[:3], "little") != len(package):
        raise ValueError("invalid Forms package boundary")
    stack = []
    questions = []
    forms = []
    references = []
    stores = []
    formsets = []
    position = 4
    while position < len(package):
        if position + 2 > len(package):
            raise ValueError("truncated IFR opcode header")
        opcode = package[position]
        length = package[position + 1] & 0x7F
        scoped = bool(package[position + 1] & 0x80)
        if length < 2 or position + length > len(package):
            raise ValueError(f"invalid IFR opcode boundary at {position:#x}")
        raw = package[position:position + length]
        question = None
        current = next((item[1] for item in reversed(stack) if item[1] is not None), None)
        if opcode == 0x29:
            if length != 2 or scoped or not stack:
                raise ValueError("unbalanced IFR END")
            stack.pop()
            if not stack and position + length != len(package):
                raise ValueError("data after the FormSet scope")
        else:
            if opcode == 0x0E:
                if position != 4 or stack or length < 23 or not scoped:
                    raise ValueError("expected a single scoped FormSet")
                class_count = raw[22] & 3
                if length != 23 + 16 * class_count:
                    raise ValueError("invalid FormSet length")
                formsets.append(str(uuid.UUID(bytes_le=raw[2:18])))
            elif not stack:
                raise ValueError("IFR opcode outside FormSet")
            if opcode == 0x01:
                if length != 6 or not scoped or any(item[0] == 0x01 for item in stack):
                    raise ValueError("invalid Form scope")
                forms.append(u16(raw, 2))
            elif opcode in (0x25, 0x26):
                raise ValueError("only buffer VARSTORE is supported; EFI/name-value stores are forbidden")
            elif opcode == 0x24:
                if length < 23 or scoped or raw[-1] != 0 or b"\0" in raw[22:-1]:
                    raise ValueError("invalid buffer VARSTORE")
                try:
                    name = raw[22:-1].decode("ascii")
                except UnicodeError as error:
                    raise ValueError("invalid buffer VARSTORE name") from error
                stores.append({"varstore_guid": str(uuid.UUID(bytes_le=raw[2:18])),
                               "varstore_id": u16(raw, 18), "memory_bytes": u16(raw, 20),
                               "varstore_name": name})
            elif opcode in (0x05, 0x07):
                if length < 14 or not scoped or current or not any(item[0] == 1 for item in stack):
                    raise ValueError("invalid numeric/OneOf question scope")
                width = 1 << (raw[13] & 3)
                if length != 14 + width * 3:
                    raise ValueError("invalid numeric/OneOf value width")
                minimum = int.from_bytes(raw[14:14 + width], "little")
                maximum = int.from_bytes(raw[14 + width:14 + 2 * width], "little")
                if minimum > maximum:
                    raise ValueError("unsupported or invalid numeric limits")
                question = {"opcode": opcode, "id": u16(raw, 6), "store": u16(raw, 8),
                            "offset": u16(raw, 10), "width": width, "min": minimum,
                            "max": maximum, "callback": bool(raw[12] & 4),
                            "options": [], "option_defaults": [], "defaults": []}
                questions.append(question)
            elif opcode in (0x06, 0x08, 0x0C, 0x1A, 0x1C, 0x23):
                raise ValueError(f"unsupported question opcode {opcode:#x}")
            elif opcode in (0x09, 0x5B):
                if current is None or scoped:
                    raise ValueError("option/default outside question or expression default unsupported")
                start = 6 if opcode == 9 else 5
                if length < start or raw[start - 1] > 3:
                    raise ValueError("unsupported option/default value type")
                width = 1 << raw[start - 1]
                if length != start + width or width != current["width"]:
                    raise ValueError("option/default value width mismatch")
                value = int.from_bytes(raw[start:], "little")
                if not current["min"] <= value <= current["max"]:
                    raise ValueError("option/default outside numeric limits")
                if opcode == 9:
                    if current["opcode"] != 5:
                        raise ValueError("OneOf option in numeric question")
                    current["options"].append(value)
                    if raw[4] & 0x10:
                        current["option_defaults"].append(value)
                elif u16(raw, 2) == 0:
                    current["defaults"].append(value)
            elif opcode == 0x0F:
                if length != 15 or scoped:
                    raise ValueError("only local REF is supported")
                references.append(u16(raw, 13))
            if scoped:
                stack.append((opcode, question))
        position += length
    if stack or len(formsets) != 1 or len(stores) != 1 or not forms:
        raise ValueError("incomplete FormSet scope or buffer VARSTORE")
    if len(set(forms)) != len(forms) or any(target not in forms for target in references):
        raise ValueError("duplicate forms or non-local REF target")
    store = stores[0]
    if not store["memory_bytes"] or not store["varstore_id"] or not store["varstore_name"]:
        raise ValueError("empty buffer VARSTORE")
    memory = bytearray(store["memory_bytes"])
    used = set()
    question_ids = set()
    seeds = {}
    for item in questions:
        offset, width = item["offset"], item["width"]
        if item["store"] != store["varstore_id"] or offset + width > len(memory):
            raise ValueError("question outside buffer VARSTORE boundary")
        if not item["id"] or item["id"] in question_ids or any(index in used for index in range(offset, offset + width)):
            raise ValueError("duplicate or overlapping buffer question")
        question_ids.add(item["id"])
        used.update(range(offset, offset + width))
        if len(item["defaults"]) > 1 or len(item["option_defaults"]) > 1:
            raise ValueError("ambiguous standard default")
        value, source = item["min"], "numeric_min"
        if item["opcode"] == 5:
            if not item["options"]:
                raise ValueError("OneOf has no options")
            value, source = item["options"][0], "first_oneof_option"
        if item["option_defaults"]:
            value, source = item["option_defaults"][0], "standard_option_default"
        # Evaluate precedence after the whole question, independent of opcode order.
        if item["defaults"]:
            value, source = item["defaults"][0], "explicit_standard_default"
        if item["opcode"] == 5 and value not in item["options"]:
            raise ValueError("OneOf default is not an available option")
        memory[offset:offset + width] = value.to_bytes(width, "little")
        seeds[source] = seeds.get(source, 0) + 1
    return {**store, "formset_guid": formsets[0], "form_ids": forms,
            "question_count": len(questions),
            "callback_question_count": sum(item["callback"] for item in questions),
            "seed_operations": seeds, "memory": bytes(memory)}


def extract_packages(pe32: bytes) -> tuple[bytes, bytes, dict, dict]:
    candidates = []
    for offset in range(len(pe32) - 5):
        if pe32[offset + 3:offset + 5] != b"\x02\x0e":
            continue
        length = int.from_bytes(pe32[offset:offset + 3], "little")
        if length < 27 or offset + length > len(pe32):
            continue
        package = pe32[offset:offset + length]
        try:
            parsed = parse_forms(package)
        except ValueError:
            continue
        candidates.append((offset, package, parsed))
    if len(candidates) != 1:
        raise ValueError(f"expected one complete Forms package, found {len(candidates)}")
    strings = [package for package in hii_strings.find_packages(pe32)
               if package["language"] == "en-US"]
    if len(strings) != 1:
        raise ValueError(f"expected one original en-US Strings package, found {len(strings)}")
    string = strings[0]
    if string["string_info"] + sum(len(block["raw"]) for block in string["blocks"]) != string["length"]:
        raise ValueError("Strings package has data after its END block")
    offset, forms, parsed = candidates[0]
    raw_strings = pe32[string["offset"]:string["offset"] + string["length"]]
    return forms, raw_strings, parsed, {"forms_pe32_offset": offset,
                                       "strings_pe32_offset": string["offset"]}


def extract_firmware(bios: bytes) -> tuple[dict, dict]:
    actual_hash = sha256(bios)
    if len(bios) != BIOS_SIZE or actual_hash != BIOS_SHA256:
        raise ValueError(f"unsupported BIOS; require original M6501RMAS.313 SHA-256 {BIOS_SHA256}; got {actual_hash}")
    if importlib.metadata.version("uefi_firmware") != "1.17":
        raise ValueError("OEM forms preview requires uefi_firmware==1.17")
    from uefi_firmware import AutoParser
    import uefi_firmware.uefi as uefi

    volume = bios[FV_OFFSET:FV_OFFSET + FV_SIZE]
    if volume[40:44] != b"_FVH" or struct.unpack_from("<Q", volume, 32)[0] != FV_SIZE:
        raise ValueError("unexpected FV_05 boundary")
    root = AutoParser(volume, search=False).parse()
    objects = []
    seen = set()

    def walk(obj):
        if obj is None or id(obj) in seen:
            return
        seen.add(id(obj))
        objects.append(obj)
        for child in getattr(obj, "objects", ()) or ():
            walk(child)

    walk(root)
    firmware_files = [obj for obj in objects if isinstance(obj, uefi.FirmwareFile)]
    extracted = {}
    report = {"bios_sha256": actual_hash, "bios_bytes": len(bios),
              "fv_offset": FV_OFFSET, "fv_bytes": FV_SIZE,
              "uefi_firmware_version": "1.17", "values_are_simulated": True,
              "configuration_writes_allowed": False, "modules": {}}
    for name, expected in MODULES.items():
        files = [obj for obj in firmware_files
                 if uefi.sguid(obj.guid).lower() == expected["ffs_guid"]]
        if len(files) != 1:
            raise ValueError(f"expected unique {name} FFS in FV_05, found {len(files)}")
        objects.clear()
        seen.clear()
        walk(files[0])
        sections = [obj for obj in objects if isinstance(obj, uefi.FirmwareFileSystemSection)
                    and obj.type == 0x10]
        if len(sections) != 1:
            raise ValueError(f"expected unique {name} PE32 section, found {len(sections)}")
        pe32 = bytes(sections[0].data)
        if not pe32.startswith(b"MZ") or sha256(pe32) != expected["pe32_sha256"]:
            raise ValueError(f"unexpected original {name} PE32")
        forms, strings, parsed, offsets = extract_packages(pe32)
        for key in ("formset_guid", "varstore_guid", "varstore_id", "varstore_name", "memory_bytes"):
            if parsed[key] != expected[key]:
                raise ValueError(f"unexpected {name} {key}")
        if expected["root_form"] not in parsed["form_ids"]:
            raise ValueError(f"missing {name} root form")
        if sha256(forms) != expected["forms_sha256"] or sha256(strings) != expected["strings_sha256"]:
            raise ValueError(f"original {name} HII package hash mismatch")
        memory = parsed.pop("memory")
        extracted[name] = {"Forms": forms, "Strings": strings, "Memory": memory}
        report["modules"][name] = {**expected, **parsed, **offsets,
                                    "forms_bytes": len(forms), "strings_bytes": len(strings),
                                    "memory_sha256": sha256(memory),
                                    "original_package_bytes_preserved": True}
    return extracted, report


def generate(bios_path: Path, output: Path) -> dict:
    report_path = output.with_suffix(".json")
    if output.resolve() == bios_path.resolve() or report_path.resolve() == bios_path.resolve():
        raise ValueError("output must not overwrite the input BIOS")
    if output.resolve() == report_path.resolve():
        raise ValueError("header and JSON report must have different paths")
    extracted, report = extract_firmware(bios_path.read_bytes())
    lines = ["/* Generated locally from the original BIOS. Values are simulated. */"]
    for name, arrays in extracted.items():
        for kind, data in arrays.items():
            lines.append(f"static const UINT8 g{name}{kind}[] = {{")
            lines.extend("    " + ",".join(f"0x{value:02x}" for value in data[index:index + 24]) + ","
                         for index in range(0, len(data), 24))
            lines.append("};")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    report_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bios", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        report = generate(args.bios, args.out)
    except (ValueError, OSError, importlib.metadata.PackageNotFoundError) as error:
        parser.exit(1, f"OEM forms preview: {error}\n")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
