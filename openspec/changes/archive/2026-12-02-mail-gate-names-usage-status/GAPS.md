# GAPS — mail-gate-names-usage-status

Review of the spec against the code before any implementation (phase P1 of `run-spec`). One reviewer, the author of
the spec. An independent confirmation after apply (phase P4) added G-10.

## Consolidated matrix

| Id | Gap | Evidence (FACT) | Status |
|---|---|---|---|
| G-01 | «Read the computed aggregates» had nothing to read: no usage aggregate is stored | `Data.__init__` in `data.py`; the only writers of `state_dir` are `collect.py`, `store.py`, `flow.py`, `watcher.py` | HYDRATED (design D3: `collect` writes one) |
| G-02 | Rebuilding only when `collect` appends records would leave a wrong aggregate forever after a run that died between appending and writing | order of writes in `collect()` | HYDRATED (record file names and sizes compared; scenario) |
| G-03 | Hour buckets must keep today's `week_start < ts` boundary | `Data.since` | HYDRATED (hour index rule; equivalence scenario with a call at the week start) |
| G-04 | Right after an upgrade there are records and no aggregate | `status` never collects | HYDRATED (`missing` state) |
| G-05 | Read patterns are anchored, so a read behind a family prefix is denied by the new pattern | `read_tools` in the hook | HYDRATED (accepted, listed in D2 and pinned) |
| G-06 | An override that sets `send_tools` replaces the list and misses the new pattern | shallow merge in `scripts/toolkit/config.py` | HYDRATED (risk and apply report) |
| G-07 | A draft of D2 listed a name as a substring false positive that does not contain `send_` | pattern run over the synthetic names | HYDRATED (row replaced) |
| G-08 | Existing `status` tests and contract probes assume figures after `collect` and zeros on an empty home | `test_usage_watch.py`, `global/contracts/usage-watch.yaml` | ALREADY (D4 keeps both) |
| G-09 | Other prefixed write names (trash, label, draft, spam) still pass | anchored `send_tools` | REJECTED here: outside the request; a follow-up change |
| G-10 | A hyphenated send name (`send-email`) passes and no text said so (independent confirmation) | D1 pattern needs `send_`; the older patterns are anchored on `_` too | HYDRATED (declared as a known miss and pinned; widening is outside this change) |

UNKNOWN: whether an installed override sets `send_tools` (machine configuration is not read in this phase), and how
long `status` takes on a real state directory before and after (not measured on purpose; D6 compares synthetic runs).

## Pending count

| Metric | Count |
|--------|------:|
| FACT pending hydrate | 0 |
| HYDRATED (spec OK; apply only) | 8 |
| Non-blocking (ALREADY / REJECTED / UNKNOWN) | 3 |

Gaps pending (mejora + apply): 0
