#!/usr/bin/env python3
"""Extract verified, private OEM HII packages for the prebuilt read-only player."""
import argparse
import json
import struct
from pathlib import Path

from oem_forms import extract_firmware


def generate(source: Path, output: Path) -> dict:
    if output.resolve() == output.with_suffix(".json").resolve():
        raise ValueError("binary and JSON report must have different paths")
    if source.resolve() in (output.resolve(), output.with_suffix(".json").resolve()):
        raise ValueError("output must not overwrite the BIOS")
    packages, report = extract_firmware(source.read_bytes())
    arrays = [packages[name][kind] for name in ("CBS", "PBS")
              for kind in ("Forms", "Strings", "Memory")]
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(b"ZEDKOEM1" + struct.pack("<6I", *(len(a) for a in arrays)) + b"".join(arrays))
    output.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bios", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(generate(args.bios, args.out), indent=2))
    except (ValueError, OSError) as error:
        parser.exit(1, str(error) + "\n")
