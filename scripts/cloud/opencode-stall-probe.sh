#!/usr/bin/env bash
# Suite `opencode-stall-probe` of .claude/cloud-tests.json: task 0.6 of the change fallback-opencode-engine.
# Installs the pinned opencode release into a temporary prefix, checks bubblewrap and runs
# scripts/cloud/opencode-stall-probe.py under a hard time limit (quiet and loaded, network open and none).
# Cloud only: the load phase fills every core and a stalled opencode grows past a gigabyte, so it refuses to run
# anywhere but a Claude Code cloud session (CLAUDE_CODE_REMOTE=true), as scripts/stress-selftest.sh does.
# Usage: bash scripts/cloud/opencode-stall-probe.sh [extra arguments for opencode-stall-probe.py]
# Variables: OPENCODE_VERSION (default: the release the probes of the change used), OPENCODE_PROBE_LIMIT_S (hard limit
# of the probe itself, default 900; the install has its own 300 s).
# Exit codes: 2 refused (not a cloud session); 97 could not be prepared (no node, npm or bwrap, the install failed or
# gave another version); otherwise the probe's own (0 quiet phase stalled at most once in twenty, 1 more, 124 or 137 hard
# limit hit, 2 wrong usage or no binary, 3 a phase measured no start at all).
set -uo pipefail

OPENCODE_VERSION=${OPENCODE_VERSION:-1.19.6}
limit_s=${OPENCODE_PROBE_LIMIT_S:-900}

if [ "${CLAUDE_CODE_REMOTE:-}" != "true" ]; then
  echo "opencode-stall-probe: it fills every core on purpose, so it runs in a cloud session only: ~/.claude/scripts/cloud-tests request --suite opencode-stall-probe" >&2
  exit 2
fi

root=$(cd "$(dirname "$0")/../.." && pwd)
fail() { echo "opencode-stall-probe: $*" >&2; exit 97; }

command -v node >/dev/null 2>&1 || fail "node is missing"
command -v npm >/dev/null 2>&1 || fail "npm is missing"
command -v bwrap >/dev/null 2>&1 || fail "bubblewrap (bwrap) is missing: run scripts/cloud/setup.sh first"
command -v timeout >/dev/null 2>&1 || fail "timeout is missing"

prefix=$(mktemp -d "${TMPDIR:-/tmp}/opencode-probe.XXXXXX") || fail "could not create a temporary prefix"
cleanup() { rm -rf "$prefix"; }
trap cleanup EXIT

echo "opencode-stall-probe: installing opencode-ai@$OPENCODE_VERSION into a temporary prefix"
timeout --kill-after=15 300 npm install --prefix "$prefix" --no-audit --no-fund --no-save --loglevel=error \
  "opencode-ai@$OPENCODE_VERSION" || fail "the install of opencode-ai@$OPENCODE_VERSION failed"

bin="$prefix/node_modules/.bin/opencode"
[ -x "$bin" ] || fail "the install left no executable at node_modules/.bin/opencode"
# a private home so that nothing of the session's own configuration is read, even by the version check
version=$(HOME="$prefix/home" XDG_CONFIG_HOME="$prefix/home/.config" XDG_DATA_HOME="$prefix/home/.local/share" \
  XDG_CACHE_HOME="$prefix/home/.cache" XDG_STATE_HOME="$prefix/home/.local/state" \
  timeout --kill-after=5 30 "$bin" --version 2>/dev/null | tail -n 1)
[ "$version" = "$OPENCODE_VERSION" ] || fail "the installed opencode reports '$version', not $OPENCODE_VERSION"
echo "opencode-stall-probe: opencode $version, bubblewrap $(bwrap --version 2>/dev/null | head -n 1)"

timeout --kill-after=30 "$limit_s" python3 "$root/scripts/cloud/opencode-stall-probe.py" --opencode "$bin" --network both "$@"
status=$?
[ "$status" -eq 124 ] && echo "opencode-stall-probe: hard limit of ${limit_s} s reached" >&2
exit "$status"
