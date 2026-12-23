"""The app's deaths as `app-relaunch` records them, read for the supervisors' words (design D9). Read only.

`app-relaunch` keeps `deaths` in its state file ({at, cause, unit, back_at, back_by, …}); this module reads that file
and turns a death into one plain sentence, the same wherever it is shown (the revival text, the watchdog's notice of a
dead supervisor, the status reports): no unit name, no path, no code. Without `app-relaunch`, or with its state
unreadable, every function answers «nothing» and the callers print exactly what they printed before.

`closures` also answers for the resume approval (change resume-cost-after-restart): when the app closed and came back,
the quick restarts `app-relaunch` never sees included, told by the start of the app that runs now.
"""
import importlib.machinery
import importlib.util
import json
import os
import time

from . import waits

RECENT_S = 3600      # a death this young is still the likeliest reason a supervisor has no process


def state_path():
    home = os.environ.get('APP_RELAUNCH_HOME') or os.path.expanduser('~/.claude/state/app-relaunch')
    return os.path.join(os.path.expanduser(home), 'state.json')


def deaths():
    """The recorded deaths, oldest first, each a dict with a numeric `at`. [] when there is no record or it is unreadable."""
    try:
        with open(state_path(), encoding='utf-8') as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return []
    found = data.get('deaths') if isinstance(data, dict) else None
    return sorted((d for d in found or [] if isinstance(d, dict) and isinstance(d.get('at'), (int, float))
                   and not isinstance(d.get('at'), bool)), key=lambda d: d['at'])


def recent_oomd(now=None, max_age_s=RECENT_S):
    """The newest death caused by the out-of-memory killer that happened less than `max_age_s` ago, or None."""
    now = time.time() if now is None else now
    for death in reversed(deaths()):
        if death.get('cause') == 'oomd' and 0 <= now - death['at'] < max_age_s:
            return death
    return None


def between(start, end):
    """The deaths with `start <= at <= end`, oldest first."""
    return [d for d in deaths() if start <= d['at'] <= end]


def app_started_at():
    """Epoch of the start of the app's main process that runs now, found the way `app-relaunch` finds it (its process
    name, its process table), or None: no app, or nothing that can be read."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))), 'app-relaunch')
    try:
        loader = importlib.machinery.SourceFileLoader('app_relaunch_for_supervisor', path)
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(module)
        root = module.proc_root()
        pids = module.app_pids(root, module.config()['process_name'])
        procs = waits.Snapshot(root).procs if pids else {}
    except Exception:
        return None
    return min((procs[pid]['start'] for pid in pids or () if pid in procs), default=None)


def closures(now):
    """[(closed, back)] of the times the app closed and came back before `now`, oldest first: the recorded deaths that
    have an end, and the start of the app that runs now (a restart nobody recorded has only that instant)."""
    out = [(death['at'], death['back_at']) for death in deaths()
           if isinstance(death.get('back_at'), (int, float)) and not isinstance(death['back_at'], bool)]
    started = app_started_at()
    if started is not None:
        out.append((started, started))
    return sorted((closed, back) for closed, back in out if closed <= back <= now)


def clock(epoch, tz=None):
    """HH:MM of an epoch, in `tz` when given, else the local time."""
    if tz is not None:
        from datetime import datetime
        return datetime.fromtimestamp(epoch, tz).strftime('%H:%M')
    return time.strftime('%H:%M', time.localtime(epoch))


def facts(death, tz=None):
    """A death as the plain values a sentence needs: {'at', 'back', 'cause', 'by'} (times as HH:MM, `back` None while the
    app is not back)."""
    back = death.get('back_at')
    return {'at': clock(death['at'], tz), 'back': clock(back, tz) if isinstance(back, (int, float)) else None,
            'cause': 'oomd' if death.get('cause') == 'oomd' else 'unknown',
            'by': death.get('back_by') if death.get('back_by') in ('relaunch', 'other') else None}


def sentence(fact):
    """One plain sentence about a death (`facts` output): why it closed and, when known, when it came back."""
    why = 'por falta de memoria' if fact['cause'] == 'oomd' else '(no se sabe por qué)'
    head = f'La app se cerró {why} a las {fact["at"]}'
    if not fact.get('back'):
        return head + ('; se vuelve a abrir sola' if fact['cause'] == 'oomd' else '') + ' y las sesiones tardan en volver.'
    verb = 'se relanzó' if fact.get('by') == 'relaunch' else 'volvió a abrirse'
    return head + f' y {verb} a las {fact["back"]}; las sesiones vuelven poco a poco.'
