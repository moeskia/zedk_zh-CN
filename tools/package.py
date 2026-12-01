#!/usr/bin/env python3
"""Assemble only source-built binaries and public distribution files."""
import hashlib
import shutil
import subprocess
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SUITE_FILES = (
    "prepare-setup.nsh",
    "serial-console-usb.nsh",
    "serial-console.nsh",
    "startup.nsh",
    "unlock-ami-warning.txt",
    "unlock-ami.nsh",
)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def copy_suite_files(suite):
    source = ROOT / "src/suite"
    suite.mkdir(parents=True)
    for name in SUITE_FILES:
        item = source / name
        if item.is_symlink() or not item.is_file():
            raise FileNotFoundError(f"required public suite file is missing or unsafe: {item}")
        shutil.copyfile(item, suite / name)


def package():
    target = ROOT / "target"
    suite = target / "suite"
    if suite.exists():
        shutil.rmtree(suite)
    copy_suite_files(suite)
    main = target / "build/main"
    names = ["ZedkLauncher", "Shell", "UiApp", "SetupBrowser", "UnloadUUID",
             "OemFormsPreview", "PciSioSerialDxe", "TerminalDxe", "FtdiUsbSerialDxe"]
    for name in names:
        shutil.copyfile(main / (name + ".efi"), suite / (name + ".efi"))
    shutil.copyfile(target / "build/display/DisplayEngine.efi", suite / "DisplayEngine.efi")
    boot = suite / "EFI/BOOT/BOOTX64.EFI"
    boot.parent.mkdir(parents=True)
    shutil.copyfile(suite / "ZedkLauncher.efi", boot)
    shutil.copyfile(ROOT / "dependencies/setup_var.efi/target/x86_64-unknown-uefi/release/setup_var.efi", suite / "setup_var.efi")
    for name in ("Start-Zedk-Preview.ps1", "extract_oem_preview.py", "oem_forms.py", "hii_strings.py"):
        shutil.copyfile(ROOT / "tools" / name, suite / name)
    manifest = "".join(f"{digest(p)}  {p.relative_to(suite).as_posix()}\n" for p in sorted(suite.rglob("*")) if p.is_file())
    (suite / "SHA256SUMS.txt").write_text(manifest, encoding="ascii", newline="\n")
    epoch = int(subprocess.check_output(["git", "-C", str(ROOT), "log", "-1", "--format=%ct"], text=True))
    stamp = datetime.fromtimestamp(max(epoch, 315532800), timezone.utc).timetuple()[:6]
    output = target / "zedk.zip"
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(suite.rglob("*")):
            if path.is_file():
                info = zipfile.ZipInfo(path.relative_to(suite).as_posix(), stamp)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o100644 << 16
                archive.writestr(info, path.read_bytes())
    output.with_suffix(".zip.sha256").write_text(f"{digest(output)}  zedk.zip\n", encoding="ascii", newline="\n")
    print(f"{output}: {output.stat().st_size} bytes; SHA-256 {digest(output)}")


if __name__ == "__main__":
    package()
