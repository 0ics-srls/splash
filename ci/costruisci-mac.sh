#!/usr/bin/env bash
# 0ics: the Mac Studio package of Splash, one script for the release (.github/workflows/rilascio-mac-0ics.yml) and for
# ubuntu-ai's esegui on the Mac (`server/costruzione/esegui splash-mac pacchetto`).
#   ci/costruisci-mac.sh <out>
#     <out>  the archive dist/splash-<version>-arm64-macos<N>.tar.gz of `make package` and its SHA256SUMS go here
#   SPLASH_0ICS_VERSIONE  the version of the archive (required: on the Mac the tree has no .git, and the Makefile reads
#                         RELEASE_VERSION from git describe only when it is not given), e.g. 1.7.7-mac-0ics.1
# The build takes the Makefile's own options: nothing native to the machine that builds it is added.
set -euo pipefail
usage() { echo "usage: SPLASH_0ICS_VERSIONE=<version> ci/costruisci-mac.sh <out>" >&2; exit 2; }
[ $# -eq 1 ] || usage
[ -n "${SPLASH_0ICS_VERSIONE:-}" ] || { echo "costruisci-mac: SPLASH_0ICS_VERSIONE is not set" >&2; usage; }
out=$(mkdir -p "$1" && cd "$1" && pwd)
cd "$(dirname "$0")/.."

nice -n 10 make package RELEASE_VERSION="$SPLASH_0ICS_VERSIONE"
shopt -s nullglob
archives=(dist/splash-"$SPLASH_0ICS_VERSIONE"-arm64-macos*.tar.gz)
[ ${#archives[@]} -eq 1 ] || {
  echo "costruisci-mac: make package left ${#archives[@]} archives of $SPLASH_0ICS_VERSIONE in dist/, not one" >&2
  exit 1
}
cp "${archives[0]}" "$out/"
archive=$(basename "${archives[0]}")
# Two spaces between the sha256 and the name, as sha256sum -c and shasum -c read it.
(cd "$out" && shasum -a 256 -- "$archive" > SHA256SUMS)
cat "$out/SHA256SUMS"
