#!/usr/bin/env bash
# Usage : scripts/build.sh linux|macos|apk|aab|ipa
set -euo pipefail
cd "$(dirname "$0")/.."
target="${1:-linux}"
python3 -m pip install -q "flet==1.1.3" "flet-cli==1.1.3"
flet build "$target" --yes
echo "Résultat dans build/$target"
