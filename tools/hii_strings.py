#!/usr/bin/env python3
"""Read-only HII string-package parsing for the private OEM preview."""
from __future__ import annotations

import re
import struct

STRING_PACKAGE = 0x04
UCS2 = 0x14
SCSU = 0x10


def u16(data: bytes, offset: int) -> int:
    return struct.unpack_from("<H", data, offset)[0]


def u32(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def parse_blocks(data: bytes, start: int, end: int) -> list[dict]:
    blocks: list[dict] = []
    pos = start
    string_id = 1
    if not 0 <= start < end <= len(data):
        raise ValueError("invalid string block bounds")

    def require(size):
        if pos + size > end:
            raise ValueError(f"truncated string block at 0x{block_start:x}")

    def read_string(wide):
        nonlocal pos
        first = pos
        if wide:
            while pos + 1 < end:
                if data[pos:pos + 2] == b"\0\0":
                    text = data[first:pos].decode("utf-16le")
                    pos += 2
                    return text
                pos += 2
            raise ValueError(f"unterminated UCS-2 string at 0x{first:x}")
        nul = data.index(0, pos, end)
        pos = nul + 1
        return data[first:nul].decode("latin-1")

    while pos < end:
        block_start = pos
        kind = data[pos]
        pos += 1
        if kind == 0x00:
            blocks.append({"kind": "end", "raw": data[block_start:pos]})
            return blocks
        if kind in (SCSU, UCS2, 0x11, 0x15):
            font = kind in (0x11, 0x15)
            if font:
                require(1)
                pos += 1
            text_start = pos
            text = read_string(kind in (UCS2, 0x15))
            blocks.append({"kind": "string", "type": kind, "font": font, "id": string_id, "text": text,
                           "raw": data[block_start:pos], "slots": [(text_start, pos - text_start)]})
            string_id += 1
            continue
        if kind in (0x12, 0x13, 0x16, 0x17):
            font = kind in (0x13, 0x17)
            if font:
                require(1)
                pos += 1
            require(2)
            count = u16(data, pos)
            pos += 2
            texts = []
            slots = []
            for _ in range(count):
                item_start = pos
                texts.append(read_string(kind in (0x16, 0x17)))
                slots.append((item_start, pos - item_start))
            blocks.append({"kind": "strings", "type": kind, "font": font, "id": string_id,
                           "texts": texts, "raw": data[block_start:pos], "slots": slots})
            string_id += count
            continue
        if kind == 0x20:
            require(2)
            duplicate = u16(data, pos)
            pos += 2
            blocks.append({"kind": "duplicate", "type": kind, "id": string_id,
                           "duplicate": duplicate, "raw": data[block_start:pos]})
            string_id += 1
            continue
        if kind == 0x21:
            require(2)
            count = u16(data, pos)
            pos += 2
            blocks.append({"kind": "raw", "type": kind, "id": string_id, "count": count,
                           "payload": data[block_start + 1:pos], "raw": data[block_start:pos]})
            string_id += count
            continue
        if kind == 0x22:
            require(1)
            count = data[pos]
            pos += 1
            blocks.append({"kind": "raw", "type": kind, "id": string_id, "count": count,
                           "payload": data[block_start + 1:pos], "raw": data[block_start:pos]})
            string_id += count
            continue
        if kind in (0x30, 0x31, 0x32):
            width = {0x30: 1, 0x31: 2, 0x32: 4}[kind]
            require(1 + width)
            length = int.from_bytes(data[pos + 1:pos + 1 + width], "little")
            if length < 2 + width or block_start + length > end:
                raise ValueError(f"invalid extension length at 0x{block_start:x}")
            pos = block_start + length
            blocks.append({"kind": "raw", "type": kind, "payload": data[block_start + 1:pos],
                           "raw": data[block_start:pos]})
            continue
        raise ValueError(f"unsupported string block 0x{kind:02x} at 0x{block_start:x}")
    raise ValueError(f"string package at 0x{start:x} has no END block")


def parse_package(data: bytes, offset: int) -> dict:
    if offset < 0 or offset + 12 > len(data):
        raise ValueError("truncated string package header")
    length = u32(data, offset) & 0xFFFFFF
    if data[offset + 3] != STRING_PACKAGE or length < 0x34 or offset + length > len(data):
        raise ValueError("not a string package")
    header_size = u32(data, offset + 4)
    string_info = u32(data, offset + 8)
    if header_size < 0x2E or header_size > 0x100 or string_info < header_size or string_info >= length:
        raise ValueError("invalid string package header")
    raw_lang = data[offset + 0x2E:offset + header_size].split(b"\0", 1)[0]
    if not raw_lang or not re.fullmatch(rb"[A-Za-z0-9-]+", raw_lang):
        raise ValueError("invalid language")
    blocks = parse_blocks(data, offset + string_info, offset + length)
    return {"offset": offset, "length": length, "header_size": header_size,
            "string_info": string_info, "language": raw_lang.decode("ascii"), "blocks": blocks}


def find_packages(data: bytes) -> list[dict]:
    packages = []
    for offset in range(len(data) - 0x34 + 1):
        if data[offset + 3] != STRING_PACKAGE:
            continue
        try:
            packages.append(parse_package(data, offset))
        except (ValueError, UnicodeError, IndexError, struct.error):
            continue
    return packages


def string_texts(package: dict) -> dict[int, str]:
    texts: dict[int, str] = {}
    for block in package["blocks"]:
        if block["kind"] == "string":
            texts[block["id"]] = block["text"]
        elif block["kind"] == "strings":
            texts.update({block["id"] + index: value
                          for index, value in enumerate(block["texts"])})
        elif block["kind"] == "duplicate":
            if block["duplicate"] not in texts:
                raise ValueError("duplicate references an undefined string")
            texts[block["id"]] = texts[block["duplicate"]]
    return texts
