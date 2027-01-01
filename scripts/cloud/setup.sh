#!/usr/bin/env bash
# Setup of the cloud suites of this repository (.claude/cloud-tests.json): `full` and `stress` need what the GitHub
# Ubuntu runner used to bring, and a cloud session may not have it. This installs, only when missing and idempotently:
#   - socat, sqlite3, zstd and bubblewrap (apt; the fallback launcher's tests need `bwrap`), dbus and python3-gi (apt; the
#     desktop adapter of the notice center is tested on a private bus), and PyYAML (pip; apt's
#     python3-yaml when pip refuses an externally managed Python);
#   - best effort, never fatal: the Claude Code CLI (npm), for the real-CLI canary tests of the fallback launcher.
# It also checks, without installing anything, what the suites cannot work without: git and Python 3 (3.12 is the
# version the retired CI used; an older one only gets a warning). The android and network probes prepare what they
# measure themselves.
# Exit codes: 0 everything is there; 97 the suite could not be prepared (the code a cloud runner reports for "could not
# run the suite", which cloud-tests never reuses). With everything installed it does nothing and needs no privileges.
set -uo pipefail

fail() { echo "cloud setup: $*" >&2; exit 97; }

command -v git >/dev/null 2>&1 || fail "git is missing"
command -v python3 >/dev/null 2>&1 || fail "python3 is missing"
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)' ||
  echo "cloud setup: warning: python3 is older than 3.12, the version the suites were validated with" >&2

missing_packages=()
command -v socat >/dev/null 2>&1 || missing_packages+=(socat)
command -v sqlite3 >/dev/null 2>&1 || missing_packages+=(sqlite3)
command -v zstd >/dev/null 2>&1 || missing_packages+=(zstd)
command -v bwrap >/dev/null 2>&1 || missing_packages+=(bubblewrap)
command -v dbus-daemon >/dev/null 2>&1 || missing_packages+=(dbus)
# The one of the distribution has to see it: `python3`, even in /usr/bin, may be a newer one that python3-gi is not built for.
sees_gi() {
  local python
  for python in /usr/bin/python3*; do
    "$python" -c 'import gi; gi.require_version("Gio", "2.0")' >/dev/null 2>&1 && return 0
  done
  return 1
}
sees_gi || missing_packages+=(python3-gi)

if [ "${#missing_packages[@]}" -gt 0 ]; then
  if [ "$(id -u)" -eq 0 ]; then
    privileged=()
  elif command -v sudo >/dev/null 2>&1 && sudo -n true 2>/dev/null; then
    privileged=(sudo -n)
  else
    fail "missing ${missing_packages[*]} and no privileges to install them"
  fi
  export DEBIAN_FRONTEND=noninteractive
  "${privileged[@]}" apt-get update -qq || echo "cloud setup: warning: apt-get update failed, trying the install anyway" >&2
  "${privileged[@]}" apt-get install -y -qq --no-install-recommends "${missing_packages[@]}" ||
    fail "apt-get could not install ${missing_packages[*]}"
fi
sees_gi || fail "no Python of /usr/bin can import gi, which the tests of the notice center need"

if ! python3 -c 'import yaml' >/dev/null 2>&1; then
  python3 -m pip install --quiet pyyaml 2>/dev/null ||
    python3 -m pip install --quiet --break-system-packages pyyaml 2>/dev/null ||
    { [ "$(id -u)" -eq 0 ] && DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3-yaml >/dev/null 2>&1; } ||
    fail "could not install PyYAML"
  python3 -c 'import yaml' >/dev/null 2>&1 || fail "PyYAML installed but cannot be imported"
fi

# The real Claude Code CLI: the fallback launcher's canary tests drive it against a loopback stub (never a provider)
# and skip without it. Best effort and never fatal: an absent CLI is a measured gap the suite's skip lines name.
# Pinned to the version the sandbox settings were validated with (permissions.blockFileToolReadsOutsideWorkingDirectories,
# sandbox.filesystem.allowRead).
cli_version="2.1.339"
if ! command -v claude >/dev/null 2>&1 && command -v npm >/dev/null 2>&1; then
  npm install -g --silent "@anthropic-ai/claude-code@$cli_version" >/dev/null 2>&1 ||
    { [ "$(id -u)" -ne 0 ] && command -v sudo >/dev/null 2>&1 && sudo -n npm install -g --silent \
        "@anthropic-ai/claude-code@$cli_version" >/dev/null 2>&1; } ||
    echo "cloud setup: warning: the Claude Code CLI could not be installed; its canary tests will be skipped" >&2
fi
if command -v claude >/dev/null 2>&1; then
  echo "cloud setup: claude $(claude --version 2>/dev/null | head -1)"
else
  echo "cloud setup: claude absent (the real-CLI canary tests of the fallback launcher are skipped)"
fi

# The behaviour contracts compare a change with the base branch (`behavior_check check --base origin/main`). This only
# creates origin/main when a single-branch clone lacks it, best effort and never fatal: it can be stale in a reused
# runner, so `check --cloud` fetches it again itself and exits 2 when it cannot.
if ! git rev-parse -q --verify origin/main >/dev/null 2>&1; then
  git fetch -q origin main:refs/remotes/origin/main 2>/dev/null ||
    echo "cloud setup: warning: origin/main could not be fetched; the behaviour-contract check will fail" >&2
fi
if [ "$(git rev-parse --is-shallow-repository 2>/dev/null)" = "true" ]; then
  git fetch -q --unshallow origin 2>/dev/null ||
    echo "cloud setup: warning: shallow clone; the behaviour-contract check may not find the merge-base" >&2
fi

# One diagnostic line: who runs the suite and whether bubblewrap can create the namespaces the sandbox tests need.
if command -v bwrap >/dev/null 2>&1; then
  if bwrap --ro-bind / / true >/dev/null 2>&1; then bwrap_state="works"; else bwrap_state="cannot create namespaces"; fi
else
  bwrap_state="not installed"
fi
echo "cloud setup: uid=$(id -u) bwrap --ro-bind / / true: $bwrap_state"
exit 0
