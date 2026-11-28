# Exit codes 5 and 6 of `mailbox` and `stores`

Read this when either command exits 5 or 6, and before `stores fastlane`. Both scripts, and `access-setup`, are in
`~/.claude/scripts/`.

## Code 5: not configured

The one JSON line on stdout names the `piece`, what is `missing` (each `setting` and `why`) and whether setup was
`skipped` before.

1. Stop what needs that access. Nothing else answers in its place.
2. Say what is missing in plain words, in the user's language.
3. Offer two choices: set it up now (`access-setup <piece>`, which creates a template and opens it for the owner to
   fill in) or skip it (`access-setup <piece> --skip`).
4. Carry on with the work that does not need that access.
5. Ask again the next time the code appears. A recorded skip changes the wording, not the code.

- Never ask for a password or a key in the conversation, and never accept one there.
- Never fill a placeholder with a guess.
- If `access-setup` says the piece is configured and the code is still 5, the `missing` list says what to add
  (`mailbox doctor` shows what is wrong with a password variable).

## Code 6: refused

`stores fastlane` did not accept the request, and fastlane was not started. Do not work around the refusal: no direct
`fastlane`, and no edit of the config or of the wrapper to get through. Say what was refused and leave it to the
project's own release flow and its rules.

## Before `stores fastlane`

It is the one thing here that changes a store: it uploads and promotes to Google Play testing tracks. The operations it
accepts, their parameters and its limits are in `stores --help`.
