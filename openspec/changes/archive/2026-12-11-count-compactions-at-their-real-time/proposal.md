# Proposal — count-compactions-at-their-real-time

## Why

Session recycling counts the compactions of a session since its last recycle (trigger T4) and requires at least one
before it looks at the context right after the latest one (trigger T5). The reader that feeds it,
`global/scripts/lib/supervisor/ctxread.py`, records each compaction at the `timestamp` of its summary record
(`ctxread.py:60-62`). That stamp is not the moment of the compaction: the app stamps the summary with the time of what
it summarizes. In the survey of this change (`evidence/compaction-survey.md`, 814 compactions) the summary is older
than the `compact_boundary` record written at the compaction itself in every case: by 0.7 s at the median, by more
than 5 minutes in 79 cases and by up to 6 h 44 min.

`compactions_since(info, applied_at)` (`ctxread.py:200-203`) keeps only the compactions stamped at or after the
baseline, so a compaction that happened after a recycle was applied, but whose summary is stamped before it, is not
counted. This was found by `fix-skill-seen-after-compaction` (archived in
`openspec/changes/archive/2026-12-11-fix-skill-seen-after-compaction/`: its design D6, task 5.1) and left for its own
change because it alters when sessions are recycled.

## What Changes

- **A compaction is counted at the newest of three lower bounds of its real moment:** its summary's stamp, the stamp
  of the newest `compact_boundary` record read before it, and the stamp of the newest main-chain assistant record read
  before it. In every compaction surveyed that is the boundary's stamp. When the boundary is not in what was read (a
  cold read that starts between the two), it degrades to the newest assistant record before the summary, and then to
  the summary's stamp, which is today's value. It is never earlier than today's value.
- **The reader parses the boundary.** Its prefilter today parses only lines that contain `"isCompactSummary"` or
  `"usage"` (`ctxread.py:51-53`); it also parses `"compact_boundary"` lines.
- **The newest stamp read survives between reads.** It is part of the cached scan state, so a cache offset that falls
  between the boundary and the summary does not lose it.
- **The episode keys of T4 and T5 do not change.** They stay `compact:<summary stamp>` (`recycle.py:223-227`): the
  reader returns the summary stamps next to the counted times, and the detector builds the key from them. An episode a
  recycle already answered (`served`) and the Stop-block count of an episode keep matching after the upgrade.
- **The disk cache gets a format version.** A cache written before this change holds summary stamps as compaction
  times; it is ignored, and the next read is a cold one of the last 4 MB.

## What changes in when sessions are recycled

- **With recycling off** (`recycle.enabled` false, the installed default and today's state of the machine): nothing.
  `ctxread` is only called from paths that return first when the option is off (`recycle.py:541`, `:565`, `:618`,
  `:726`; `recycle_apply.py:282`), and this change adds no caller. No transcript is read and no cache file is written.
- **With recycling on:**
  - for a session never recycled (no baseline, floor 0) the count of T4 and the gate of T5 are unchanged;
  - after a clear that the app performed, the session is read from its new transcript (the app record's
    `cliSessionId` becomes null at the clear and a new id when a message arrives), whose compactions all lie after the
    baseline (INFERENCE, design F7), so nothing changes there either;
  - while the same transcript goes on after a baseline (a recycle declined, failed or not cleared), a compaction that
    happened after the baseline is now counted even when its summary is stamped before it. T4 can reach
    `after_compactions` and T5 can pass its «at least one» gate **sooner or at all**; neither can fire **later or
    less** than today because of this change;
  - at the upgrade, a session whose cache is dropped is read cold: compactions before the last 4 MB become unknown
    (`partial`), which can only make T4 and T5 fire later, the side session-recycling D15.22 already calls safe.

## Out of scope

- Which baseline a recycle that was declined or not cleared should leave (today `baseline_of` returns `applied_at`
  whatever happened next, `recycle.py:195-198`). That is session-recycling's.
- The backwards transcript scans of `fix-skill-seen-after-compaction` (`human_turns.Horizon`); they do not use
  `ctxread`.
- `usage_watch`, which classifies the summary as origin `compact` (`usage_watch/collect.py:186`) and uses no
  compaction time.
- The thresholds, defaults and texts of session recycling.

## Relation to session-recycling

Its requirement «Context size and compactions are read from the session's transcript» says a compaction is a record
with `isCompactSummary` true. That stays true: this change keeps counting summaries and changes only the time each one
is counted at. Its spec is not yet in `openspec/specs/` (the change is open), so this change adds its requirements under
a capability of its own, `compaction-time`, instead of modifying that requirement.

## Impact

- Code (by the apply step, not here): `global/scripts/lib/supervisor/ctxread.py`, `global/scripts/lib/supervisor/recycle.py`
  (the two lines that build the T4/T5 key), a new test file
  `scripts/toolkit/tests/pieces/test_ctxread_compaction_time.py`, and an entry in
  `global/skills/supervisa-sesiones/reference/cambios.md`.
- No new config key, command, flag, exit code, message or JSON field of `recycle --json`. `ctxread.read_info` gains
  one field in its returned `info` (`compaction_stamps`) and one key in its cached state.
