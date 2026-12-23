#!/usr/bin/env bash
set -euo pipefail
checksum='@CHECKSUM@'
if [[ "$checksum" == @* ]]; then
    echo "Build the installer using python build_linux.py --installer" >&2
    exit 1
fi
prefix=${ODF_PREFIX:-"$HOME/.local"}
data=${XDG_DATA_HOME:-"$prefix/share"}
base="$prefix/lib/odf"
launcher="$prefix/bin/odf"
desktop="$data/applications/odf.desktop"
mkdir -p "$base" "$prefix/bin" "$data/applications"
if [[ -e "$launcher" || -L "$launcher" ]] && [[ "$(readlink "$launcher" || true)" != "$base/current/ODF" ]]; then
    echo "Another program owns $launcher" >&2
    exit 1
fi
stage=$(mktemp -d "$base/.install.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
start=$(awk '/^__ODF_ARCHIVE__$/{print NR+1; exit}' "$0")
tail -n +"$start" "$0" > "$stage/package"
echo "$checksum  $stage/package" | sha256sum --check --status
mkdir "$stage/app"
tar -xzf "$stage/package" -C "$stage/app"
PYSTRAY_BACKEND=dummy "$stage/app/ODF" --check-install
cat > "$stage/odf.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=ODF — Offline Document Finder
Comment=Search local documents
Exec="$launcher"
Icon=$base/current/odf.png
Terminal=false
Categories=Utility;
EOF
if [[ ! -d "$base/$checksum" ]]; then
    mv -T "$stage/app" "$base/$checksum"
fi
ln -s "$checksum" "$stage/current"
mv -Tf "$stage/current" "$base/current"
ln -sfn "$base/current/ODF" "$launcher"
install -m 644 "$stage/odf.desktop" "$desktop"
echo "ODF installed. Open Offline Document Finder in Applications or run $launcher"
exit 0
__ODF_ARCHIVE__
