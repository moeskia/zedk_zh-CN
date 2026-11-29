#!/bin/sh

set -eu
cd "$(dirname "$0")"
exec ./scripts/build-container.sh "$@"
