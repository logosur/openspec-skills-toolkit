# Design — skill-every-session

## Facts

| # | What | State |
|---|------|-------|
| F1 | The gate looks only at `WORK_TOOLS` and the app terminal; the matcher repeats that list | FACT: `child_skills.py`, `gate`; `hooks.supervision.json` |
| F2 | `judge` answers «exempt» when no lock still supervises, that is, none, or the last beat was more than 24 h ago | FACT: `child_skills.py`, `judge`; `lock.py`, `lock_still_supervises` |
| F3 | A load of a skill is recorded only while some lock file exists | FACT: `child_skills.py`, `gate` |
| F4 | A test fixes today that every tool out of the list is not held | FACT: `test_supervised_skills_gate.py`, `test_every_work_tool_is_held_and_every_other_one_is_not` |
| F5 | A matcher that leaves some names out by a negative look-ahead is accepted by the app | HYPOTHESIS, task 1 |
| F6 | The required skills are `supervisa-sesiones` and `multiagente`, each only where it is installed and a session can load it | FACT: `config/supervision.json`, `required` |

## Decisions

**D1. The list is turned round.** What reads is a short list and changes little; what acts grows with each connector. So the
written list is the one that is never held, and a new tool is held from its first day. For a connector, a tool reads when its
name begins with one of a few verbs (`get`, `list`, `read`, `search`, `find`, `status`) and every other word of it is on a
written vocabulary of reading: a list of what may not be said always misses a verb. A read whose name has a word nobody
listed is held until the skill is loaded; the word is added here then.

**D2. In the existing piece.** Same detector, same proof, same exemptions, same texts. A second hook would judge the same session
twice and could disagree.

**D3. Without a lock, by the evidence.** Each load of a required skill is recorded by project, lock or no lock, and that session
renews it with each message. The project counts for 24 hours. That number is a value of this author, not of his order: it copies
the time a lock without beats still counts, and it is one constant. The others are asked
only for the skill that is active there, not for both. INFERENCE from his words, that speak of a session with the skill active
and not of a lock.

**D4. The exit is always in the hand of the session.** Calling `Skill` is never held and is itself the proof. If the skill
cannot be loaded there, it is not asked. Nobody is cut in the middle: a project that starts to count holds a session from its next message.

## What a session cannot use as a way round

- The proof of a load is the call that succeeded (PostToolUse of `Skill`), under the exact name: a call that was denied or
  failed, or a skill of another plugin with the same last name, proves nothing.
- A connector tool is free only when every word of its name is on the vocabulary of reading; anything else holds it.
- What cannot be read holds: the note of what was asked, and a lock file of the project. The way out is always the load.
- The 24 hours of SE2 run from the last message or acting call of the session that brought the skill (renewed at most
  every ten minutes, so that an ordinary call stays cheap).

Residual cases, not covered:

- A lock whose last beat is more than 24 hours old, or no lock at all: nothing holds the project but SE2, which ends 24
  hours after the last activity of a session that loaded the skill. A session that only reads for a day does not count.
- A damaged lock file holds the sessions of its own project folder. A child in another folder cannot be told: the file
  that named its supervisor is the one that does not read.
- An error of the control itself lets the call pass, and is logged.

## Reuse

Everything is in this repository: `child_skills.py`, `lock_still_supervises`, the census. Nothing was searched outside: the
piece is domain, and it is an extension of one that exists.

## Limits

- What counts is the call to `Skill`, not that the session follows it.
- The program does not see a tool for which the app runs no hook.
- A session that loaded the skill before the install is not recorded until it loads it again.
- After a lock is released, the other sessions are asked for that skill for those 24 hours.
- Without a lock, the skills themselves lead to taking the lock or pending work; only the text of the hook says not to. It is tested as text.
- A project may turn `skill_without_lock` off only as a key that grants, that is, with the approval of the owner.
- Without a lock there is no supervisor to read the census: the proof is asked with `supervisor-lock sessions` by hand.
