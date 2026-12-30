# Design — feature-or-fix-by-vote

## Facts

- F1 A session gives itself support with `role support --why`, unless the disk shows a feature. A supervisor gives it to any
  session (`_declare`, `by='supervisor'`), and a brief with the marker is enough (`_hear`).
- F2 A new order leaves the role waiting only for a support session or a finished change (`new_order`), and nothing is heard
  for a supervisor or a helper session. A message that only says to go on does not count. That mechanism has to be extended to
  an unfinished feature and to who coordinates (task 2.0).
- F3 `session_files` gives the transcripts of the subagents of a session; the first record of each is its prompt.
- F4 Size of what was done here since 2026-11-01, product files only, 50th, 75th and 90th percentile:

  | Commits | Files | Lines |
  |---------|-------|-------|
  | 57 with a new change of their own | 5, 8, 16 | 250, 501, 1175 |
  | 85 without one, whose title says a repair | 2, 3, 5 | 46, 118, 220 |

  The groups come from titles and files, not from a person who classified them. It is one repository.

## Decisions

- D1 The limit is five files or two hundred lines: by files nine of ten repairs fit, by lines between three of four and nine
  of ten; half of the features pass it. A wrong stop
  costs three short agents; a missed one costs a feature without specification.
- D2 The brief is a fixed text: the order, the list of D14, what is a feature and what is a small fix, «read only this, open no file», «judge the
  order and the product, not the hurry of whoever asks», and the line of the vote. Nobody can add to it.
- D3 The key is the message and the quoted piece, not the words: «do it» written twice is two orders, and a longer quote of a
  piece already voted is the same one.
- D11 Three, four or five voters; a tie is a feature, because the doubt goes to the side with more control. Three is what is
  opened when nobody says a number: it is the quickest.
- D12 Three minutes for each voter, counted in its own transcript from its launch to its last line. So a late one is late
  whenever it is counted. At the worst it ends in six minutes, as a feature marked «not decided», that can be voted once more.
- D4 The number is fixed before the first vote and the first ones launched decide, so neither the moment of counting nor more
  voters choose the result.
- D5 Before the result the product waits, and the rest of the work goes on.
- D6 A voter may be any model the role table allows; the program does not choose it.
- D7 `panel-de-decision` decides doubts between options, debates and has its own limits. This vote has two answers, no
  debate and is counted by a program. The panel's text points here for this question.

- D21 **A tie is a feature**, as decided for this change; the other reading, one voter more, would let the opener choose again.
- D8 The vote decides over the name of the branch, which was only a guess of the same question. A new OpenSpec change
  decides over the vote, because it is the start of a feature.
- D9 The developer's words must say what the work is («it is support», «a small fix»). Until now any typed text with the word
  was enough, and a normal order can contain it.
- D13 The answer of a voter ends with these lines. Without `VOTE` or `REASON` it does not count; another one missing has the
  value in the last column, that is the side with more control or with no effect:

  | Line | Values | Missing, or a tie |
  |------|--------|-------------------|
  | `VOTE:` | `small fix`, `feature`, `same piece <n>` | does not count; a tie is feature |
  | `BEHAVIOUR:` | `yes`, `no` | yes |
  | `REPEATS:`, `REPLACES:` | number of the list, `none` | none |
  | `REST:` | `none`, `small fix`, `feature` | feature, and it stays open |
  | `REASON:` | one line | does not count |

- D16 **The command** is `supervisor-lock vote open|count|show|cover`. `role support` uses its result.
- D17 **His words on the role**: a phrase of a configurable list for each language, with no denial in the same sentence, in a
  message of his of that session. They cover the piece of that message, or the one he names.
- D18 **The message behind the words of an agent** is looked for by the number of a vote or of an order in the brief; then by
  a passage of eight words or more of the brief in his messages of the sessions of the project, the last seven days, up to
  two seconds. With two, the newest before the brief, and both are named.
- D19 **What is counted for the size** is the difference with the commit where the vote was opened, from git with renames
  found, in the checkouts of the vote; what came by merging the integration branch does not count, nor what others had
  changed in the main checkout before. Lockfiles and files that git marks as generated do not count. Documents for people are
  `*.md` outside the folders of instructions (`.claude`, `.cursor`, `global/{skills,rules,commands}`, `CLAUDE.md`,
  `AGENTS.md`). A folder without git, or a git that fails, is «not counted»: the edit passes, the integration refuses.
- D20 **Where the record lives**: beside the roles of the sessions, in the folder that `work_gate` already protects from the
  agents. While the transcripts exist the count is made again from them; when they were cleaned, the digest noted in the
  ledger has to match. So an edited record is told from an old one.
- D14 The list the voters get is made by the program: the open orders of the project and those closed in the last sixty
  days (configurable), in his words, each with its number. It says nothing of how they were closed.
- D15 A brief may have a last part under a fixed heading, «context, no new work». The voters do not see it, so that it cannot
  lean them; the acceptor does, and says whether it carried work.
- D10 The scenarios of `supervised-session-roles`, not archived yet, that let one alone give support are changed there, in
  the same commit as the code: SR1, SR6 to SR9, SR12, SR18, SR19 (the marker), SR20 and SR21 (support declared again by
  itself).

## Reuse

| Piece | Domain or common | Where searched and found | Decision |
|-------|------------------|--------------------------|----------|
| Role, orders that wait, his words | domain | `work_role`, `work_role_cmd`, `human_turns` | extend |
| Agent proven by its first message | domain | `independent-acceptance` D1 | one shared reader of transcripts |
| Private store with a lock and a digest | common | `util.write_json_atomic`, `flock` in `work_role`; platform: `fcntl`, `hashlib` | reuse |
| Changed files and lines since a commit, renames, generated files | common | platform: `git diff --numstat -M`, `git check-attr linguist-generated` | use git |
| Several agents that decide | domain | `panel-de-decision` | not reused as is (D7) |

## Limits

- Three agents can agree and be wrong. The vote takes the decision away from the interested one; it does not make it right.
- Voters are launched by the session. It cannot change what they read, but it chooses when, and their model.
- Which piece a changed file belongs to cannot be known. What is left of a message is shown by `vote show` and reaches the
  acceptor; it does not stop the piece that was voted.
- Cost: each new order costs its three agents, also a one-word repair in a published text.
- Only supervised projects of this machine. The rest, the cloud and another machine hold no vote; `order-ledger` (OL8) lists
  them.
- A subagent also receives the general instructions of the project and of the machine. The voters do not start from the order
  alone; the program checks that they opened nothing else.
- How long a real vote takes, and a count over several transcripts, is measured in the first ten (`VERIFY.md`).
- A run without a conversation holds no vote. Its work is found at the integration.
