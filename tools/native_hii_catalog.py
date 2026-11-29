"""Validate exact-source translations against pinned upstream HII catalogs."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import uuid
from pathlib import Path

from localize_sources import FORMAT, uni_entries

EDK2_COMMIT = "b7a715f7c03c45c6b4575bf88596bfd79658b8ce"
SOURCES = (
    "SecurityPkg/VariableAuthenticated/SecureBootConfigDxe/SecureBootConfigStrings.uni",
    "MdeModulePkg/Universal/DriverHealthManagerDxe/DriverHealthManagerStrings.uni",
    "OvmfPkg/PlatformDxe/Platform.uni",
    "NetworkPkg/IScsiDxe/IScsiConfigStrings.uni",
)


def _git(root: Path, *args: str) -> bytes:
    return subprocess.check_output(["git", "-C", str(root), *args])


def _decode(raw: bytes) -> str:
    if raw.startswith((bytes((255, 254)), bytes((254, 255)))):
        return raw.decode("utf-16")
    return raw.decode("utf-8-sig")


def load_catalogs(edk_root: Path, catalog_path: Path) -> tuple[list[tuple[str, str]], list[tuple[str, str, str]]]:
    revision = _git(edk_root, "rev-parse", "HEAD").decode("ascii").strip()
    if revision != EDK2_COMMIT:
        raise ValueError(f"native HII catalog requires EDK II {EDK2_COMMIT}, found {revision}")
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    if catalog.get("source_commit") != EDK2_COMMIT or set(catalog.get("sources", {})) != set(SOURCES):
        raise ValueError("native HII catalog provenance does not match the pinned source set")

    pairs = []
    scoped = []
    for relative in SOURCES:
        raw = _git(edk_root, "show", f"{EDK2_COMMIT}:{relative}")
        resource = catalog["sources"][relative]
        if hashlib.sha256(raw).hexdigest() != resource.get("sha256"):
            raise ValueError(f"native HII source hash mismatch: {relative}")
        registration = resource["registration"]
        registration_raw = _git(edk_root, "show", f"{EDK2_COMMIT}:{registration['path']}")
        definition = resource["guid_definition"]
        definition_raw = _git(edk_root, "show", f"{EDK2_COMMIT}:{definition['path']}")
        if (hashlib.sha256(registration_raw).hexdigest() != registration["sha256"] or
                hashlib.sha256(definition_raw).hexdigest() != definition["sha256"]):
            raise ValueError(f"native HII package provenance hash mismatch: {relative}")
        symbol = registration["symbol"]
        registration_text = _decode(registration_raw)
        if not re.search(r"HiiAddPackages\s*\(\s*&\s*" + re.escape(symbol) + r"\b", registration_text):
            raise ValueError(f"native HII package registration mismatch: {relative}")
        definition_text = _decode(definition_raw)
        if symbol == "gEfiCallerIdGuid":
            match = re.search(r"FILE_GUID\s*=\s*([0-9A-Fa-f-]{36})", definition_text)
            package_guid = str(uuid.UUID(match[1])) if match else ""
        else:
            match = re.search(re.escape(symbol) + r"\s*=\s*\{([^}]+)\{([^}]+)\}", definition_text)
            values = re.findall(r"0x[0-9a-fA-F]+", match[0]) if match else []
            if len(values) != 11:
                raise ValueError(f"native HII package GUID definition mismatch: {relative}")
            nums = [int(value, 16) for value in values]
            package_guid = str(uuid.UUID(fields=(*nums[:3], nums[3], nums[4], int.from_bytes(bytes(nums[5:]), "big"))))
        if package_guid != resource["package_guid"]:
            raise ValueError(f"native HII package GUID mismatch: {relative}")
        entries = {token: values for token, values, _, _ in uni_entries(_decode(raw))}
        translations = resource.get("strings", {})
        if set(entries) != set(translations):
            raise ValueError(f"native HII token set mismatch: {relative}")
        for token, values in entries.items():
            source = values["en-US"]
            entry = translations[token]
            translation = entry.get("translation")
            if entry.get("source") != source or not isinstance(translation, str):
                raise ValueError(f"native HII source mismatch: {relative}:{token}")
            if "\0" in source or "\0" in translation or FORMAT.findall(source) != FORMAT.findall(translation):
                raise ValueError(f"native HII text validation failed: {relative}:{token}")
            if source.strip():
                pairs.append((source, translation))
                scoped.append((package_guid, source, translation))
        for token, values in resource.get("dynamic_strings", {}).items():
            if token not in entries:
                raise ValueError(f"unknown dynamic HII token: {relative}:{token}")
            for entry in values:
                source, translation = entry["source"], entry["translation"]
                pattern = (r"HiiSetString\s*\([^,]+,\s*STRING_TOKEN\s*\(\s*" + re.escape(token) +
                           r"\s*\)\s*,\s*L\"" + re.escape(source) + r"\"")
                if not re.search(pattern, registration_text) or FORMAT.findall(source) != FORMAT.findall(translation):
                    raise ValueError(f"dynamic native HII literal mismatch: {relative}:{token}")
                scoped.append((package_guid, source, translation))
    return pairs, scoped


def load_catalog(edk_root: Path, catalog_path: Path) -> list[tuple[str, str]]:
    return load_catalogs(edk_root, catalog_path)[0]


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    pairs = load_catalog(root / "dependencies/edk2", root / "i18n/native-generic-hii.json")
    print(f"native HII: {len(SOURCES)} locked UNI sources; {len(pairs)} nonempty exact-source pairs")
