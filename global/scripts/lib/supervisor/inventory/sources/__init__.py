"""What a source reports, and which sources there are.

A source has `NAME`, `find(ctx)`, which lists cheaply what exists, and `measure(ref, ctx)`, which looks at one thing and
returns a `Thing`. It reports facts and no judgement, and knows neither another source nor the rules. A new type is one
file and one line in `sources()`."""
from dataclasses import dataclass, field


@dataclass
class Thing:
    id: str
    kind: str                       # session | supervisor
    state: str                      # turn | rest | dialog | approval | dead | limit | vacant
    label: str = ''
    folder: str = ''
    project: str = ''
    parent: str = None
    launcher: str = None
    started: float = None           # of the open turn
    step_at: float = None
    product_at: float = None
    marks: dict = field(default_factory=dict)    # other facts: alive, watcher, paused, ended_at, pending_since, repeats…
    waits: list = field(default_factory=list)    # of the closed list: limit, running, queue, helper, row
    end: str = None
    error: str = None               # why it could not be looked at
    evidence: dict = field(default_factory=dict)


@dataclass
class Context:
    """One pass: every source sees the same moment and the same processes."""
    now: float
    snap: object = None
    machine: object = None          # the processes and the queue of heavy work, read once and only when needed


def sources():
    from . import sessions
    return (sessions,)
