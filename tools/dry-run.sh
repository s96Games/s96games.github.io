#!/usr/bin/env bash
# Local dry run of the site tools (doc 20 §4.3): unit tests, check and build of the fixture and
# of games/, no network. Ends with SITE DRY RUN OK, or stops at the first failure.
#   bash tools/dry-run.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
export PYTHONDONTWRITEBYTECODE=1
D="$(mktemp -d)"
trap 'rm -rf "$D"' EXIT

fail() { echo "SITE DRY RUN FAILED: $*" >&2; exit 1; }
step() { echo "== $*"; }

step "unit tests"
python3 tools/test_site.py || fail "tests"

step "check and build: fixture"
python3 tools/site.py check --root tools/fixtures/example || fail "check of the fixture"
python3 tools/site.py build --root tools/fixtures/example --out "$D/fixture" || fail "build of the fixture"
[ -f "$D/fixture/example/index.html" ] || fail "fixture game page was not written"
[ -f "$D/fixture/index.html" ] || fail "fixture index was not written"

step "check and build: games/"
python3 tools/site.py check --root . || fail "check of games/"
python3 tools/site.py build --root . --out "$D/site" || fail "build of games/"
[ -f "$D/site/index.html" ] || fail "index.html was not written"
[ -f "$D/site/404.html" ] || fail "404.html was not written"

echo "SITE DRY RUN OK"
