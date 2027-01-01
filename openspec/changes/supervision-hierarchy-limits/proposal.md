# Proposal — supervision-hierarchy-limits (third delivery)

**State: written, not ready to code.** It starts with the data of 20 finished missions of a kind, or a month after the first
delivery, whichever comes first. What the data shows unnecessary is dropped then, with its reason.

## Why

The ladder of the first delivery already ends a mission that does not advance. What it does not see is one that advances at
an absurd price, repeats itself, or changes the test that judges it. None of that has been seen often enough to pay for a
control on every call, and limits chosen without data stop good work: the first ones proposed would have stopped 9.5 % of
the subagents of a week.

## What Changes

- A budget for each mission that saves first and warns, and only denies once its limits are measured (H29); its cost as a
  reason to give the order earlier (H21).
- Loops, number of subagents, the check that is frozen, how a carrier ended (H30 to H33).
- The share of idle turns, measured by hand in the first delivery, bounded by code if it is still needed (H26).
- What a worker is told, and the trials of the text with repetitions (H34, H35).
- The text that pushes towards asking, the measure of interruptions and both errors of the control, kept (I9, I10, I14).

## Impact

- Capabilities `supervision-hierarchy` and `interruption-control`. Code: new `budgets.py` and `loops.py`; `reviews.py`.

## Until then

- One limit of subagents at once, written in the brief of the carrier, and an independent check of each result.
