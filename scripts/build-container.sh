#!/bin/bash
# Copyright 2026 Christian Kohlschuetter
set -euo pipefail
cd "$(dirname "$0")/.."
container=${1:-}
if [[ -n "$container" ]]; then
  shift
else
  for candidate in container podman docker; do
    if command -v "$candidate" >/dev/null; then
      container=$candidate
      break
    fi
  done
fi
if [[ -z "$container" ]]; then
  echo 'No container runtime found. Use ./scripts/suite.sh on a prepared Linux host.' >&2
  exit 1
fi
baseDir=$(pwd)
exec "$container" run --rm --volume "$baseDir:$baseDir" alpine:3.23 "$baseDir/scripts/build-alpine.sh" "$@"
