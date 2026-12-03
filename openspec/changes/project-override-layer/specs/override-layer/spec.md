## ADDED Requirements

### Requirement: What is true of one project does not belong to the machine override

The machine override SHALL remain the place for what is true of the machine and of its owner. What is true of one
project SHALL be declarable by that project (capability `project-override`). The config keys that select single
projects SHALL keep working, for repositories the owner cannot write to, and the documentation SHALL say so and point
at `project-override machine`.

#### Scenario: A machine entry and a project file agree

- **GIVEN** a project named in the machine's `excluded_projects` and declaring the same in its own file
- **WHEN** the machine entry is removed
- **THEN** the piece decides the same as before
