#!/usr/bin/env bash
set -euo pipefail
# Replace this check with the locked install and build commands for this language.
if [[ ! -x ./bin/parse ]]; then
  echo 'Build ./bin/parse or customize scripts/build.sh and scripts/parser-adapter.sh' >&2
  exit 1
fi
