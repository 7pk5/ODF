#!/bin/bash
# ODF Linux Uninstaller
# Removes binary, desktop entry, icons, and optionally user data.

set -euo pipefail

prefix=${ODF_PREFIX:-"$HOME/.local"}
base="$prefix/lib/odf"
if [[ -L "$base/current" && "$(readlink "$prefix/bin/odf" || true)" == "$base/current/ODF" ]]; then
    read -rp "Remove ODF and keep documents, settings, index and models? [y/N] " choice
    if [[ "$choice" =~ ^[Yy]$ ]]; then
        rm -f "$prefix/bin/odf" "${XDG_DATA_HOME:-$prefix/share}/applications/odf.desktop" "$base/current"
        for version in "$base"/*; do
            if [[ ${version##*/} =~ ^[0-9a-f]{64}$ && -f "$version/ODF" ]]; then
                rm -rf -- "$version"
            fi
        done
    fi
    exit 0
fi

INSTALL_DIR="${HOME}/.local/bin"
BINARY_NAME="ODF.AppImage"
DESKTOP_FILE="${HOME}/.local/share/applications/odf.desktop"
ICON_DIRS=("${HOME}/.local/share/icons/hicolor"/*/apps/odf.png)

CONFIG_DIR="${XDG_CONFIG_HOME:-${HOME}/.config}/ODF"
CACHE_DIR="${XDG_CACHE_HOME:-${HOME}/.cache}/ODF"
DATA_DIR="${XDG_DATA_HOME:-${HOME}/.local/share}/ODF"

echo "ODF Uninstaller"
echo "==============="
echo "Binary:     ${INSTALL_DIR}/${BINARY_NAME}"
echo "Desktop:    ${DESKTOP_FILE}"
echo "Icons:      ${ICON_DIRS[*]}"
echo "Config:     ${CONFIG_DIR}"
echo "Cache:      ${CACHE_DIR} (includes AI model ~130MB)"
echo "Data:       ${DATA_DIR} (search index)"
echo

read -p "Remove binary & desktop integration? [Y/n] " -n 1 -r
echo
if [[ ! $REPLY =~ ^[Nn]$ ]]; then
    rm -f "${INSTALL_DIR}/${BINARY_NAME}"
    rm -rf "${INSTALL_DIR}/ODF" 2>/dev/null || true
    rm -f "${DESKTOP_FILE}"
    for icon in "${ICON_DIRS[@]}"; do rm -f "$icon"; done
    command -v update-desktop-database >/dev/null && update-desktop-database "${HOME}/.local/share/applications" 2>/dev/null || true
    command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache "${HOME}/.local/share/icons/hicolor" 2>/dev/null || true
    echo "✓ Binary & desktop integration removed"
fi

read -p "Also remove ALL user data (config, index, model cache)? [y/N] " -n 1 -r
echo
if [[ $REPLY =~ ^[Yy]$ ]]; then
    rm -rf "${CONFIG_DIR}" "${CACHE_DIR}" "${DATA_DIR}"
    echo "✓ All user data removed"
else
    echo "Kept user data at:"
    echo "  ${CONFIG_DIR}"
    echo "  ${CACHE_DIR}"
    echo "  ${DATA_DIR}"
    echo "Remove manually later if desired."
fi

# Self-remove if installed alongside binary
SCRIPT_PATH="${INSTALL_DIR}/uninstall.sh"
if [[ -f "${SCRIPT_PATH}" && "$(readlink -f "$0")" == "${SCRIPT_PATH}" ]]; then
    rm -f "${SCRIPT_PATH}"
    echo "✓ Uninstaller self-removed"
fi

echo "Done."