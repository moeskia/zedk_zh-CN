"""Render context-specific HII option help from the audited IFR catalog."""
import json
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / "i18n/oem/contextual-help.json"
NATIVE_CATALOG = ROOT / "i18n/native-context-help.json"
FALLBACK_HELP = {
    "ReadOnly": "此项用于显示当前状态，不能在这里修改。固件没有提供更详细的功能说明。",
    "Unavailable": "此项当前不可调整；固件没有提供禁用原因或更详细功能说明。请保持原值。",
    "Reference": "进入此项对应的页面。固件没有提供具体功能说明；调整页面内参数前，请先确认各项用途。",
    "Action": "执行此项对应的操作。固件没有提供具体功能和影响说明；确认其用途后再执行。",
    "Value": "此项可调整配置值，但固件没有提供具体功能和影响说明。无法确认用途时，请保留当前值。",
}


def c_string(text):
    data = text.encode("utf-16le")
    return "L\"" + "".join(
        f"\\x{int.from_bytes(data[index:index + 2], 'little'):04x}"
        for index in range(0, len(data), 2)
    ) + "\""


def load_entries(path=CATALOG, native_path=NATIVE_CATALOG):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    entries = list(data["entries"])
    if native_path is not None:
        entries.extend(json.loads(Path(native_path).read_text(encoding="utf-8"))["entries"])
    seen = set()
    for entry in entries:
        key = (str(uuid.UUID(entry["formset_guid"])), int(entry["question_id"]))
        text = entry["translation"]
        if (not 0 < key[1] <= 0xFFFF or not 0 <= entry.get("prompt_id", 0) <= 0xFFFF or
                not text.strip() or "\0" in text or key in seen):
            raise ValueError(f"invalid or duplicate contextual help: {key}")
        seen.add(key)
    return data, sorted(entries, key=lambda item: (str(uuid.UUID(item["formset_guid"])), int(item["question_id"])))


def render_header(path=CATALOG, native_path=NATIVE_CATALOG):
    data, entries = load_entries(path, native_path)
    lines = [
        "typedef struct { EFI_GUID FormSetGuid; UINT16 QuestionId; UINT16 PromptId; CONST CHAR16 *Text; } ZEDK_OPTION_HELP_ENTRY;",
        "static CONST ZEDK_OPTION_HELP_ENTRY gZedkOptionHelp[] = {",
    ]
    for entry in entries:
        guid = uuid.UUID(entry["formset_guid"])
        data1, data2, data3 = (
            int.from_bytes(guid.bytes_le[:4], "little"),
            int.from_bytes(guid.bytes_le[4:6], "little"),
            int.from_bytes(guid.bytes_le[6:8], "little"),
        )
        tail = ",".join(f"0x{value:02x}" for value in guid.bytes[8:])
        lines.append(
            f"  {{{{0x{data1:x},0x{data2:x},0x{data3:x},{{{tail}}}}}, "
            f"{int(entry['question_id'])}, {entry.get('prompt_id', 0)}, {c_string(entry['translation'])}}},"
        )
    if not entries:
        lines.append("  {{0}, 0, 0, 0},")
    lines.extend([
        "};",
        f"#define ZEDK_OPTION_HELP_COUNT {len(entries)}",
        f"#define ZEDK_OPTION_HELP_BIOS_SHA256 \"{data['firmware']['bios_sha256']}\"",
    ])
    for name, text in FALLBACK_HELP.items():
        lines.append(f"static CONST CHAR16 gZedkMissing{name}Help[] = {c_string(text)};")
    return "\n".join(lines) + "\n"
