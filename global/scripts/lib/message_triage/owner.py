"""What he last chose for the switch, kept apart from the configuration (MT25).

A session can reach the configuration with a program that no hook reads, so the choice is recorded here too and every
run of the hook compares the two. Where they differ and he did not order it, what he chose applies, the difference is
logged, and he (a desktop notice) and the supervisor of the project (a line at its next message) are told once. A
process of the same user can still forge both files: what is stopped here is the easy way, and what is detected, the
rest."""
import contextlib
import glob
import json
import os
import subprocess

from . import config, prompts, store

TOLD = 'told.json'


def path():
    return os.path.expanduser('~/.claude/state/message-triage-switch.json')


def read():
    """The record, None with none. One that cannot be read counts as «on, holding»: the way out is his order."""
    if not os.path.lexists(path()):
        return None
    data = store.read_json(path())
    if isinstance(data, dict) and isinstance(data.get('enabled'), bool) and data.get('mode') in config.MODES:
        return data
    return {'enabled': True, 'mode': 'act', 'acting': True, 'damaged': True}


def write(record):
    os.makedirs(os.path.dirname(path()), exist_ok=True)
    store.write_json(path(), record)


def _of(cfg, record):
    """The record with what the configuration makes the piece do now."""
    record.update(acting=config.effective_mode(cfg) == 'act', models=cfg['models'],
                  fingerprint=prompts.fingerprint(cfg['models']), reopened=False)
    return record


def chosen(key, value):
    """He switched it: `key` is 'enabled' or 'mode'. Returns both as they are from now on."""
    cfg, record = config.load(), read()
    if record is None or record.get('damaged'):
        record = {'enabled': cfg['enabled'], 'mode': cfg['mode']}
    record[key] = value
    record.pop('told', None)
    write(_of(dict(cfg, mode=record['mode']), record))
    return {'enabled': record['enabled'], 'mode': record['mode']}


def reopen():
    """He ordered a change of its settings: other models are then his, not a difference."""
    record = read()
    if record and not record.get('damaged'):
        write(dict(record, reopened=True))


def measure_taken_back():
    record = read()
    if record and not record.get('damaged'):
        write(dict(record, acting=False))


def applied(cfg):
    """(the configuration that applies, what differs from what he chose)."""
    record = read()
    if record is None:
        if cfg['enabled']:
            write(_of(cfg, {'enabled': True, 'mode': cfg['mode']}))     # the first run: this is his starting choice
        return cfg, {}
    out, differs = dict(cfg), {'damaged': True} if record.get('damaged') else {}
    for key in ('enabled', 'mode') if record['enabled'] else ('enabled',):
        if cfg[key] != record[key]:
            out[key] = differs[key] = record[key]
    if out['enabled'] and out['mode'] == 'act':
        _keep_acting(cfg, out, record, differs)
    if not differs:
        _forget_told()
    return out, differs


def _forget_told():
    with contextlib.suppress(OSError):
        os.remove(os.path.join(store.root(), TOLD))
    record = read()
    if record and 'told' in record:
        record.pop('told')
        write(record)


def _keep_acting(cfg, out, record, differs):
    """Holding is part of the switch: when what made it hold is gone and nothing says he did it, it holds on."""
    acts = config.effective_mode(out) == 'act'
    if record.get('damaged'):
        if not acts:
            out['forced'] = differs['acting'] = True
        return
    if acts:
        if not record.get('acting') or record.get('models') != out['models']:
            write(_of(out, record))
        return
    if not record.get('acting'):
        return
    models = record.get('models') or cfg['models']
    new_texts = record.get('fingerprint') != prompts.fingerprint(models)        # another version of the toolkit
    if new_texts or (record.get('reopened') and cfg['models'] != models):
        write(dict(record, acting=False))
        return
    out.update(forced=True, models=models)
    differs['acting'] = True


def _owns(sid, cwd):
    """True for the session that holds the supervision of the project `cwd` is in."""
    from supervisor import census, lock
    found = lock.lock_containing(cwd, lock.all_lock_files())
    owner = (found or {}).get('session_id')
    return bool(owner) and (sid == owner or sid in census.session_aliases(owner))


def _notice(text):
    """A desktop notice that nothing waits for: a command of notices that hangs delays no message."""
    with contextlib.suppress(Exception):
        from supervisor import providers
        argv = providers.notify_argv('message-triage', text)
        if argv:
            subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             start_new_session=True)


def tell(differs, payload):
    """Log it and tell him once; the line for the supervisor, once, at a message of its own session. What was told is
    kept in the record of his choice, so that no other file written beforehand swallows the notice."""
    record = read()
    kept = record if record and not record.get('damaged') else None
    where = os.path.join(store.folder(), TOLD)
    told = kept.get('told') if kept else store.read_json(where)
    signature = json.dumps(differs, sort_keys=True)
    text = ('message-triage: su configuración no es la que él dejó con el interruptor. Vale lo que él dejó. Si el cambio '
            'es suyo, se hace con `message-triage off|on|mode`.')
    if not isinstance(told, dict) or told.get('signature') != signature:
        told = {'signature': signature, 'supervisor': False}
        store.event('switch differs', keys=sorted(differs))
        _notice(text)
    line = ''
    if payload.get('hook_event_name') == 'UserPromptSubmit' and not told.get('supervisor'):
        with contextlib.suppress(Exception):
            if _owns(payload.get('session_id'), payload.get('cwd')):
                line, told['supervisor'] = text, True
    if kept:
        write(dict(kept, told=told))
    else:
        store.write_json(where, told)
    return line


def damaged_line(payload):
    """The line about the damaged records found since the supervisor of their project last spoke, once, at a message of
    its own session; '' for anybody else."""
    waiting = glob.glob(os.path.join(glob.escape(store.root()), 'untold', '*.json'))
    if not waiting or not _owns(payload.get('session_id'), payload.get('cwd')):
        return ''
    from supervisor import lock
    locks = lock.all_lock_files()
    mine = (lock.lock_containing(payload.get('cwd'), locks) or {}).get('session_id')
    named = []
    for path in sorted(waiting):
        one = store.read_json(path)
        one = one if isinstance(one, dict) else {}
        theirs = lock.lock_containing(one.get('cwd'), locks) if one.get('cwd') else None
        if theirs and theirs.get('session_id') != mine:
            continue
        named.append(str(one.get('what') or os.path.basename(path)[:-5]))
        with contextlib.suppress(OSError):
            os.remove(path)
    if not named:
        return ''
    return (f'message-triage: había un registro dañado y se apartó ({", ".join(named)}). Las órdenes que tenía '
            'pendientes ya no se retienen: míralas en su conversación.')
