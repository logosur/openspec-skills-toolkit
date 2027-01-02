# Acceptance controls

These public, testable requirements are the reference for the checks below. Keep original user messages, private notes
and transcripts outside this repository. The identifiers link the requirement to its test methods in
`scripts/toolkit/behaviors/`. They do not attest that every private request has reached the registry.

`python3 -m scripts.toolkit.behavior_check check --base origin/main` compares the working tree with Git.
The cloud runs the affected contracts, or all of them in the full suite. Installation compares the last local snapshot.
A static green result establishes contract integrity. It does not certify a test run, an install or a live Desktop session.
Report each separately with its tree, command and result. Keep missing evidence open.

The original statement, introduction marker and test triggers are protected for all registered behaviours.
To extend a promise, keep the original and add a new identifier and cases. To retire it use the existing
[reviewed removal process](../scripts/toolkit/behaviors/README.md). A new `source: docs/file.md#ID` binds a behaviour
to one nonempty level-two heading matching its id and the executable bodies of its named test methods.
Write the expected outcome from the requirement before reading the implementation. Use direct test methods with
assertions. Shared fixtures and the authorship of a review still require independent review. Old installation snapshots
acquire provenance on their first successful upgrade. Restore a damaged snapshot from a known good backup.

### Comparing measured usage

Run `python3 -m scripts.toolkit.efficiency before.json after.json` on two private, task-scoped exports.
Each JSON object contains the `calls` (main, subagent, advisor, total) and `tokens` (in, cw5, cw1h, cr, out) fields
from usage-watch for that run alone. Do not use machine-wide totals. Include distinct `run` identifiers, the
40-character Git `tree`, matching `case`, `environment` and accepted `result` identifiers, positive `elapsed_ms`,
and explicit `complete` and `passed` booleans. Include the work of preparing the summary and all helpers.
To register a reduction, add `savings` alongside `source` on the behaviour. Its `before` and `after` mappings use
this same format with anonymised values only. The gates reject missing evidence, incomparable pairs and non-reductions.
The gates also reject a drop in total volume that masks an increase in input, writes and output combined.
The CLI still reports this as lower volume with a positive `excluding_cache_reads` delta.
They cannot inspect informal claims in chat or verify the origin of supplied figures.
The output shows after minus before. Exit 0 means fewer total tokens in the supplied pair, 1 means no reduction
and 2 means unverified. Report timing and separate cache categories alongside it. Counts do not establish pricing,
quota or the reliability of the input data. A synthetic budget test cannot establish live savings.

## PC-ORDER

Reversing a requirement under the same identifier or dropping a path that selects its tests must fail both gates.

## PC-WITNESS

Changing the expected answer while preserving the assertion count must fail. Independent additions and unrelated edits remain possible.

## PC-SOURCE

Changing or losing the cited section must be detected. Editing its document alone selects the affected contract.

## PC-STATE

A fresh target can start without a record. An existing damaged record must stop installation before any write.

## PC-LAYERS

Comparison code must remain usable without supervisor modules, model clients or remote services.

## PC-DELTA

Include delegated calls, both cache write durations, reads, output and duration. A smaller main-session count alone proves nothing.

## CC-BUDGET

Keep objective, owner, result, evidence, pending work and next action. History growth must not grow the summary. Repeated reads must use the cache and a changed source must invalidate it.

## CC-TRANSFER

Include cached context. Validate scope, Sonnet version and parentage. A refusal, new work or owner change must not silently transfer responsibility or replay the original.

## CC-NOTES

Use only a matching Obsidian note and bounded extracts. Never substitute the full history or treat a long-context approval as permission to revive the old session.

## CC-OWNER

A duplicate notice is delivered once. A paused or replaced owner must not consume it. Emission is distinct from an answer.

## UE-COUNT

Count every call once, including subagents and advisor iterations. Preserve distinct input, cache read, cache write and output counters.

## UE-PRICE

Distinguish cold writes, warm reads and unknown model prices in estimates.
