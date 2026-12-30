# Pilot measures, 2026-12-30

Invented messages, on one machine with 12 threads and other work running (load average 16 to 25). Two calls at a time.
Each call was headless, with no tools, no settings and no saved session, and a JSON schema for the answer. This is a pilot to
choose a design: the set is small, its author wrote the prompt too, and it does not prove the bar of MT19.

## Judge: 16 messages, with about 3 000 tokens of invented context

| Model | Right | Doubtful, where one kind was expected | Order called conversation | Median | Longest | List cost of a call |
|-------|-------|---------------------------------------|---------------------------|--------|---------|---------------------|
| `claude-haiku-5-5` | 14 | 2 | 0 | 2.6 s | 4.6 s | 0.0009 to 0.0012 USD |
| `claude-sonnet-5-6` | 16 | 0 | 0 | 2.3 s | 2.8 s | 0.0015 to 0.0022 USD warm; 0.018 USD mean of the first run, cold |

The two doubts of the small model were a "fine, understood, thanks" and a dictated message that joined a feature and a style
fix. Both go up to the stronger model, which got both right. The stronger model ran twice; its answers were read only in the second run.

The set had four orders of one word ("go on", "wake it up", "yes", "remove it"), a long reflection that asks nothing, two
dictated messages, a complaint, a note to keep, a question in the middle of work and a wish for some day.

## Comparison: 8 pairs of literal words and hydrated version

Five pairs had one planted change: who receives, a request left out, a request added, an amount, and "only tell me" turned
into "do it". Three pairs were faithful.

| Model | Planted changes found | False alarms | Time | List cost of a call |
|-------|-----------------------|--------------|------|---------------------|
| `claude-haiku-5-5` | 5 of 5 | 0 of 3 | 2.5 to 9.3 s | 0.0003 to 0.0011 USD |
| `claude-sonnet-5-6` | 5 of 5 | 1 of 3 | 2.1 to 7.2 s | 0.004 to 0.015 USD |

In three of the five, the small model also listed a difference that was not one. So a finding is shown with its two stretches and
the author can answer it; it is not applied by itself.

## Hook

A probe hook on a headless session (CLI 2.1.358) wrote down what it received.

- `UserPromptSubmit` fired for the first message and for one sent in the middle of a turn. The second ran when the running
  tool ended and before the next request to the model.
- Its fields: `cwd`, `hook_event_name`, `permission_mode`, `prompt`, `prompt_id`, `scratchpad_dir`, `session_id`,
  `transcript_path`. No field says who sent it.
- For the first message the transcript did not exist yet.
- `PreToolUse` and `Stop` carry the same `prompt_id`.

Each judge process took about 170 MB of memory at its peak.

## Volume

Counted in the local transcripts of this machine, without reading or keeping any text: between 2 and 175 messages of the owner
in a day, over about 66 days. Half of them have 15 words or fewer, a quarter 5 or fewer, and one in a hundred more than 750.
