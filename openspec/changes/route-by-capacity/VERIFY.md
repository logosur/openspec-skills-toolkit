# VERIFY — route-by-capacity

State on 2027-01-01: prepared and reviewed, nothing implemented. Tests go in
`scripts/toolkit/tests/pieces/test_cloud_tests_here.py` unless another file is named.

| Req | Proof required | Task | State |
|-----|----------------|------|-------|
| LR1 recipe key | `RecipeTest` | 1.2, 3.1 | pending |
| LR2 same request | `RequestTest` with the real `heavy-job` | 2.1, 3.1 | pending |
| LR3 room means now | `RoomTest` | 2.1 | pending |
| LR4 looked at again | `PumpTest` | 3.2 | pending |
| LR5 real result | `HereRunTest`, `ReturnTest` | 2.2, 2.3 | pending |
| LR6 in flight for everybody | `ReadersTest` | 4.1, 4.2 | pending |
| LR7 own run | `GuardTest` | 4.3 | pending |
| LR8 once | `ReservationTest` | 2.1, 2.3 | pending |
| LR9 not a proof | `CloudOnlyTest` | 3.3 | pending |
| LR10 each machine | `ModeTest` | 1.1 | pending |
| LR11 measured | `MeasureTest` | 1.3, 4.2 | pending |
| LR12 environment | `HereRunTest`, `PumpTest` | 2.1, 2.2 | pending |
| LR13 CPU escape | `test_heavy_job_cpu_escape.py` | 5.1 | pending |
| LR14 wrong or unfit `here` | `RecipeTest` | 1.2 | pending |
| LR15 a red from here | `HereRunTest`, `RequestTest` | 2.2, 3.3 | pending |
| LR16 newer code | `ReturnTest`, `RequestTest` | 2.3, 3.3 | pending |
| LR17 no good reading | `test_heavy_job_cpu_escape.py` | 5.1 | pending |
| LR18 escapes for who waits | `test_heavy_job_cpu_escape.py` | 5.2 | pending |

Not provable before the installation: a real request on the machine with this repository's recipe (7.5), and that the wait goes
down in the other projects, which also need `here` in their recipes.
