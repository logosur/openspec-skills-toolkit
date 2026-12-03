## ADDED Requirements

### Requirement: Memory verdict from two percentages

`heavy-job memory --need PCT` SHALL answer GO (exit 0) only when MemAvailable, as a percentage of MemTotal, is at
least PCT plus `memory_reserve_pct`, and memory pressure (PSI `some avg10`) is at most `memory_psi_some_max_pct`;
otherwise it SHALL answer WAIT (exit 75), as the last text line and the `verdict` key of `--json`. Both limits SHALL
be percentages from the config piece `heavy-job` (defaults 15 and 10), with an inclusive boundary.

#### Scenario: Enough RAM and low pressure

- **GIVEN** MemTotal 32 GiB, MemAvailable 20 GiB (62.5 %), PSI some avg10 0.5 and the default config
- **WHEN** a session runs `heavy-job memory --need 30`
- **THEN** it exits 0 and its last line starts with `GO:`

#### Scenario: RAM short of need plus reserve

- **GIVEN** MemAvailable 12 GiB of 32 GiB (37.5 %)
- **WHEN** a session runs `heavy-job memory --need 30`
- **THEN** it exits 75 and its last line starts with `WAIT:` and says `37.5 % < 45 %`

#### Scenario: Pressure blocks even with free RAM

- **GIVEN** MemAvailable 62.5 % and PSI some avg10 25
- **WHEN** a session runs `heavy-job memory --need 30`
- **THEN** it exits 75 and names the pressure as the reason

#### Scenario: Limits come from the config piece

- **GIVEN** `memory_reserve_pct` 40 and `memory_psi_some_max_pct` 0.1
- **WHEN** a session runs `heavy-job memory --need 30` with 62.5 % available and PSI 0.5
- **THEN** it exits 75 naming 70 % and 0.1 %

### Requirement: Swap and load are data, never a gate

Swap used/total and load per core SHALL be reported and SHALL NOT change the verdict. No configuration key, default,
output or brief SHALL carry a swap percentage threshold.

#### Scenario: Swap nearly full does not block

- **GIVEN** swap 99 % used and RAM and PSI within limits
- **WHEN** a session runs `heavy-job memory --need 30`
- **THEN** it exits 0 and says swap does not decide

#### Scenario: Empty swap does not admit

- **GIVEN** swap empty and RAM short of need plus reserve
- **WHEN** a session runs `heavy-job memory --need 30`
- **THEN** it exits 75

#### Scenario: High load does not block

- **GIVEN** a load of 8 per core and RAM and PSI within limits
- **WHEN** a session runs `heavy-job memory --need 30`
- **THEN** it exits 0 and reports the load per core

### Requirement: Failure paths never read as GO

An unreadable MemTotal or MemAvailable SHALL give UNKNOWN (exit 3), never GO. A kernel without
`/proc/pressure/memory` SHALL decide on RAM alone and say so. `--need` outside 0–100, or need plus reserve above 100,
SHALL be a usage error (exit 2). A config value of the wrong type or out of range SHALL fall back to its default with
one stderr line.

#### Scenario: Unreadable meminfo

- **GIVEN** the meminfo file cannot be read
- **WHEN** a session runs `heavy-job memory --need 0`
- **THEN** it exits 3 and its last line starts with `UNKNOWN:`

#### Scenario: Kernel without PSI

- **GIVEN** no pressure file
- **WHEN** a session runs `heavy-job memory --need 30` with 62.5 % available, and again with 37.5 %
- **THEN** the first exits 0 saying the RAM alone decides, the second exits 75

#### Scenario: Impossible need

- **WHEN** a session runs `heavy-job memory --need 101`, `--need -1` or `--need 90` (90 + 15 > 100)
- **THEN** each exits 2 with the reason on stderr

#### Scenario: Corrupt config values

- **GIVEN** `memory_reserve_pct` 150, `memory_psi_some_max_pct` "x" and `memory_top_holders` 0
- **WHEN** the settings are read
- **THEN** the defaults 15, 10 and 10 are used and three warnings are printed

### Requirement: Holders report with kill lines only for scan orphans

The report SHALL list the `memory_top_holders` biggest processes of the uid by RSS plus VmSwap, each with its swap and
its flags (`orphan`, `reparented`, `session`, `job`, `container`). A kill line SHALL be printed only for the orphans
`heavy-job scan` lists, with that group's `kill <PID…>`. Zombies SHALL be listed apart with their parents, kernel
threads skipped, and a fake `/proc` SHALL never trigger the real orphan scan.

#### Scenario: Ranking and flags

- **GIVEN** a fake `/proc` with a reparented server (900 MB RSS + 400 MB swap), an editor (1 GB), a session process, a
  marked job process, a container process and a kernel thread
- **WHEN** the five biggest holders are read
- **THEN** the server ranks first, is flagged `reparented` and has no kill line, and the others carry their flags

#### Scenario: Orphans get the scan's kill line

- **GIVEN** `scan` lists pids 900 and 901 as one orphan group and pid 902 is a reparented leftover
- **WHEN** the holders are read
- **THEN** 900 carries `kill 900 901`, 901 is flagged `orphan` and 902 has no kill line

#### Scenario: Zombies

- **GIVEN** a zombie whose parent is alive
- **WHEN** the holders are read
- **THEN** the zombie is not a holder and is listed apart with its parent

### Requirement: Bounded wait

`heavy-job memory --need PCT --wait` SHALL re-measure every `--interval` seconds until GO (exit 0) and SHALL stop with
75 once `--max-wait` seconds have passed, printing the last report. With GO at the first measure it SHALL return at
once. `--max-wait` 0 or absent means no limit, so the waiting procedure SHALL always pass one.

#### Scenario: Memory is freed during the wait

- **GIVEN** 37.5 % available, freed to 62.5 % at the third measure
- **WHEN** a session runs `heavy-job memory --need 30 --wait --max-wait 30`
- **THEN** it says it is waiting and exits 0 with a `GO:` last line

#### Scenario: The wait expires

- **GIVEN** 37.5 % available that never changes
- **WHEN** a session runs `heavy-job memory --need 30 --wait --max-wait 0.1`
- **THEN** it exits 75 and says the time is up

### Requirement: Waiting procedure

`heavy-job memory --help` SHALL carry the waiting procedure: on WAIT, a bounded background `--wait`; when the wait
starts, ONE read-mostly audit agent with the brief of `--brief` (not one per re-check); on swap, the waiting session
decides with the audit's facts whether to keep waiting or to free swap by means allowed without root; on expiry, its
documented sources and decision panel; UNKNOWN never taken as GO. The gate SHALL treat `heavy-job memory …` as light.

#### Scenario: The help carries the procedure

- **WHEN** a session runs `heavy-job memory --help`
- **THEN** it shows the five steps, `--brief` and the UNKNOWN exit

#### Scenario: The checker is light for the gate

- **WHEN** the gate classifies `heavy-job memory --need 30 --wait --max-wait 600`
- **THEN** it is not a heavy command

### Requirement: Audit brief

`heavy-job memory --brief --need PCT` SHALL print a fixed brief that asks for a verdict
`JUSTIFICADA | NO JUSTIFICADA | PARCIAL` (justified, not justified, partial) with evidence and before/after figures,
and uses the read-only `project-pause free --dry-run` when that piece exists.

#### Scenario: The brief is filled

- **WHEN** a session runs `heavy-job memory --brief --need 30`
- **THEN** the brief names `heavy-job memory --need 30`, `heavy-job scan`, `project-pause free --dry-run` and the three
  verdicts, and carries no swap percentage

### Requirement: The audit stops only scan orphans

The brief SHALL allow stopping only the orphans `heavy-job scan` lists, by PID with their own kill line, and SHALL ask
to report the line when the kill gate refuses it. It SHALL forbid pattern kills, stopping or pausing sessions or
projects, containers, `sudo`, `swapoff`, `drop_caches` and `sysctl`.

#### Scenario: The brief is fenced

- **WHEN** a session runs `heavy-job memory --brief --need 30`
- **THEN** the only kill it allows is the `kill <PID>` line `heavy-job scan` prints, and it names `pkill`, `killall`,
  `sudo`, `swapoff` and `drop_caches` as forbidden

#### Scenario: Audit on the real laptop

- **GIVEN** a real WAIT on the machine before opening several local sessions
- **WHEN** the waiting session follows the procedure
- **THEN** one audit agent reports a verdict with evidence, stops at most the orphans `scan` lists, and the session
  goes on only after GO
