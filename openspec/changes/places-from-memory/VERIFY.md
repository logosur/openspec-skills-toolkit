# VERIFY — places-from-memory

State on 2027-01-01: implemented; the proofs in the cloud and on the machine are pending. Tests in `scripts/toolkit/tests/pieces/test_heavy_job_places.py`.

| Req | Proof required | Task | State |
|-----|----------------|------|-------|
| PM1 the count | `SlotCountTest` of `test_heavy_job.py`; `CountTest`, with the processor rule over six places | 1.1, 1.2 | passed |
| PM1 the work ends no later | the load test in the cloud, with its figures here; the replay | 5.1, 5.2 | pending |
| PM2 no pause with memory | `CoveredTest`, the pure function; `PauseTest`, the real program over made memory figures | 2.1 to 2.3 | passed |
| PM3 who uses the threads | `ThreadsTest` over made cgroups; once on the machine with a known load in a scope | 3.1, 3.2, 5.5 | pending |
| When the work ends | an hour on the machine with three places and one with six | 5.4 | pending |
