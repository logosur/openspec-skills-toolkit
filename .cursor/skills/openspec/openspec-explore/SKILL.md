---
name: openspec-explore
description: "Explore options without implementation. Use when asked to investigate an idea in OpenSpec explore mode."
license: MIT
compatibility: Requires openspec CLI.
metadata:
  author: openspec
  version: "1.0"
  generatedBy: "1.3.1"
---

# Explore without implementing

Investigate the user's actual question. No product edits or feature implementation. If implementation is requested, leave explore mode and establish the change proposal first.

- For an OpenSpec project, use `openspec list --json` once if active changes matter. Read relevant proposal, design, spec or tasks sections only when the question depends on them.
- Inspect the smallest code path that resolves the uncertainty. Distinguish observed behavior, hypotheses and missing evidence. Follow promising leads, compare credible options and identify trade-offs. Use diagrams when helpful.
- Discuss discoveries as they arise. Ask only for decisions that cannot be inferred. Capture decisions in OpenSpec artifacts only if requested. Never create a change just to explore.
- No fixed report or mandatory next phase. If useful, close with the current conclusion, unresolved risks and the smallest discriminating check.
