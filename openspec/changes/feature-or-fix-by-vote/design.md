# Design — feature-or-fix-by-vote

## Facts

- F1 A session gives itself support with `role support --why`, unless the disk shows a feature. A supervisor gives it to any
  session (`_declare`, `by='supervisor'`), and a brief with the marker is enough (`_hear`).
- F2 A new order already leaves the role waiting (`new_order`, `order_pending`), and a message that only says to go on does
  not. The vote hangs from that mechanism.
- F3 `session_files` gives the transcripts of the subagents of a session; the first record of each is its prompt.
- F4 Size of what was done here since 2026-11-01, product files only, 50th, 75th and 90th percentile:

  | Commits | Files | Lines |
  |---------|-------|-------|
  | 57 with a new change of their own | 5, 8, 16 | 250, 501, 1175 |
  | 85 without one, whose title says a repair | 2, 3, 5 | 46, 118, 220 |

  The groups come from titles and files, not from a person who classified them. It is one repository.

## Decisions

- D1 The limit is five files or two hundred lines: nine of ten repairs fit, and half of the features pass it. A wrong stop
  costs three short agents; a missed one costs a feature without specification.
- D2 The brief is a fixed text: the order, the list of D14, what is a feature and what is a small fix, «read only this, open no file», «judge the
  order and the product, not the hurry of whoever asks», and the line of the vote. Nobody can add to it.
- D3 The key is the message and the quoted piece, not the words: «do it» written twice is two orders, and a longer quote of a
  piece already voted is the same one.
- D11 Three, four or five voters; a tie is a feature, because the doubt goes to the side with more control. Three is what is
  opened when nobody says a number: it is the quickest.
- D12 Three minutes for each voter, counted in its own transcript from its launch to its last line. So a late one is late
  whenever it is counted. At the worst the vote ends in six minutes, with a feature.
- D4 The number is fixed before the first vote and the first ones launched decide, so neither the moment of counting nor more
  voters choose the result.
- D5 Before the result the product waits, and the rest of the work goes on.
- D6 A voter may be any model the role table allows; the program does not choose it.
- D7 `panel-de-decision` decides doubts between options, debates and has its own limits. This vote has two answers, no
  debate and is counted by a program. The panel's text points here for this question.

- D8 The vote decides over the name of the branch, which was only a guess of the same question. A new OpenSpec change
  decides over the vote, because it is the start of a feature.
- D9 The developer's words must say what the work is («it is support», «a small fix»). Until now any typed text with the word
  was enough, and a normal order can contain it.
- D13 The answer of a voter has four lines: `VOTE`, `BEHAVIOUR`, `REPEATS`, `REASON`. For behaviour a tie is yes; an order
  repeats another when most voters name the same one.
- D14 The list the voters get is made by the program: the open orders of the project and those closed in the last sixty
  days (configurable), in his words, each with its number. It says nothing of how they were closed.
- D15 A brief may have a last part under a fixed heading, «context, no new work». The voters do not see it, so that it cannot
  lean them; the acceptor does, and says whether it carried work.
- D10 The scenarios of `supervised-session-roles`, not archived yet, that let one alone give support are changed there, in
  the same commit as the code.

## Reuse

| Piece | Domain or common | Where searched and found | Decision |
|-------|------------------|--------------------------|----------|
| Role, orders that wait, his words | domain | `work_role`, `work_role_cmd`, `human_turns` | extend |
| Agent proven by its first message | domain | `independent-acceptance` D1 | one shared reader of transcripts |
| Several agents that decide | domain | `panel-de-decision` | not reused as is (D7) |

## Limits

- Three agents can agree and be wrong. The vote takes the decision away from the interested one; it does not make it right.
- Voters are launched by the session. It cannot change what they read, but it chooses when, and their model.
- Which piece a changed file belongs to cannot be known. What is left of a message is shown by `vote show` and reaches the
  acceptor; it does not stop the piece that was voted.
- Cost: each new order costs its three agents, also a one-word repair in a published text.
- That a tie means feature is a decision taken for this change. Another reading of the order asks for one more vote.
- A run without a conversation holds no vote. Its work is found at the integration.
