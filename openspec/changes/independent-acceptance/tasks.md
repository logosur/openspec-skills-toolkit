# Tasks — independent-acceptance

> **Stopped here on 2026-12-30, not ready.** Nothing of the 21 findings of `GAPS.md` is written yet. Next step, in this order:
> G-01 first: a failure of something ordered that a command repeats is never outvoted; the vote only says whether the order
> asks for it. Then: work that stops without a commit is a claim to check, with a digest of its state so that the same stop is
> not reviewed twice; the acceptor never repairs what it judges; each changed file answers to a clause; the expected value of
> a case comes from outside the product, or it is not proven; a file that exists and a run of zero tests prove nothing; the
> reviewers are tried with known cases, good ones included. The acceptor uses the cut of `order-ledger` (OL2), and writes the
> sentences of `results`. Then the other findings, the table of answers and the review.

## 1. Red tests
- [ ] 1.1 Independence, cases, items, critics, change of acceptor, his words (IA1 to IA3, IA5, IA6, IA10)
- [ ] 1.2 Commit, where work closes, small fix, exemption, chain (IA4, IA7 to IA9, IA11, IA12)

- [ ] 1.4 Results without a commit, the check that asks for itself, a new set of three (IA7, IA14, IA6)
- [ ] 1.3 Blind cases of the critics, the discussion, what was tried (IA5, IA12, IA13)

## 2. Control
- [ ] 2.0 After the ledger (`order-ledger`), that names this interface (D21)
- [ ] 2.1 Library and command
- [ ] 2.2 `integrate`, hook, archive, release, beat
- [ ] 2.3 Configuration, contract, module, override keys, behaviour registry

## 3. Texts
- [ ] 3.1 run-spec, finaliza-spec, archive, multiagente, harness-spec, in both trees
- [ ] 3.2 Chain, acceptor and critics in the supervision references

## 4. Proof
- [ ] 4.1 Focused tests, validator, privacy, behaviours
- [ ] 4.2 These changes through their own gate, with other agents
- [ ] 4.3 Five deliveries with a planted fault, made by somebody else, offered to real acceptors
- [ ] 4.4 [prod-verify] A branch refused and then integrated in a real supervised session
