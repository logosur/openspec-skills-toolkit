"""One look at the machine: find, measure, judge. It reads and changes nothing.

The pass that remembers what it saw, limits its own time and warns is another part of the change."""
import contextlib
import io
import os
import time

from .. import projects, settings
from . import rules, sources


def config():
    value = settings.CONFIG.get('inventory')
    return value if isinstance(value, dict) else {}


def checkout_of(path):
    """The main checkout of a project, so that any of its worktrees names it."""
    try:
        with contextlib.redirect_stderr(io.StringIO()):
            return projects.resolve(path)['checkout']
    except SystemExit:
        return os.path.realpath(path)


def look(project=None, supervisors_only=False):
    """(things, {id: Verdict}, problems, [what was not read], seconds). OSError when the machine cannot be read."""
    ctx = sources.context()
    began = time.monotonic()
    things, unread = [], []
    for source in sources.sources():
        try:
            refs = source.find(ctx)
        except Exception as exc:
            raise OSError(f'the {source.NAME} could not be listed: {type(exc).__name__}: {exc}')
        for ref in refs:
            if project and ref['project'] != project or supervisors_only and not ref['lock']:
                continue
            try:
                things.append(source.measure(ref, ctx))
            except Exception as exc:       # one that breaks is said; the others are still looked at
                kind = 'supervisor' if ref['lock'] else 'session'
                broken = sources.Thing(id=f"session:{ref['id']}", kind=kind, state='rest', project=ref['project'],
                                       marks={'standby': False}, error=f'{type(exc).__name__}: {exc}')
                things.append(broken)
    verdicts, problems = rules.judge(things, ctx.now, config())
    unread.extend(f'{t.id}: {t.error}' for t in things if t.error)
    return things, verdicts, problems, unread, time.monotonic() - began
