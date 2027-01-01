# VERIFY — places-from-memory

State on 2027-01-01: specified, nothing implemented. Tests in `scripts/toolkit/tests/pieces/test_heavy_job_places.py`.

| Req | Proof required | Task | State |
|-----|----------------|------|-------|
| PM1 the count | `SlotCountTest` of `test_heavy_job.py`; `CountTest`, with the processor rule over six places | 1.1, 1.2 | pending |
| PM1 jobs that rise together | the load test in the cloud, with its figures here | 5.1 | pending |
| PM2 no pause with memory | `PauseTest`: the pure function, and the real program over made memory figures | 2.1, 2.2 | pending |
| PM3 who uses the threads | `ThreadsTest` over made cgroups; once on the machine against `/proc/stat` | 3.1, 3.2 | pending |
| Waits | the replay, and an hour on the machine before and after | 5.2, 5.4 | pending |
