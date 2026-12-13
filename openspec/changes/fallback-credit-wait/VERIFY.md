# VERIFY — fallback-credit-wait (on the real machine, episode 3 of 2026-12-13)

Task 3.1 (`[prod-verify]`) stays **unchecked**.

It asks for a reserve provider out of quota for longer than `runs.max_attempts` x `runs.credit_retry_min` (100 x 120
min, about 200 hours with this machine's config) and the oldest pending run still `pending credit_refused` with
`attempts` 1.

What the real episode shows (read-only: `fallback-mode run list`, `run result`, the run records, `status --json`):

- Episode 3 lasted about 4 h 50 min (2026-12-13T02:31Z to 07:21Z). That is far short of 200 hours, so the cap could
  not have been reached.
- The machine runs a chain of three providers (`opencode-go`, `zai`, `byteplus`). When `opencode-go` refused for
  credit, each refused run went on at once to `zai` inside the same run, and none stayed `pending credit_refused`: every
  run of the episode for this project ended `done`, `blocked` or `failed`, with `attempts` 0.
- `opencode-go` is still out of its weekly allowance when checked (about 07:40Z: its refusal says it resets in about 16
  h), but there is no run waiting on it: nothing is pending.
- Episode 2 left one run (`4928c5`) with `attempts` 4 and `refused_by: ["opencode-go"]`, ended `done` on `zai`. That is
  the behaviour from before this change was installed; it is not evidence about the cap.

So the situation the task needs (every provider of the chain out of quota, for hundreds of hours, with a run waiting)
did not happen, and it is not claimed. The task can be closed on a machine with a single reserve provider that spends
its quota for longer than the cap, or by a long episode in which every provider of the chain refuses.
