"""Job: name the signals the supervision code can print."""

# After the final batch the supervisor keeps its lock and waits on guard, so a project is never left unsupervised.
# Only what needs it wakes it: a turn ending or a status flip in one of a dozen sessions the developer drives would wake
# it hundreds of times a day.
GUARD_EVENTS = ('NEW', 'GONE', 'AWAITING', 'CRASH', 'HUNG', 'MODE', 'WAITING', 'MODELSTALL', 'HANDOFF', 'IDLE',
                'CLOSABLE', 'CUT', 'APIERR', 'SUBAGENT_SILENT', 'WAITLOOP', 'TASKREVIEW', 'REVIEWLATE', 'NOWAKE', 'REF', 'CLOUD', 'QUEUED', 'QUEUESTALL', 'SLOTHELD', 'BACKLOG', 'ASKDUE',
                'ANSWERED', 'FALLBACK', 'FALLBACK_RUN', 'FALLBACK_END', 'ACTIONS', 'RCOFF', 'RECYCLE', 'RECYCLE-EXPIRED',
                'RECYCLE-ROLE', 'REPORTDUE', 'DEADWAIT', 'HOLD-UNSHOWN')

# Every first word the supervision code can print as a signal: the guard events, the ones that never wake a guard, and the
# ones of `titles`, `beat` and the skill check. `skill-lint` compares this list with the first column of the signal table
# of `reference/vigilancia.md` both ways, so a signal cannot be emitted without a documented remedy nor documented
# without code that emits it.
SIGNALS = GUARD_EVENTS + ('TURN', 'STATUS', 'ALLIDLE', 'USAGE', 'RESUMED', 'TIMEOUT', 'SKILL_CHANGED', 'WATCHER_REARM',
                          'RENAME', 'PENDING', 'DETACH', 'REPORTLINT', 'REPORTCMD', 'REPORTFULL', 'REPORTARCHIVE',
                          'REPORTUNSEEN', 'SIN', 'PICKUP-FAILED')
