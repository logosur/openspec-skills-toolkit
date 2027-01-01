# proportionate-effort Specification

## Purpose

Each supervised piece of work has a budget of time, tokens and checks before it starts; what passes it is audited by somebody other than who spends it and ends by cutting, replacing, calling it enough or justifying it.

## Requirements

### Requirement: R1 Work has a budget before it starts
Every mission, helper and check SHALL have a budget before it starts: minutes, tokens and a level of check (`touched` or
`full`). `mission open` SHALL write it in the record, from a default by size (`small`, `normal`, `large`) and by the damage of a
failure (`low`, `high`), without asking for anything. It SHALL print the line `Budget: …` for the brief. A budget or a level above
the default SHALL need a reason. A helper takes the `Budget:` line of its launch, or the default of its class.

#### Scenario: Budget by default
- **GIVEN** a mission of support opened with no size and no damage
- **WHEN** it is recorded
- **THEN** its budget is that of `small` and `low`, with check `touched`, and the line for its brief is printed

#### Scenario: C1, the complete suite is asked for at the start
- **GIVEN** a small change with damage `low`
- **WHEN** it is opened with `--check full` and no reason
- **THEN** it is refused, and the text gives the level of its class

#### Scenario: High damage
- **GIVEN** a mission opened with damage `high`
- **THEN** its level is `full` without giving a reason

#### Scenario: Missions that were already open
- **GIVEN** a mission opened before this change
- **THEN** it takes the default of its kind, and its spending counts from the first look

### Requirement: R2 Spending is measured against the budget, with its product
The watcher of the root SHALL compare, at least every 5 minutes, what each open mission, its helpers, its checks, the root itself
and the standing watchers have spent with their budget. Time of a usage limit, of the developer's approval, of another mission
and of a third party SHALL NOT count. A line `BUDGET <subject> …` SHALL give the spent, the budget and the product in that time. It
SHALL come once for each crossing, not in each look.

#### Scenario: Over budget without product
- **GIVEN** a mission of 45 minutes with 50 spent and no product within its `progress_min`
- **WHEN** the watcher looks
- **THEN** a `BUDGET` line gives 50 of 45 minutes, its tokens, and since when there is no product

#### Scenario: C1, a complete suite runs inside a small mission
- **GIVEN** a mission with check `touched`, whose budget for a check is 10 minutes
- **WHEN** a suite that usually takes 29 minutes starts
- **THEN** the line comes at the first look, not when the 10 minutes are spent

#### Scenario: C2, a helper asks again and again about the same wait
- **GIVEN** a helper that waits for one cloud run
- **WHEN** it asks about that run for the third time with no other work in between
- **THEN** the line gives the times it asked and the tokens it read again, and says to wait once, with a limit

#### Scenario: C3, many test files in one serial batch
- **GIVEN** a command that runs fifteen test files in one process
- **WHEN** it is seen for the first time
- **THEN** the line gives the number of files and says to split them in parallel

#### Scenario: C4, standing watchers
- **GIVEN** nine watchers that have been alive for more than 10 minutes and use 3.5 cores together
- **WHEN** the watcher looks
- **THEN** one line a day gives how many they are, their cores and their budget; it holds no turn, and its exit is a mission of support

### Requirement: R3 Each budget has a named auditor, and nobody audits itself
The root SHALL audit missions. Whoever carries a mission SHALL audit its helpers and checks. The brief that the root wrote SHALL be
audited by its carrier, who may lower its budget or its level; only the root raises them, with a reason. The root's own spending SHALL be audited by another
agent. A decision of whoever spends about its own spending SHALL be refused. A helper or a check at twice its budget with no
decision SHALL go up to the root.

#### Scenario: C1, the brief asks for more than its budget
- **GIVEN** a brief of the root that asks for the complete suite in a mission with check `touched`
- **WHEN** its carrier begins
- **THEN** `mission show` gives it the budget in the record, which is the one that holds, and it can lower it with a reason that is kept with its name

#### Scenario: Nobody audits itself
- **WHEN** the carrier of a mission justifies or raises the budget of that mission
- **THEN** it is refused, and the text names who decides

#### Scenario: The root spends too much
- **GIVEN** a root that spent more than its tokens of one hour, and opened, ordered, replaced, signed or closed nothing in it
- **THEN** a line `BUDGET root` gives both, and a justification is accepted only from a subagent that is not the root's own thread

### Requirement: R4 An excess ends in one of four exits
A `BUDGET` line with no product, or at twice the budget, SHALL hold the end of the turn of the root, as the lines of missions do,
until an exit is recorded: `cut`, `replace`, `enough` or `justified`. The record SHALL answer whether the goal needs it, whether it is
done elsewhere, whether there is a cheaper way, and what is lost if it stops here. No exit SHALL be a question to the developer.

#### Scenario: Cut
- **GIVEN** a mission over its budget
- **WHEN** it is cut, saying what is dropped and the minutes left
- **THEN** its budget starts again with those minutes, and more minutes than the first budget are refused

#### Scenario: Justified, once
- **GIVEN** a mission over its budget
- **WHEN** it is justified with a datum that exists (a commit, a file, a cloud run or a job)
- **THEN** it gets its first budget once more, and a second justification is refused

#### Scenario: Justified without a datum
- **WHEN** it is justified with words only, or with a datum that does not exist
- **THEN** it is refused and the line stays

#### Scenario: A cheaper way is known
- **WHEN** the answers say that the goal does not need it, that it is done elsewhere or that there is a cheaper way
- **THEN** `justified` is refused, and `cut`, `replace` or `enough` are accepted

#### Scenario: Replaced without waiting for an hour
- **GIVEN** a mission over its budget with no product
- **WHEN** it is replaced
- **THEN** no earlier order is needed

#### Scenario: What else holds, and what does not
- **WHEN** one wait is asked about, or a piece reviewed, twice the allowed times
- **THEN** it holds too until an exit is recorded; only a test or a build that runs is held to the minutes of a check (a service or
  a queue is not one), and a resumed helper counts its current run

### Requirement: R5 A met finish is enough
When the finish of a mission is proved and its carrier goes on working, a line `BUDGET <id> enough` SHALL say so, whatever the budget.
`enough` SHALL end the mission and keep what is left as a note that holds nothing. It SHALL be refused while a part of the finish is
missing. Each piece SHALL have one round of review (two in a `large` mission or with damage `high`); one more SHALL need a case
of the order or of the finish that fails.

#### Scenario: C5, a third round of refutation
- **GIVEN** a piece whose review budget is one round
- **WHEN** a helper is launched with `Review: <that piece>` for the second time
- **THEN** the line gives 2 of 1 rounds, and what those rounds find about rare cases is noted, not done

#### Scenario: The finish is met and the work goes on
- **GIVEN** a mission with every part of its finish proved and a carrier that has worked 15 minutes more
- **THEN** the line says that it is enough, and `enough` ends it with its notes

#### Scenario: Not enough yet
- **GIVEN** a mission whose deployment is not proved
- **WHEN** `enough` is recorded
- **THEN** it is refused and names what is missing

### Requirement: R6 What is never cut
This change SHALL NOT stop any process. Hard limits, the copy before something irreversible, the check of what was changed, and
saying what was not checked SHALL stay whatever the budget: no exit lowers the level under `touched`, or under `full` with damage
`high`. A check that its level allows SHALL NOT be told while within one and a half times its usual length.

#### Scenario: C6, a cloud test of normal length
- **GIVEN** a mission with check `full` and a cloud suite that usually takes 29 minutes
- **WHEN** it has run for 35 and advances
- **THEN** there is no line

#### Scenario: C6, long work with product
- **GIVEN** a mission of 180 minutes with 200 spent and a commit 10 minutes ago
- **THEN** it is told once as advancing, and no turn is held

#### Scenario: C6, a check before something irreversible
- **GIVEN** a mission with damage `high`, over its budget
- **WHEN** a `cut` lowers its level or drops its check
- **THEN** it is refused

### Requirement: R7 The audit is cheap
The audit SHALL add no service, timer, process, session or turn of its own, and no question to the developer. It SHALL read only what was
added to a transcript since the last look. A failure of it SHALL be logged and SHALL hold or silence nothing else. The text of the
skill SHALL NOT grow past its limits.

#### Scenario: Its own cost
- **GIVEN** a project with ten open missions and nothing new on disk
- **WHEN** the watcher looks twice
- **THEN** the second look reads no transcript, and both take under one second of CPU

#### Scenario: A record that cannot be read
- **GIVEN** a damaged file of spending
- **THEN** the other lines of the round come as always, and the fault is logged

#### Scenario: Text of the skill
- **WHEN** `skill-lint` runs on the skill
- **THEN** it passes; the core page states in one line that effort matches the goal and who audits it; and the pages of the root, of the
  carrier and of the signals name `BUDGET`

### Requirement: R8 The real cost adjusts the next budget
When a mission ends, its class, budget, spending and exits SHALL be kept. With five or more of a class, its default SHALL be the median
of the last ten, never under half nor over one and a half times the configured value, so that waste does not become the norm.

#### Scenario: Learning
- **GIVEN** a configured 45 minutes and six small missions that took about 30
- **WHEN** another small one is opened
- **THEN** its budget is about 30 minutes

#### Scenario: Waste does not teach
- **GIVEN** the same, with six missions that took 300 minutes
- **THEN** the budget is 67 minutes and no more

### Requirement: R9 The developer's decision on the process counts instead of the vote
`mission open --kind feature` SHALL accept `--process steps|direct` with `--his-words`, the words in which he decided it, in place of
`--votes`, and SHALL record them as its source. The words SHALL be, letter by letter, in a message that he typed in the session that calls
or in the one named. This corrects requirement H50 of the change `supervision-hierarchy`; without his words the vote is still needed.

#### Scenario: He decided it
- **GIVEN** a message typed by him that asks for the whole workflow
- **WHEN** the feature is opened with `--process steps` and those words
- **THEN** it opens without votes, and the record says that he decided it

#### Scenario: Words that he did not write
- **WHEN** the words are in no message typed by him
- **THEN** it is refused, and the vote is named as missing
