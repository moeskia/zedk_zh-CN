#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ $(git -C dependencies/setup_var.efi rev-parse HEAD) == f36c98be3b2d8541bfb18800baaa734802fab888 ]] || { echo 'Unexpected setup_var baseline' >&2; exit 1; }
python3 tools/localize_sources.py --setup-var dependencies/setup_var.efi
if ! command -v rustup >/dev/null; then
  if ! command -v rustup-init >/dev/null; then
    echo 'Install rustup or rustup-init before building setup_var.' >&2
    exit 1
  fi
  rustup-init --no-modify-path -y --profile minimal --default-toolchain none
  . "${CARGO_HOME:-$HOME/.cargo}/env"
fi
if ! rustup run 1.88.0 rustc --version >/dev/null 2>&1; then
  rustup toolchain install 1.88.0 --profile minimal --target x86_64-unknown-uefi
fi
if ! rustup target list --installed --toolchain 1.88.0 | grep -qx x86_64-unknown-uefi; then
  rustup target add x86_64-unknown-uefi --toolchain 1.88.0
fi
cd dependencies/setup_var.efi
cargo +1.88.0 build --locked --release --target x86_64-unknown-uefi
