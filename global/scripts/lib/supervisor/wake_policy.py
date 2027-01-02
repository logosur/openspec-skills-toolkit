"""Pure wake and stop decisions. Audit findings remain visible even when a wake is unnecessary."""


def actionable(finding):
    if finding.kind == 'NOMISSION' and finding.subject == 'callers':
        return False  # counts belong to the report
    if finding.kind == 'ORDER' and finding.facts[-1:] == ('deferred',):
        return False  # expired hours have a separate 'aside' finding
    return True


def holds(finding, hold_marker):
    if not actionable(finding) or finding.subject in ('pace unknown', 'callers unreadable'):
        return False
    return finding.kind != 'BUDGET' or hold_marker in finding.facts
