# compaction-time Specification

## Purpose

Session recycling counts the compactions of a session since its last recycle and looks at the context right after
the latest one. This capability fixes when a compaction is counted: at the moment it happened, read from the records
written before its summary, not at the summary's own stamp, which the app sets to the time of what it summarizes. It
keeps the identity of each compaction (its episode key) on the summary's stamp, so nothing already answered is
announced again, and it changes nothing while recycling is off.

## Requirements

### Requirement: A compaction is counted at the moment it happened, not at its summary's stamp

`ctxread.read_info` SHALL record each compaction summary in `info['compactions']` at the newest of three stamps: the
summary's own, the newest main-chain `compact_boundary` read before it, and the newest main-chain assistant record with
usable `usage` read before it. Missing stamps SHALL be left out (none left: 0.0). The result SHALL never be earlier than
the summary's own stamp.

#### Scenario: Summary stamped long before its boundary

- **GIVEN** a transcript with an assistant record at 09:00:00, a `compact_boundary` at 10:00:00, the summary stamped
  09:10:00 two lines later, and an assistant record at 10:00:05
- **WHEN** `read_info` reads it
- **THEN** `compactions` is `[epoch of 10:00:00]`

#### Scenario: Boundary and summary in two reads

- **GIVEN** a transcript ending with a `compact_boundary` at 10:00:00, read once (the cache offset is after the
  boundary), then the summary stamped 09:10:00 and an assistant record appended
- **WHEN** `read_info` reads it again
- **THEN** `compactions` is `[epoch of 10:00:00]`

#### Scenario: Boundary and summary in different chunks of one read

- **GIVEN** a `compact_boundary` at 10:00:00 followed by 1.5 MB of records without `usage` and then the summary stamped
  09:10:00
- **WHEN** `read_info` reads it cold
- **THEN** `compactions` is `[epoch of 10:00:00]`

#### Scenario: The window starts after the boundary

- **GIVEN** a transcript larger than 4 MB whose last 4 MB start after a `compact_boundary` at 10:00:00 and hold the
  summary stamped 09:10:00 with no assistant record before it in the window
- **WHEN** `read_info` reads it cold
- **THEN** `compactions` is `[epoch of 09:10:00]` and `partial` is true

#### Scenario: No boundary, an assistant record before the summary

- **GIVEN** an assistant record at 09:59:00, then the summary stamped 09:10:00, and no boundary
- **WHEN** `read_info` reads it
- **THEN** `compactions` is `[epoch of 09:59:00]`

#### Scenario: What does not count as a boundary or a bound

- **GIVEN** a summary stamped 09:10:00 preceded by a sidechain `compact_boundary` at 10:00:00, a sidechain assistant
  record at 10:00:01, a `compact_boundary` with no `timestamp`, and a user record whose text contains
  `compact_boundary` stamped 10:00:02
- **WHEN** `read_info` reads it
- **THEN** `compactions` is `[epoch of 09:10:00]`

#### Scenario: A summary later than its boundary

- **GIVEN** a `compact_boundary` at 10:00:00 and the summary stamped 10:00:03
- **WHEN** `read_info` reads it
- **THEN** `compactions` is `[epoch of 10:00:03]`

#### Scenario: Two compactions in a row

- **GIVEN** boundary 10:00:00, summary 09:10:00, assistant 10:00:05, boundary 11:00:00, summary 10:20:00
- **WHEN** `read_info` reads it
- **THEN** `compactions` is `[epoch of 10:00:00, epoch of 11:00:00]`

#### Scenario: A summary without a stamp

- **GIVEN** a `compact_boundary` at 10:00:00 and a summary with no `timestamp`
- **WHEN** `read_info` reads it
- **THEN** `compactions` is `[epoch of 10:00:00]` and `compaction_stamps` is `[0.0]`

### Requirement: The reader also returns each summary's own stamp

`read_info` SHALL return `info['compaction_stamps']`, a list of the same length and order as `compactions`, holding each
summary's own `timestamp` (0.0 when it has none). `compactions_since` SHALL keep counting the entries of `compactions` at
or after its argument.

#### Scenario: Both lists

- **GIVEN** the transcript of «Two compactions in a row»
- **WHEN** `read_info` reads it
- **THEN** `compaction_stamps` is `[epoch of 09:10:00, epoch of 10:20:00]` and `compactions_since(info, epoch of
  09:30:00)` is 2

### Requirement: The episode keys of T4 and T5 stay the summary's stamp

`recycle.fired_triggers` SHALL build the T4 and T5 episode key as `compact:<int(max(compaction_stamps))>`, the same
string the detector built before this change for the same transcript. An episode already in `served` SHALL not be
reported again, and the Stop-block count of an episode SHALL not restart, because of this change.

#### Scenario: A served compaction is not announced again after the upgrade

- **GIVEN** recycling on, a supervisor whose `served` holds `T4: compact:<epoch of 09:10:00>`, and a transcript with
  two compactions whose latest summary is stamped 09:10:00 and whose boundary is at 10:00:00
- **WHEN** the detector runs
- **THEN** T4 is not among the fired triggers

#### Scenario: The key of a new episode

- **GIVEN** recycling on, no `served`, and the transcript of the previous scenario
- **WHEN** the detector runs
- **THEN** T4 fires with the key `compact:<int(epoch of 09:10:00)>`

### Requirement: A compaction after the baseline counts even when its summary is stamped before it

With recycling on, a compaction whose boundary is at or after the session's baseline (`applied_at` of its last recycle)
SHALL count toward T4 and toward T5's «at least one», even when its summary is stamped before the baseline. A
compaction whose boundary is before the baseline SHALL not count.

#### Scenario: Same transcript after a declined recycle

- **GIVEN** recycling on, `after_compactions` 2, a supervisor with a marker whose `applied_at` is 09:30:00 and whose
  clear was declined, and its same transcript holding two compactions after 09:30:00: boundaries at 10:00:00 and
  11:00:00, summaries stamped 09:10:00 and 10:20:00
- **WHEN** the detector runs
- **THEN** T4 is among the fired triggers (two compactions since the baseline), where before this change it counted
  one and did not fire

#### Scenario: T5 after the baseline

- **GIVEN** recycling on, `post_compact_tokens` 150000, a baseline at 09:30:00, one compaction with its boundary at
  10:00:00 and its summary stamped 09:10:00, and 160000 right after it
- **WHEN** the detector runs
- **THEN** T5 is among the fired triggers, where before this change `since` was 0 and it did not fire

#### Scenario: A compaction before the baseline stays out

- **GIVEN** a baseline at 10:30:00 and a compaction with its boundary at 10:00:00 and its summary stamped 09:10:00
- **WHEN** the detector runs
- **THEN** `compactions_since` is 0 and neither T4 nor T5 fires

#### Scenario: Never recycled

- **GIVEN** recycling on, no marker, and the transcript of «Same transcript after a declined recycle»
- **WHEN** the detector runs
- **THEN** T4 fires exactly as it did before this change (both compactions count from floor 0)

### Requirement: A cache written before this change is not used

The cached scan SHALL carry a format version, and `ctxread` SHALL ignore a cache without that version or with another
one, read the transcript as a cold read and write a cache with the current version. The cached state SHALL hold the
newest stamp of a boundary or assistant record read so far and `compaction_stamps`.

#### Scenario: Old cache

- **GIVEN** a cache file for the transcript, written in the format before this change, whose state lists one compaction
  at the summary's stamp 09:10:00
- **WHEN** `read_info` reads the transcript, whose boundary for that compaction is at 10:00:00
- **THEN** `compactions` is `[epoch of 10:00:00]` and the cache file now carries the current version

#### Scenario: Old cache of a big transcript

- **GIVEN** an old-format cache of a 10 MB transcript that listed three compactions, two of them in its first 6 MB
- **WHEN** `read_info` reads it
- **THEN** it reads at most the last 4 MB, `partial` is true, and `compactions` lists only the compaction in them

### Requirement: Nothing changes with recycling off, and the cost of a read stays bounded

With `recycle.enabled` off, this change SHALL add no caller of `ctxread`, and `beat`, `wait`, the Stop hook and
`recycle` SHALL read no transcript and write no `ctxcache` file, as before. With it on, a read SHALL keep the 4 MB window,
the 2 s budget and the 1 MB chunks.

#### Scenario: Off

- **GIVEN** `recycle.enabled` false and a supervisor whose transcript holds a compaction
- **WHEN** `supervisor-lock beat`, one `wait` poll and the Stop hook run
- **THEN** the `ctxcache` folder of the supervisor home does not exist afterwards, no line or block names a recycle,
  and the existing «option off» tests of `test_session_recycling_signals.py` and `test_session_recycling_hook.py` pass
  unchanged

#### Scenario: Cost

- **GIVEN** the 300 MB transcript of `BoundedReadTest.test_a_cold_read_of_a_300_mb_transcript_takes_the_tail_only`,
  with a `compact_boundary` and a summary added in its last megabyte
- **WHEN** `read_info` reads it cold
- **THEN** it reads less than 8 MB in less than 0.5 s, the bounds that test already asserts, and counts the compaction
  at the boundary's stamp
