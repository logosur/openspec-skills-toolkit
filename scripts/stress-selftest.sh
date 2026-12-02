#!/usr/bin/env bash
# Run the supervisor-lock self-test RUNS times at once next to BURNERS busy loops, to catch the cases that only fail
# under load (a slow hook, a timer that fires late, a watcher that misses a beat).
# Cloud only (suite `stress` of .claude/cloud-tests.json): it fills every core on purpose, so it refuses to run anywhere
# but a Claude Code cloud session (CLAUDE_CODE_REMOTE=true) and never on a laptop.
# Usage: bash scripts/stress-selftest.sh [RUNS] [BURNERS]   (logs in $STRESS_LOGS, else a temporary folder)
set -u
runs=${1:-6}
burners=${2:-4}
if [ "${CLAUDE_CODE_REMOTE:-}" != "true" ]; then
  echo "stress-selftest: it fills every core on purpose, so it runs in a cloud session only: ~/.claude/scripts/cloud-tests request --suite stress" >&2
  exit 2
fi
root=$(cd "$(dirname "$0")/.." && pwd)
logs=${STRESS_LOGS:-$(mktemp -d)}
mkdir -p "$logs"
# without the supervision skill in the checkout only the installed-skill lint is skipped, as in the unit test
[ -f "$root/global/skills/supervisa-sesiones/SKILL.md" ] || export SUPERVISOR_SKIP_INSTALLED_LINT=1

busy=()
for _ in $(seq "$burners"); do
  python3 -c 'while True: pass' &
  busy+=($!)
done
started=$(date +%s)
pids=()
for i in $(seq "$runs"); do
  python3 "$root/global/scripts/supervisor-lock" self-test > "$logs/run-$i.log" 2>&1 &
  pids+=($!)
done
for p in "${pids[@]}"; do wait "$p"; done
[ "${#busy[@]}" -gt 0 ] && kill "${busy[@]}" 2>/dev/null
wait 2>/dev/null

failed=0
for i in $(seq "$runs"); do
  last=$(tail -n 1 "$logs/run-$i.log")
  echo "run $i: $last"
  if [ "$last" != "ok: 0 failed" ]; then
    failed=$((failed + 1))
    grep -E '^FAIL' "$logs/run-$i.log" | sed 's/^/    /'
  fi
done
echo "stress-selftest: $failed of $runs run(s) failed, $burners burner(s), $(( $(date +%s) - started )) s (logs in $logs)"
[ "$failed" -eq 0 ]
