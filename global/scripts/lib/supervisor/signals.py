"""Job: name the signals the supervision code can print."""

# After the final batch the supervisor keeps its lock and waits on guard, so a project is never left unsupervised.
# Only what needs it wakes it: a turn ending or a status flip in one of a dozen sessions the developer drives would wake
# it hundreds of times a day.
GUARD_EVENTS = ('NEW', 'GONE', 'AWAITING', 'CRASH', 'HUNG', 'MODE', 'WAITING', 'MODELSTALL', 'HANDOFF', 'IDLE',
                'CLOSABLE', 'CUT', 'APIERR', 'SUBAGENT_SILENT', 'WAITLOOP', 'TASKREVIEW', 'REVIEWLATE', 'NOWAKE', 'REF', 'CLOUD', 'QUEUED', 'QUEUESTALL', 'SLOTHELD', 'BACKLOG', 'ASKDUE',
                'ANSWERED', 'FALLBACK', 'FALLBACK_RUN', 'FALLBACK_END', 'ACTIONS', 'RCOFF', 'RECYCLE', 'RECYCLE-EXPIRED',
                'RECYCLE-ROLE', 'REPORTDUE', 'DEADWAIT', 'HOLD-UNSHOWN', 'WATCHFAIL')

# Who decides each signal that `wait` can print: the detector of each, one only. A detector with no signal only asks
# something that others need.
DETECTORS = {
    'pause': ('RESUMED',), 'fallback': ('FALLBACK', 'FALLBACK_RUN', 'FALLBACK_END'), 'skill': ('SKILL_CHANGED',),
    'usage': ('USAGE',), 'rearm': ('WATCHER_REARM',), 'reports_session': (), 'census': (), 'transcript': (), 'beat': (), 'standing': (),
    'cuts': ('CUT', 'APIERR'), 'changes': ('NEW', 'GONE', 'STATUS', 'TURN', 'AWAITING', 'CRASH'), 'hung': ('HUNG',),
    'mode': ('MODE',), 'waiting': ('WAITING',), 'modelstall': ('MODELSTALL',), 'handback': ('HANDOFF',),
    'idle': ('IDLE',), 'nowake': ('NOWAKE',), 'helpers': ('SUBAGENT_SILENT',), 'closable': ('CLOSABLE',),
    'allidle': ('ALLIDLE',), 'cloud': ('CLOUD',), 'backlog': ('BACKLOG',), 'askdue': ('ASKDUE',),
    'unshown': ('HOLD-UNSHOWN',), 'actions': ('ACTIONS',), 'rc': ('RCOFF',),
    'recycle': ('RECYCLE', 'RECYCLE-EXPIRED', 'RECYCLE-ROLE'), 'reportdue': ('REPORTDUE',), 'waits': ('DEADWAIT',),
    'reviews': ('TASKREVIEW', 'REVIEWLATE'), 'stalls': ('WAITLOOP',),
    'machine_queue': ('QUEUED', 'QUEUESTALL', 'SLOTHELD'), 'refs': ('REF',), 'answered': ('ANSWERED',),
    'registry': ('REGISTRY_BIG',), 'clock': ('TIMEOUT',), 'runner': ('WATCHFAIL',),
}

# The first words of the other commands: `titles`, `beat` and the skill check.
OTHER_SIGNALS = ('RENAME', 'PENDING', 'DETACH', 'REPORTLINT', 'REPORTCMD', 'REPORTFULL', 'REPORTARCHIVE',
                 'REPORTUNSEEN', 'SIN', 'PICKUP-FAILED')

# `skill-lint` compares this list with the first column of the signal table of `reference/vigilancia.md` both ways, so a
# signal cannot be emitted without a documented remedy nor documented without code that emits it.
SIGNALS = tuple(signal for names in DETECTORS.values() for signal in names) + OTHER_SIGNALS
