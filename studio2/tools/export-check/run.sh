#!/bin/bash
# The real-browser check of exported files: the light and dark switch (CONTRACT.md, "The light and
# dark switch"). It makes a small project of pages, exports it both ways with the code of this
# checkout, opens the files from disk in Chromium and in WebKit, presses the switch with a real click
# and compares the page with the same page on a device set the other way. No studio runs.
#
#   PW_CORE=<a playwright-core folder> studio2/tools/export-check/run.sh [<project workspace> ...]
#
# PW_CORE: a playwright-core whose WebKit is installed on this computer (never run `playwright
#   install` here). CHROME_BIN: a Chromium to use (default: the newest one Playwright has installed).
# STUDIO2_PYTHON: the Python with the studio's packages (default: this checkout's .venv).
# ONLY=chromium or ONLY=webkit runs one engine. Each extra workspace (a real project's folder) is
# exported and checked the same way; pictures of it are left in the out folder's shots/.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
STUDIO2="$(cd "$HERE/../.." && pwd)"
PY="${STUDIO2_PYTHON:-$STUDIO2/.venv/bin/python}"
[ -n "${PW_CORE:-}" ] && [ -d "$PW_CORE" ] || { echo "Set PW_CORE to a playwright-core folder."; exit 2; }
if [ -z "${CHROME_BIN:-}" ]; then
  CHROME_BIN="$(ls -d "$HOME"/Library/Caches/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell 2>/dev/null | sort -V | tail -1)"
fi
export PW_CORE CHROME_BIN
OUT="${EXPORT_CHECK_OUT:-$(mktemp -d "${TMPDIR:-/tmp}/studio2-export-check.XXXXXX")}"
mkdir -p "$OUT"
PYTHONPATH="$STUDIO2/server" "$PY" "$HERE/make.py" "$OUT" "$@" > "$OUT/made.json" || { echo "Could not make the exports."; exit 2; }
echo "Exports in $OUT"
"$PY" -c 'import json,sys; m=json.load(open(sys.argv[1])); print("  one file:", {k: v["switch"] for k, v in m["one"].items()}); print("  folder:", m["folder"])' "$OUT/made.json"
failed=0
for engine in chromium webkit; do
  [ -n "${ONLY:-}" ] && [ "$ONLY" != "$engine" ] && continue
  node "$HERE/drive.cjs" "$engine" "$OUT" "$OUT/made.json" || failed=1
done
[ "$failed" = 0 ] && echo && echo "ALL PASSED" || { echo; echo "SOMETHING FAILED"; }
exit "$failed"
