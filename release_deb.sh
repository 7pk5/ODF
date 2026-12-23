#!/usr/bin/env bash
# Publish an already built package to a dedicated, initialized distribution repository.
set -euo pipefail
cd "$(dirname "$0")"
repo=${1:?Supply the public distribution repository as OWNER/REPO}
if [[ "${repo,,}" == "7pk5/odf" || ! "$repo" =~ ^[a-zA-Z0-9.-]+/[a-zA-Z0-9._-]+$ ]]; then
    echo "Specify a separate distribution repository." >&2
    exit 1
fi
package=dist/odf-amd64.deb
version=$(dpkg-deb -f "$package" Version)
branch=$(gh repo view "$repo" --json defaultBranchRef --jq '.defaultBranchRef.name')
if [[ -z "$branch" ]]; then
    echo "Initialize the distribution repository with a README first." >&2
    exit 1
fi
gh release create "v$version" "$package" --repo "$repo" --target "$branch" \
    --title "ODF $version for Linux" \
    --notes 'Ubuntu 24.04 amd64. Download odf-amd64.deb and run sudo apt install ./odf-amd64.deb from the download directory.'
