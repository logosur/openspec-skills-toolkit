#!/usr/bin/env bash
# The whole test gate of this repository, as one command for a cloud session (suite `full` of .claude/cloud-tests.json):
# the catalog validator and its tests, the privacy check and its tests, the installer, contract, drift and equivalence
# tests, and the from-zero try-out of the full example override.
#
#   bash scripts/cloud/full-suite.sh
#
# Every step runs even when an earlier one failed, so a single run shows all the red at once instead of one failure per
# run. It exits 0 only when every step passed. The last line is the summary the cloud runner reports:
#   full-suite: tests=<N> failures=<F> errors=<E> steps_failed=<S> [failed: <step>, ...]
# `tests`, `failures` and `errors` add up the three unittest steps (the `discover` step alone ran 2795 tests on the last
# green GitHub Actions run, the number to compare with). The steps are the ones the retired
# .github/workflows/validate-toolkit.yml ran, in the same order.
#
# The `discover` step is the long one (4987 tests, 2616 s in series), so it runs in parallel: scripts/cloud/suite_shards.py
# splits the test files into one shard per core, runs each in its own process with its own HOME and TMPDIR, prints their
# output one after another and fails when the shards ran another number of tests than `discover` finds.
#   FULL_SUITE_SHARDS=N          number of shards (default: `nproc`); 1 runs `unittest discover` in series, as before
#   FULL_SUITE_SHARD_TIMEOUT_S=S seconds a shard may run before it is killed and reported as failed (default 2100)
#   FULL_SUITE_SHARED_HOME=1     shards keep the real HOME and TMPDIR instead of their own
# After the steps it prints how many seconds each took. Sourcing this file only defines the functions; nothing runs.
set -u

failed_steps=()
step_seconds=()
total_tests=0
total_failures=0
total_errors=0

# run_step <label> <command...>: run it, keep its output on the screen, add its unittest counts, remember a failure.
run_step() {
  local label=$1; shift
  local log code ran failures errors started elapsed
  log=$(mktemp)
  echo "=== $label: $*"
  started=$SECONDS
  "$@" 2>&1 | tee "$log"
  code=${PIPESTATUS[0]}
  elapsed=$((SECONDS - started))
  step_seconds+=("$label: ${elapsed}s")
  ran=$(sed -n 's/^Ran \([0-9][0-9]*\) tests\{0,1\} in .*/\1/p' "$log" | tail -n 1)
  failures=$(sed -n 's/^FAILED (.*failures=\([0-9][0-9]*\).*/\1/p' "$log" | tail -n 1)
  errors=$(sed -n 's/^FAILED (.*errors=\([0-9][0-9]*\).*/\1/p' "$log" | tail -n 1)
  total_tests=$((total_tests + ${ran:-0}))
  total_failures=$((total_failures + ${failures:-0}))
  total_errors=$((total_errors + ${errors:-0}))
  rm -f "$log"
  if [ "$code" -ne 0 ]; then
    failed_steps+=("$label")
    echo "=== $label: FAILED (exit $code) in ${elapsed}s"
  else
    echo "=== $label: ok in ${elapsed}s"
  fi
  return 0
}

# discover_step: the `discover` step, in shards of one process each, or in series when FULL_SUITE_SHARDS is 1.
discover_step() {
  local label="toolkit tests (discover)" shards=${FULL_SUITE_SHARDS:-}
  [ -n "$shards" ] || shards=$(nproc 2>/dev/null || echo 1)
  case $shards in ''|*[!0-9]*|0) shards=1 ;; esac
  if [ "$shards" -le 1 ]; then
    run_step "$label" python3 -m unittest discover -s scripts/toolkit/tests -t .
  else
    local extra=()
    [ "${FULL_SUITE_SHARED_HOME:-}" = "1" ] && extra+=(--shared-home)
    run_step "$label" python3 scripts/cloud/suite_shards.py run --shards "$shards" \
      --timeout "${FULL_SUITE_SHARD_TIMEOUT_S:-2100}" ${extra[@]+"${extra[@]}"}
  fi
}

summary() {
  local list=""
  if [ "${#step_seconds[@]}" -gt 0 ]; then
    echo "=== seconds per step"
    printf '    %s\n' "${step_seconds[@]}"
  fi
  if [ "${#failed_steps[@]}" -gt 0 ]; then
    list=" failed: $(IFS=,; echo "${failed_steps[*]}" | sed 's/,/, /g')"
  fi
  echo "full-suite: tests=$total_tests failures=$total_failures errors=$total_errors steps_failed=${#failed_steps[@]}$list"
  [ "${#failed_steps[@]}" -eq 0 ]
}

main() {
  cd "$(dirname "${BASH_SOURCE[0]}")/../.." || exit 2
  run_step "validator tests" python3 -m unittest scripts/test_validate_toolkit.py
  run_step "validate catalog" python3 scripts/validate-toolkit.py
  run_step "privacy check tests" python3 -m unittest scripts/test_privacy_check.py
  run_step "privacy check" python3 scripts/privacy-check.py
  run_step "behaviour contracts check" python3 -m scripts.toolkit.behavior_check check --base origin/main --cloud
  run_step "behaviour contracts run" python3 -m scripts.toolkit.behavior_check run --all
  discover_step
  run_step "try from zero" bash examples/override-full/try.sh
  summary
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then main; fi
