# READY-TO-APPLY — places-from-memory

Verdict: **READY TO APPLY**

- **Date:** 2027-01-01
- **Contract:** `openspec validate places-from-memory --strict` is valid; 3 requirements (PM1 to PM3), each scenario with a test that can fail.
- **Review:** independent, by someone who did not write the spec: 22 findings, all settled (`GAPS.md`, 0 pending).
- **Choices:** voted by a panel of three. One is left to a measurement, with its limits written before it runs: how many threads for each place, and whether
  a brake is needed (D2, task 5.1).
- **Order:** the load test (5.1) needs only the program there is, so it runs first; then tasks 1 to 4, each with its test; then the rest of 5.
- **Limits of the proof:** the hour on the machine (5.4) and its figures (5.5) need the installation.
