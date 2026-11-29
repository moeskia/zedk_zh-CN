#!/bin/bash
# Copyright 2026 Christian Kohlschuetter
set -euo pipefail
cd "$(dirname "$0")/.."
./scripts/init.sh
python3 tools/localize_sources.py --zedk .
python3 tools/localize_sources.py --edk2 dependencies/edk2
python3 tools/localize_setup.py --edk2 dependencies/edk2
python3 tools/localize_setup.py --edk2 worktrees/edk2-stable202508
python3 tools/generate_runtime.py --edk2 dependencies/edk2 --edk2 worktrees/edk2-stable202508
python3 -m unittest discover -s tests
./scripts/build.sh display MdeModulePkg/Universal/DisplayEngineDxe
./scripts/build.sh main
./scripts/build.sh main Zedk/ZedkLauncher Zedk/UnloadUUID Zedk/OemFormsPreview
./scripts/build-setup_var.sh
python3 tools/package.py
