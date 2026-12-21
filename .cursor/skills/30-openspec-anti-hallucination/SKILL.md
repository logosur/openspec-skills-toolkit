---
name: 30-openspec-anti-hallucination
description: "Check technical claims against sources. Use when spec names, routes, statuses or contracts are uncertain."
---

The assistant must not invent:

- class names
- services
- endpoints
- database tables
- statuses
- webhook labels
- response codes
- configuration keys
- test names
- log fields

Before using any of those elements, it must verify them in:

1. source code
2. configuration
3. existing tests
4. existing documentation
5. logs provided by the user

If the assistant cannot verify something, it must label it as:

NOT VERIFIABLE

The assistant must distinguish between:

- FACT: directly supported by evidence
- INFERENCE: likely but not directly proven
- HYPOTHESIS: possible explanation
- UNKNOWN: not enough evidence
