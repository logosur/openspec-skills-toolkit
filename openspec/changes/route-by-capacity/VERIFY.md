# VERIFY — route-by-capacity

State on 2027-01-01: implemented, every class below green on a developer's machine (each class in its own process). The full suite in
the cloud is still to run (7.3). Tests go in
`scripts/toolkit/tests/pieces/test_cloud_tests_here.py` unless another file is named.

| Req | Proof required | Task | State |
|-----|----------------|------|-------|
| LR1 recipe key | `RecipeTest` | 1.2, 3.1 | green |
| LR2 same request | `RequestTest` with the real `heavy-job` | 2.1, 3.1 | green |
| LR3 room means now | `RoomTest` | 2.1 | green |
| LR4 looked at again | `PumpTest` | 3.2 | green |
| LR5 real result | `HereRunTest`, `ReturnTest` | 2.2, 2.3 | green |
| LR6 in flight for everybody | `ReadersTest` | 4.1, 4.2 | green |
| LR7 own run | `GuardTest` | 4.3 | green |
| LR8 once | `ReservationTest` | 2.1, 2.3 | green |
| LR9 not a proof | `CloudOnlyTest` | 3.3 | green |
| LR10 each machine | `ModeTest` | 1.1 | green |
| LR11 measured | `MeasureTest` | 1.3, 4.2 | green |
| LR12 environment | `HereRunTest`, `PumpTest` | 2.1, 2.2 | green |
| LR13 CPU escape | `test_heavy_job_cpu_escape.py` | 5.1 | green |
| LR14 wrong or unfit `here` | `RecipeTest` | 1.2 | green |
| LR15 a red from here | `HereRunTest`, `RequestTest` | 2.2, 3.3 | green |
| LR16 newer code | `ReturnTest`, `RequestTest` | 2.3, 3.3 | green |
| LR17 no good reading | `test_heavy_job_cpu_escape.py` | 5.1 | green |
| LR18 escapes for who waits | `test_heavy_job_cpu_escape.py` | 5.2 | green |
| LR19 several runners | `RunnersTest` (new file `test_cloud_tests_runners.py`) | 8.1, 8.2 | green |
| LR20 outdated runs | `OutdatedTest` (same file) | 8.3 | green |
| LR21 quiet jobs | `test_heavy_job_quiet_slots.py`: `AtOnceTest`, `AdmissionTest`; a lowered setting: `ClosedPlaceTest` | 9.1 | green |
| LR23 quiet is measured | `test_heavy_job_quiet_slots.py`: `UseTest`, `TurnTest` (without its turn), `TwoSlotJobTest`, `CoveredEmulatorTest`; `test_heavy_job_cpu_escape.py`: `MeasureTest` | 9.1 | green |
| LR22 what it waits for | `test_heavy_job_quiet_slots.py`: `StatusTest`, `ClosedPlaceTest` | 9.2 | green |
| LR24 a reserved first one enters with fewer slots | `test_heavy_job_quiet_slots.py`: `PartialEntryTest`; with real jobs, `test_heavy_job_fairness.py`: `PartialEntryRunTest`; `test_heavy_job_policy.py`: `MayEnterPartlyTest`, `SimulatorMechanicsTest` | 9.3 | green |
| LR25 vitals of a container job | `test_heavy_job_vitals.py`: `TreeVitalsTest` | 9.4 | green |
| LR26 a waiter goes on with what is installed | `test_heavy_job_reload.py` (real processes over a copy that is replaced) | 9.5 | green |
| LR27 a long job gives back slots | `test_heavy_job_fairness.py`: `DemotionTest` in a pool of 2, `DemotionInABiggerPoolTest` in one of 3, seen red first; `test_heavy_job_quiet_slots.py`: who waits for memory with and without a slot free, slots that make no room; `test_heavy_job_policy.py` | 9.6, 7.2e | green |
| LR28 the machine of a result | `test_cloud_tests_kit.py`: `RunTest` | 10.1 | green |
| LR29 a job that writes to disk | `test_heavy_job_vitals.py`: `TreeVitalsTest`; measured on a real one: 169 MiB in 20 s while it read `stalled` | 9.7 | green |
| LR30 a slot is free as soon as its command ends | `test_heavy_job_scope.py`: `GuardStartTest`; 20 rounds beside five other files | 7.3e, 7.3f | passed |
| D20 the same tests, by name | `test_suite_shards.py`: `RunnerTests`; 7351 names before, 7393 after, none lost | 7.3d | green |

The tests of LR13, LR17 and LR18 that describe the new behaviour fail with the `heavy-job` of before this change: the escape stays
shut by a light job, and a try with `--no-wait` starts through the escapes.

On the machine, 2027-01-01: a job that waited while LR26 was installed went on with the new program in its place. A request of this repository that would have waited for the
cloud started here at once (11:20) and was cut by its limit of 30 minutes, with the machine loaded and its ten files one after another; it went back to the cloud by itself
(7.5, 7.6). LR27 has left no `demoted` line in the history yet: no job of two or more slots has lasted thirty minutes since. The other projects still need
`here` in their recipes.
