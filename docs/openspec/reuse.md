# Reuse before building

Part of preparing any change, before its design. The agent classifies and searches on its own, without being asked, and
never turns the classification into a question for the developer.

## 1. Split the spec and classify each piece

One test: **without this product's name and rules, would a thousand other projects need the same?**

- **Domain** (no): what this product decides: its rules, calculations and texts, and the values it chooses (who, when, how
  many). It is written here, with no search. What a library happens to do never replaces it.
- **Common** (yes): the machinery that carries it out: storage, sending, scheduling, retries, parsing, permissions,
  exports, interface controls, and technical standards such as a file or date format. It is searched.
- **Mixed:** split it, the values to the domain and the machinery to the common part. "Remind the customer two days before,
  except members" is a rule (who and when, domain) and a scheduled sending (common).

Proportion:

- A change that only touches a text, a style or a configured value: no search and no record.
- A common piece of only a few lines of simple code needs no search, no row and no dependency.
- If no common piece has to be searched and nothing comes from another repository (section 4): one line in the proposal,
  `Reuse: none, <reason>`, and no table.
- Searching outside never adds features: only what the spec asks for is searched.

## 2. Search each common piece

In this order, stopping at the first that does what the spec asks: (1) this repository and what it already installs, (2) the
platform or framework in use, with its official components, (3) another installable library, (4) projects to build on or
learn from. If step 4 leaves a choice of project, the `panel-de-decision` skill makes it (its case «elegir en qué proyectos
basarse»).

An empty result counts only after a control: the same search, asked for something known to be there, finds it.

## 3. Record it

A `## Reuse` section in `design.md` (in `proposal.md` if there is no design):

| Piece | Domain or common | Where it was searched and what was found | Decision |
|---|---|---|---|

- A domain piece has no search ("—") and its decision is "own".
- "Nothing found" names the places searched.
- Writing a common piece from scratch needs its reason: licence, weight, security, or nothing fits.

## 4. Declare what is taken from another repository

Only when code, rules, data, tests or a design come from one, or the change says it is based on or inspired by one.
Installing a library and calling its public API needs only its row above. For each repository, before any code:

- **Source:** URL, licence and full commit hash. Never a branch, and never a tag without its hash.
- **Parts:**

  | Outside file | Taken: functions, rules, data, tests or idea | Left out, and why | Where it goes here, and how it is adapted |
  |---|---|---|---|

  When only part of a module is used, the row separates what is taken from what is left out inside that module.
- **Notices:** which licence or copyright notices have to be kept, and in which file.

"Inspired by X" is not a declaration. If only an idea is taken, its row says which idea and in which file it was seen.

## While implementing

- No common piece is started without its recorded search.
- Outside code is adapted to this project, never pasted verbatim. The notices its licence requires are kept.
- A part that turns out to be needed and is not declared goes into the declaration first, then into the code.

## Review of the spec

Each of these is a gap backed by the spec's own text (FACT):

- a common piece of more than a few lines with no recorded search, or "nothing found" without where;
- a common piece written from scratch without a reason;
- a mixed piece that was not split, or a domain rule replaced by what a library does;
- another project named as a base or inspiration without the declaration of section 4;
- a source with no commit hash or no licence, or a row that does not say what is taken, or what is left out and why.

A change of text, style or a configured value has none of these gaps.

## Verification of the code

Only when section 4 applies, or the code or the request points to another repository. Done by someone who did not write the
code: a subagent with a fresh context, given the declaration, the diff and the outside repository at the declared commit. It
compares in both directions and returns FAIL if:

- the code has a rule, a function, data or a test that comes from the outside repository and is not declared, or was
  declared as left out;
- a passage is copied verbatim (required notices and names or values fixed by a format do not count);
- something declared as taken is missing, or a notice the licence requires is.

If the outside repository cannot be read at that commit, the result is NOT VERIFIABLE, never PASS.
