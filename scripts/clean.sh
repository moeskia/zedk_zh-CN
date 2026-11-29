#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
# Never clean dependency sources, translations, or private preview data.
rm -rf -- target/build target/suite target/zedk.zip target/zedk.zip.sha256
