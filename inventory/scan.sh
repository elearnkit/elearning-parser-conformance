#!/usr/bin/env bash
set -euo pipefail
java_root=$(cd "$1" && pwd)
classpath="$java_root/target/classes:$(cat "$java_root/target/spec-classpath")"
java -cp "$classpath" "$(dirname "$0")/Inventory.java"
