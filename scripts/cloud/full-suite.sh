#!/usr/bin/env bash
# The whole test gate of this repository, as one command for a cloud session (suite `full` of .claude/cloud-tests.json):
# the catalog validator and its tests, the privacy check and its tests, the installer, contract, drift and equivalence
# tests, and the from-zero try-out of the full example override.
#
#   bash scripts/cloud/full-suite.sh
#
# Every step runs even when an earlier one failed, so a single run shows all the red at once instead of one failure per
# run. It exits 0 only when every step passed. The last line is the summary the cloud runner reports:
#   full-suite: tests=<N> failures=<F> errors=<E> [expected_failures=<X>] steps_failed=<S> [failed: <step>, ...]
# `expected_failures`, when there are any: tests that fail and are declared so. They are no failures, and they did not pass.
# `tests`, `failures` and `errors` add up the three unittest steps (the `discover` step alone ran 2795 tests on the last
# green GitHub Actions run, the number to compare with). The steps are the ones the retired
# .github/workflows/validate-toolkit.yml ran, in the same order.
#
# The `discover` step is the long one (7545 tests, over an hour in series), so it runs in parallel:
# scripts/cloud/suite_shards.py runs each test file in its own process with its own HOME and TMPDIR, several at a time and
# the longest first, prints their output one after another and fails when they ran another number of tests than `discover`
# finds. The from-zero try-out, which needs nothing of it, runs next to it. The contract tests are part of `discover`, so
# the contracts step reads how they ended there instead of running them again: one that was skipped or is missing is red.
#   FULL_SUITE_WORKERS=N         test files that run at a time (default: three for every two cores, because the tests wait
#                                for something half of their time: one per core used 48 % of the processor)
#   FULL_SUITE_SHARDS=N          split the files beforehand into N shards, all at once; 1 runs `unittest discover` in series
#                                and the contract tests on their own
#   FULL_SUITE_SHARD_TIMEOUT_S=S seconds a shard may run before it is killed and reported as failed (default 2100)
#   FULL_SUITE_SHARED_HOME=1     shards keep the real HOME and TMPDIR instead of their own
# After the steps it prints how many seconds each took. Sourcing this file only defines the functions; nothing runs.
set -u

failed_steps=()
step_seconds=()
total_tests=0
total_failures=0
total_errors=0
total_expected=0

# run_step <label> <command...>: run it, keep its output on the screen, add its unittest counts, remember a failure.
run_step() {
  local label=$1; shift
  local log code ran failures errors expected started elapsed
  log=$(mktemp)
  echo "=== $label: $*"
  started=$SECONDS
  "$@" 2>&1 | tee "$log"
  code=${PIPESTATUS[0]}
  elapsed=$((SECONDS - started))
  step_seconds+=("$label: ${elapsed}s")
  ran=$(sed -n 's/^Ran \([0-9][0-9]*\) tests\{0,1\} in .*/\1/p' "$log" | tail -n 1)
  # "expected failures=" ends like "failures=": it is taken out first
  failures=$(sed -n 's/expected failures=[0-9]*//; s/^FAILED (.*failures=\([0-9][0-9]*\).*/\1/p' "$log" | tail -n 1)
  errors=$(sed -n 's/^FAILED (.*errors=\([0-9][0-9]*\).*/\1/p' "$log" | tail -n 1)
  expected=$(grep -E '^(OK|FAILED)( \(|$)' "$log" | tail -n 1 | sed -n 's/.*[( ]expected failures=\([0-9][0-9]*\).*/\1/p')
  total_tests=$((total_tests + ${ran:-0}))
  total_failures=$((total_failures + ${failures:-0}))
  total_errors=$((total_errors + ${errors:-0}))
  total_expected=$((total_expected + ${expected:-0}))
  rm -f "$log"
  if [ "$code" -ne 0 ]; then
    failed_steps+=("$label")
    echo "=== $label: FAILED (exit $code) in ${elapsed}s"
  else
    echo "=== $label: ok in ${elapsed}s"
  fi
  return 0
}

# start_aside <label> <command...>: run it next to the steps that follow; finish_aside waits for it and reports it as a step.
start_aside() {
  aside_label=$1; shift
  aside_dir=$(mktemp -d)
  echo "=== $aside_label: started next to the steps that follow"
  (
    started=$SECONDS
    "$@" >"$aside_dir/log" 2>&1
    echo "$? $((SECONDS - started))" >"$aside_dir/end"
  ) &
  aside_pid=$!
}

replay_aside() { cat "$aside_dir/log"; return "$aside_code"; }

finish_aside() {
  local took=0
  wait "$aside_pid"
  aside_code=1   # cut before it could say how it ended
  [ -s "$aside_dir/end" ] && read -r aside_code took <"$aside_dir/end"
  run_step "$aside_label" replay_aside
  step_seconds[${#step_seconds[@]}-1]="$aside_label: ${took}s, next to the others"
  rm -rf "$aside_dir"
}

# discover_step: the `discover` step, one process per test file, or in series when FULL_SUITE_SHARDS is 1. In parallel it
# leaves how every test ended in $ended_record.
ended_record=""
discover_step() {
  local label="toolkit tests (discover)" shards=${FULL_SUITE_SHARDS:-0} workers=${FULL_SUITE_WORKERS:-}
  [ -n "$workers" ] || workers=$(( ($(nproc 2>/dev/null || echo 1) * 3 + 1) / 2 ))
  case $shards in *[!0-9]*) shards=1 ;; esac
  case $workers in *[!0-9]*|0) workers=1 ;; esac
  if [ "$shards" -eq 1 ]; then
    run_step "$label" python3 -m unittest discover -s scripts/toolkit/tests -t .
  else
    local extra=()
    [ "$shards" -eq 0 ] && extra+=(--workers "$workers")
    [ "${FULL_SUITE_SHARED_HOME:-}" = "1" ] && extra+=(--shared-home)
    ended_record=$(mktemp)
    run_step "$label" python3 scripts/cloud/suite_shards.py run --shards "$shards" \
      --timeout "${FULL_SUITE_SHARD_TIMEOUT_S:-2100}" ${extra[@]+"${extra[@]}"} --record "$ended_record"
  fi
}

# contracts_step: every contract test ran and passed: read from the discover step, or run here when that one ran in series.
contracts_step() {
  local ran=()
  [ -n "$ended_record" ] && ran=(--ran "$ended_record")
  run_step "behaviour contracts run" python3 -m scripts.toolkit.behavior_check run --all ${ran[@]+"${ran[@]}"}
  [ -z "$ended_record" ] || rm -f "$ended_record"
}

summary() {
  local list="" expected=""
  [ "$total_expected" -eq 0 ] || expected=" expected_failures=$total_expected"
  if [ "${#step_seconds[@]}" -gt 0 ]; then
    echo "=== seconds per step"
    printf '    %s\n' "${step_seconds[@]}"
  fi
  if [ "${#failed_steps[@]}" -gt 0 ]; then
    list=" failed: $(IFS=,; echo "${failed_steps[*]}" | sed 's/,/, /g')"
  fi
  echo "full-suite: tests=$total_tests failures=$total_failures errors=$total_errors$expected steps_failed=${#failed_steps[@]}$list"
  [ "${#failed_steps[@]}" -eq 0 ]
}

main() {
  cd "$(dirname "${BASH_SOURCE[0]}")/../.." || exit 2
  run_step "validator tests" python3 -m unittest scripts/test_validate_toolkit.py
  run_step "validate catalog" python3 scripts/validate-toolkit.py
  run_step "privacy check tests" python3 -m unittest scripts/test_privacy_check.py
  run_step "privacy check" python3 scripts/privacy-check.py
  run_step "behaviour contracts check" python3 -m scripts.toolkit.behavior_check check --base origin/main --cloud
  start_aside "try from zero" bash examples/override-full/try.sh
  discover_step
  contracts_step
  finish_aside
  summary
}

if [ "${BASH_SOURCE[0]}" = "$0" ]; then main; fi
