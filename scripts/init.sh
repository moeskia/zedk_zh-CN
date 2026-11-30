#!/bin/bash
# Copyright 2026 Christian Kohlschuetter
set -euo pipefail
cd "$(dirname "$0")/.."
baseDir=$(pwd)
git submodule update --init dependencies/edk2 dependencies/setup_var.efi
expected=b7a715f7c03c45c6b4575bf88596bfd79658b8ce
actual=$(git -C dependencies/edk2 rev-parse HEAD)
[[ $actual == $expected ]] || { echo "Unexpected EDK II baseline: $actual" >&2; exit 1; }
actual=$(git -C dependencies/setup_var.efi rev-parse HEAD)
[[ $actual == f36c98be3b2d8541bfb18800baaa734802fab888 ]] || { echo "Unexpected setup_var baseline: $actual" >&2; exit 1; }
mkdir -p worktrees
if [[ -e worktrees/edk2-stable202508/.git ]]; then
  git -C dependencies/edk2 worktree repair "$baseDir/worktrees/edk2-stable202508"
else
  git -C dependencies/edk2 worktree prune
  git -C dependencies/edk2 worktree add --detach "$baseDir/worktrees/edk2-stable202508" d46aa46c8361194521391aa581593e556c707c6e
fi
actual=$(git -C worktrees/edk2-stable202508 rev-parse HEAD)
[[ $actual == d46aa46c8361194521391aa581593e556c707c6e ]] || { echo 'Unexpected DisplayEngine baseline' >&2; exit 1; }
for source in dependencies/edk2 worktrees/edk2-stable202508; do
  git -C "$source" submodule update --init BaseTools/Source/C/BrotliCompress/brotli MdeModulePkg/Library/BrotliCustomDecompressLib/brotli MdePkg/Library/BaseFdtLib/libfdt MdePkg/Library/MipiSysTLib/mipisyst
  make -C "$source/BaseTools" -j2
done
