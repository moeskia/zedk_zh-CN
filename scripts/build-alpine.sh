#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
./scripts/setup-AlpineLinux.sh
# The container runs as root while bind-mounted checkouts can belong to the host user.
for directory in "$PWD" "$PWD/dependencies/edk2" "$PWD/dependencies/setup_var.efi" "$PWD/worktrees/edk2-stable202508"; do
  git config --global --add safe.directory "$directory"
done
exec bash ./scripts/suite.sh "$@"
