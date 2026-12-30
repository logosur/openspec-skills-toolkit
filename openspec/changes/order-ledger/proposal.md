# Proposal — order-ledger

## Why

An order that ends in a commit can be stopped at the integration. An audit, an explanation, half a message or an order that
nobody took cannot: nothing knows that it exists. A piece was told as finished with its real test pending, and the line that
said so stayed in a register for days. Changes of the toolkit reach the other projects before they are seen working in this
one.

## What Changes

- A ledger of the developer's orders, typed or spoken, filled by the program from the transcripts. An order stays open until
  another agent accepted all its clauses.
- Three states that are not «done»: open, half delivered, and installed under observation. Each has its limit in time and is
  raised.
- Telling him that something is finished without an acceptance is found, together with `quiet-automatic-turns`.
- A change of the toolkit is announced to other projects only when its real test here is recorded as passed.
- What is outside the control is listed and told once. The orders delivered before the installation are reviewed once, by an
  agent from outside.
- An order is cut into clauses by a small model that the program calls, and the program checks that no word of it was left out.
- For each order, who has it and its last fact. The ledger raises what is late to the supervisor that waits, without holding it,
  until the second delivery of `supervision-inventory` takes that over: one place alarms, never two and never none.
- Each request has a place, and the phrase of his that gave it. A new message takes nothing away; until it is read it is
  shown above the list.
- No control waits for a model: the reading is made apart, with limits, and if it fails no earlier hold refuses what he wrote
  later. Only his words stop everything, and only his words lift it.
- One reading for each message, that other pieces can add questions to and that works the same without them.
- What he says on a call and is not delivered is in the ledger, marked so, and is no permission.
- The list is asked before beginning, before answering him and before closing anything, also in the session of the
  supervisor. He sees one line, only when the order changes.
- The texts that said to answer the last message first now say to follow his order.
- An order for always is accepted when something carries it to every session, and is seen from any project.
- An order he has to give again is a failure that the program shows: the earlier one opens again.
- When two orders disagree the last one stands, and the earlier one is marked in the ledger.
- Nobody ends a request alone. What a session says of its own is a proposal. The program itself checks what a program can,
  and asks a small model what has to be understood: one reading lets the session go on, two close a question, and only an
  acceptor accepts work. The session does not choose, launch nor brief who reads.
- What cannot be read is never an empty list: closing refuses, the fault is said, and the ledger is made again from its copy and
  the transcripts.
- What he marks first stays first. Every refusal has a way out, and his order to close a session is always obeyed.
- While nothing can accept yet, the list says so, and claims no more.
- Nothing says that it waits for his answer if the question was not shown to him.
- The new controls act first in one project, chosen by the owner of the machine, and in the others only after they were seen
  working there.

## Impact

- Affected code: a core library `order_ledger.py`, the command `acceptance orders`, `supervisor/orders_gate.py`,
  `supervisor/reading.py`, `supervisor/work_gate.py`, `supervisor/closable.py`, the installer, `supervisor/lint.py` (what
  counts as a supervision text to load again), `supervisor/lock.py` (release).
- The format of the ledger is an interface: `quiet-automatic-turns` reads it.
- It uses the acceptance of `independent-acceptance`.
- `message-triage` will share the reading; the second of the two to be integrated does it (task 4h).

## Current and expected behaviour

| | Today | Expected |
|---|---|---|
| Where an order is kept | nowhere by program (FACT: searched `global/scripts/lib/supervisor`; the backlog is written by the agent) | in the ledger, with its state |
| An order given twice | nothing relates the two (FACT, same search) | the first one opens again, and needs the strictest check |
| Two requests, one after the other | the last one wins; a sentence of a call that is not delivered is lost (FACT: F4) | his order, with his phrase, and what is still open in sight |
| A change of the toolkit | installing it acts in every project at once (FACT: hooks and scripts are installed for the user) | the new controls act where they are being proven |

## Scope

- In: his orders in supervised projects of this machine; who may say «done»; where a new control starts.
- Out: judging whether an order was understood (the acceptor), turning old notes into orders, and what the application shows in
  its own list of steps, or the assistant of a call says by itself.

## Risks

- A message that is no order stays open and makes noise. Two readings close it, that are made anyway with his next messages,
  and meanwhile it does not hold the session.
- A repetition of an order closed long ago may be missed, unless it was for always.
- The readings cost use of the plan: about one small call for each message of his, less than one cent by our sum. The listing
  shows the real cost.
- While no reading can be made, a message is above the list and passes the holds of before: a session could use its name for
  another work. It is counted and shown.
- A small model can misread. It cannot invent words of his, nor close work.
- Every session runs as the same user, so one that forges files by hand can deceive the ledger (`design.md`, Limits).
- Until `independent-acceptance` is installed the list only grows.
- The reader may place a request badly. The line shows it, and he corrects it with any words.

## Answers

Clauses are numbered in the private ledger: Q1 to Q3 of «how his order is followed, and how he knows», K1 to K4 of «somebody
independent checks that all is met», T1 to T4 of «given once, it holds always and everywhere», P1 to P3 of «proven here
first, then the rest». No words of his are here.

| Requirement | Clauses | Mark |
|-------------|---------|------|
| OL1 every order is in the ledger | K1, K2, T3 | paraphrase |
| OL2 no clause is left behind | K1, K2 | literal |
| OL3 saying that it is done without an acceptance | K2 | paraphrase |
| OL4, OL5 the real test pending, and late | P3, T2 | paraphrase |
| OL6 proven here before it is announced | P1, P2 | literal |
| OL7, OL12 silence, left halfway | T2 | paraphrase |
| OL8 what is not watched is said | — | added: says where the rest does not reach |
| OL9 given again is a failure | T1, T2, T3 | literal |
| OL10 the last order stands | T4 | paraphrase |
| OL11 a new control starts in one project | P1 | paraphrase |
| OL13 what was delivered before | T1 | paraphrase |
| OL14 for always, everywhere | T4, T1 | paraphrase |
| OL15, OL16 the place, by his words; nothing taken away | Q1 | paraphrase; two readings of ours, named in D17 |
| OL17 said on a call and not delivered | Q3 | paraphrase |
| OL18 asked before beginning, answering and closing | Q3 | paraphrase |
| OL19 the line when the order changes | Q2 | paraphrase |
| OL20 the texts that said the opposite | Q1 | paraphrase |
| OL21, OL26, OL29 nobody ends a request alone; who speaks is proven; who is judged chooses nothing | K1, K2 | paraphrase; two readings for a question is a decision of ours |
| OL30 what a program can decide costs no reading | — | added: a control that costs too much is avoided |
| OL31 the lists of words come with a value | — | added: without it OL16, OL23 and OL25 do nothing |
| OL32 no control waits for a model | — | added: a control that waits is cancelled, and lets everything through |
| OL33 what is not read goes in front | Q1 | paraphrase; his newest words are not held because a program failed |
| OL35 only his words stop everything and lift it | Q1 | paraphrase; which sentences do it at once is a decision of ours |
| OL34 one reading for each message | — | added: two would cost twice and disagree |
| OL22, OL27 what cannot be read is never good news; made whole again | T3, Q3 | paraphrase |
| OL23 no control without a way out | — | added: no control may stop a session for good, nor his own order |
| OL24 it claims only what can be done today | K1 | paraphrase |
| OL25 nothing waits for him if he was not asked | Q2 | paraphrase |
| OL28 what he marks first stays first | Q1 | paraphrase; that the newest one goes on top is a reading of ours |

K3 (more checks by others) and K4 (that they discuss critically) are answered in `independent-acceptance`, IA5 and IA13.
Out of scope, and what allows it: judging whether an order was understood is in `independent-acceptance` and in
`steps-whoever-launches` (SW12); turning old notes into orders is not asked for.
