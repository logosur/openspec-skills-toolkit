# opencode event fixtures

Recorded on 2026-12-21 with `opencode run --pure --format json` 1.19.6, for task 0.1 of the change
`fallback-opencode-engine`. Each `<case>.jsonl` is the standard output of one run and `<case>.exit` is its exit status.
Tests for the opencode adapter read them instead of starting a binary.

| Case | What it is | Exit |
|------|------------|------|
| `reply` | A text reply, no tool | 0 |
| `tool_ok` | A `bash` call that works, then a reply | 0 |
| `tool_fail` | A `read` of a missing file (`state.status` `error`), then a reply: the run goes on | 0 |
| `tool_denied` | A file tool and a command that name a path outside the clone: refused to the model, the run goes on | 0 |
| `e401`, `e402` | One request answered 401 or 402: one `error` event, tried once | 1 |
| `e429_none`, `e429_retry5` | A 429 without and with `retry-after: 5`: six requests, then one `error` event (`isRetryable` true), after about 74 s and 30 s | 1 |
| `real_task` | A real task of seven model steps (look, read, run tests, edit, run tests, write a file) with an open model of a real provider; the only fixture not made with the local stand-in | 0 |

How they were made: a local stand-in that speaks the chat-completions protocol with scripted answers (every case but
`real_task`), a made-up key, a private home and XDG tree, the fallback runner's own sandbox and relay, and a scratch
repository of invented files. Scrubbed: the scratch paths became `/work/clone` and `/work/run`, the stand-in's port
became 40000, and the real run holds no key, host or account data. The `date` and `server` response headers are those
of the stand-in. Message and part identifiers are opencode's own and mean nothing.
