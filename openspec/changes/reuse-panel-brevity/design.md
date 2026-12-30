# Design — reuse-panel-brevity

## Reuse

Reuse: none, the change is wording in skills and rules plus a test that reads files.

## Decisions

1. **One contract, short pointers.** The rules live only in `docs/openspec/reuse.md`; each skill has one line that names it.
   Repeating them in nine skills and two trees would drift, and the validator only compares names, not meaning.
2. **One question decides the classification:** would a thousand other projects need the same without this product's name
   and rules? A mixed piece is split, with the chosen values on the domain side. Blind readers agreed with this wording.
3. **Fixed search order:** repository and what it installs, platform with its official components, library, projects. A
   library is not "reuse of another repository": its row in the table is enough.
4. **Proportion inside the contract,** not in each skill: no record for a text, style or configured value; one line when no
   common piece has to be searched; no search for a few lines of simple code.
5. **The gate is a gap.** The missing search is a FACT row in `GAPS.md`, which `repasa-spec` and `run-spec` already refuse to
   pass. No new gate file or script.
6. **Panel of three or five, only for this case.** Odd, so no ties by number. Unanimity is every member, whatever the size.
   Projects are voted one by one, because several can be combined.
7. **Brevity is an always-loaded rule** because the skill about messages loads only on demand. It is under 500 characters to
   stay inside the 9000-character budget of the default installation.

## Risks

- Classification is a judgement. The review of the spec by another reader is the control; there is no automatic one.
- The behaviour of a model that reads these texts cannot be proven by a unit test. The trials in `VERIFY.md` are samples.
