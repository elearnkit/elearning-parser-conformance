#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
# A native batch JSONL adapter can replace this bridge for faster startup.
exec python3 scripts/adapter.py
