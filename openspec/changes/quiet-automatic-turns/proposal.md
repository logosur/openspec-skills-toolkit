# Proposal — quiet-automatic-turns

## Why

- `contar-lo-justo.md` tells every session to say little, and nothing checks it. Its only test looks for the file name in
  `core.yaml`. In one night two sessions wrote 62 and 27 visible texts in turns the developer had not opened, almost all of
  them intermediate progress. During a voice call each one is spoken aloud.
- The rule itself asks for «what comes next», and several hook texts ask for a line about what is being done.
- A rule loaded once at the start does not reach the session when it matters: at the start of each automatic turn, and
  again after a compaction in the middle of one.

## What Changes

- **`quiet-turns` hook** (`UserPromptSubmit`, and `SessionStart` after a compaction). It works out who opened the turn and
  tells the session how to speak in it: silent, except for three declared matters, when it was not the developer; a full
  answer without commentary when it was, shorter when he spoke.
- **`quiet-turns count`**, read only: per session and period, the visible texts of the turns he did not open, how many carry
  a declared exception and how many break the rule.
- **Follow-up.** A session that broke it hears its own count at its next automatic turn. From the second notice in a day its
  supervisor hears it too, at its own next automatic turn. No Stop is ever blocked for this.
- **Our own texts stop asking for noise.** What they asked to say goes to the register. The obligation to answer him and
  the periodic report stay.

## Out of Scope

- The reminder the app itself adds after a long silence. It has no documented switch; the hook text answers it.
- The texts of the modules another change is editing (`reviews`, `stalls`, `waits`, `watch`, `machine_queue`, `fairness`,
  `settings`).
- Any gate or permission. The question gate, the hand-back guard and the skill gates keep their decisions.

## Acceptance

Each scenario of the spec, checked as `VERIFY.md` says.
