## MODIFIED Requirements

### Requirement: Deny texts name both early paths
The deny texts of the ask gate that say what goes to the questions session before the final batch SHALL name the radical
course, the partial batch of blocking-due questions (`ask-queue list --due`) and the expensive resumes, and SHALL point to
the rule that defines when he is interrupted.

#### Scenario: Owner deny text
- **WHEN** the ask gate denies a question to the lock owner
- **THEN** the text names the three early paths and the rule, in one line

### Requirement: Skill and rules describe the same model
The supervision skill, the three supervision rules and the decision panel skill SHALL name the final batch and, before it,
only a unanimous radical course, the partial batch of blocking-due questions and the expensive resumes. Only
`desatencion-sin-preguntas.md` SHALL define when each applies; the others SHALL point to it.

#### Scenario: Reading any of them
- **WHEN** a session reads the supervision skill core, `f5-decisiones.md`, any of the three rules or the panel skill
- **THEN** each names the final batch and the same three early paths, and none says that fewer go before the end
