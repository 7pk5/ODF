#!/usr/bin/env bash
set -euo pipefail
project=$(dirname "$(realpath "$0")")
bundle=$(realpath "$1")
mkdir -p "$project/dist"
"${2:-python3}" - "$project/ODF_Logo.ico" "$bundle/odf.png" <<'PY'
from PIL import Image
import sys
Image.open(sys.argv[1]).save(sys.argv[2])
PY
cp "$project/LICENSE" "$bundle/LICENSE"
cp "$project/uninstall.sh" "$bundle/uninstall.sh"
payload=$(mktemp)
trap 'rm -f "$payload"' EXIT
tar -czf "$payload" -C "$bundle" .
checksum=$(sha256sum "$payload" | cut -d' ' -f1)
output="$project/dist/ODF-linux-$(uname -m).run"
sed "s/@CHECKSUM@/$checksum/" "$project/install_linux.sh" > "$output.tmp"
cat "$payload" >> "$output.tmp"
chmod 755 "$output.tmp"
mv "$output.tmp" "$output"
echo "Created $output"
