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


def _measured(source, ref, ctx):
    try:
        return source.measure(ref, ctx)
    except Exception as exc:       # one that breaks is said; the others are still looked at
        return sources.Thing(id=f"session:{ref['id']}", kind='supervisor' if ref['lock'] else 'session', state='rest',
                             project=ref['project'], error=f'{type(exc).__name__}: {exc}')


def look(project=None, supervisors_only=False, brief=False):
    """(things, {id: Verdict}, problems, [what was not read], seconds). OSError when the machine cannot be read.

    With `brief` what costs is looked at only for the rows that are in alarm without it, and then judged again."""
    ctx = sources.context()
    ctx.brief = brief
    began = time.monotonic()
    things, looked, unread = [], [], []
    for source in sources.sources():
        try:
            refs = source.find(ctx, supervisors_only=supervisors_only)
        except Exception as exc:
            raise OSError(f'the {source.NAME} could not be listed: {type(exc).__name__}: {exc}')
        for ref in refs:
            if project and ref['project'] != project or supervisors_only and not ref['lock']:
                continue
            things.append(_measured(source, ref, ctx))
            looked.append((source, ref))
    verdicts, problems = rules.judge(things, ctx.now, config())
    if brief:
        ctx.brief = False
        things = [_measured(*one, ctx) if verdicts[thing.id].reason else thing for thing, one in zip(things, looked)]
        verdicts, problems = rules.judge(things, ctx.now, config())
    unread.extend(f'{t.id}: {t.error}' for t in things if t.error)
    return things, verdicts, problems, unread, time.monotonic() - began
