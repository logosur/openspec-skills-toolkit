"""The baton of a recycled session: where it is written and whether it is fit to hand over (session recycling, D8).

The registry stays the single home of the state; the baton holds only what exists in the conversation and nowhere else,
plus pointers. `baton_path` is a template of the piece `supervision` (the toolkit knows no vault: the machine's private
override sets it); empty means `<registry-dir>/BATON-<role>.md`. `lint` reports every structural problem and every sign
that the hand-over is stale or incomplete, one finding per line, so an apply can refuse it.
"""
import json
import os
import re
import sys
import time

from . import developer, lock as lock_mod, projects, recycle, settings, transcripts, util

SECTIONS = ("Developer's open orders", 'Next step', 'Read first', 'Verify on disk before trusting', 'Only here')
HEADER_KEYS = ('role', 'project', 'phase / round', 'registry', 'written')
ORDER_WINDOW_S = 6 * 3600
QUOTE_CHARS = 30
EXIT_REFUSED = 7


def registry_folder(lock):
    registry = lock.get('registry') or ''
    return os.path.dirname(registry) if registry.endswith('.md') else registry


def default_path(lock, role):
    return os.path.join(registry_folder(lock), f'BATON-{role}.md')


def baton_path(lock, role, warn=None):
    """The absolute path of the baton of `role` for the lock: the expanded template, else the registry folder default.

    A relative or non-string template is refused (`warn` receives the reason) and the default is used."""
    template = settings.RECYCLE['baton_path']
    if not isinstance(template, str) or not template.strip():
        return default_path(lock, role)
    path = os.path.expanduser(template.strip())
    for key, value in (('{project}', lock.get('project') or ''), ('{key}', lock.get('key') or ''), ('{role}', role)):
        path = path.replace(key, str(value))
    if '{' in path or '}' in path or not os.path.isabs(path):
        if warn:
            warn(f'baton_path {template!r} refused: it must be absolute and use only {{project}}, {{key}} and {{role}}')
        return default_path(lock, role)
    return path


def sections_of(text):
    """{section name: body} of the baton, in file order (a heading is `## <name>`)."""
    found, current = {}, None
    for line in text.splitlines():
        if line.startswith('## '):
            current = line[3:].strip()
            found[current] = []
        elif current is not None:
            found[current].append(line)
    return {name: '\n'.join(body).strip() for name, body in found.items()}


def header_of(text):
    """{key: value} of the `| key | value |` table before the first section."""
    head = {}
    for line in text.split('\n## ', 1)[0].splitlines():
        cells = [c.strip() for c in line.strip().strip('|').split('|')]
        if line.lstrip().startswith('|') and len(cells) >= 2 and cells[0] and set(cells[0]) - set('-: '):
            head[cells[0].lower()] = cells[1]
    return head


def _plain(text):
    return re.sub(r'\W+', ' ', util.fold_text(text or '')).strip()


def _is_none(body):
    return _plain(body) in ('none', 'ninguno', 'ninguna', 'n a', 'nada')


def lint(lock, role, sid, now=None, path=None):
    """[(finding code, detail)] of the baton of the session; empty when it is fit to hand over. Never raises."""
    now = time.time() if now is None else now
    c = settings.RECYCLE
    path = path or baton_path(lock, role)
    try:
        with open(path, encoding='utf-8') as fh:
            text = fh.read()
        written = os.path.getmtime(path)
        size = os.path.getsize(path)
    except OSError:
        return [('missing', path)]
    out = []
    if size > c['baton_max_bytes']:
        out.append(('too-big', f'{size}>{c["baton_max_bytes"]}'))
    sections = sections_of(text)
    for name in SECTIONS:
        if name not in sections:
            out.append(('missing-section', name))
        elif not sections[name] or re.fullmatch(r'(<!--.*?-->\s*)+', sections[name], re.S):
            out.append(('empty-section', name))
    head = header_of(text)
    project_cell = head.get('project', '')
    if lock.get('key') and lock['key'] not in project_cell:
        out.append(('header-mismatch', 'key'))
    if sid and sid not in project_cell:
        out.append(('header-mismatch', 'session'))
    phase_cell = head.get('phase / round', '')
    if _plain(phase_cell.split('/')[0]) != _plain(lock.get('phase') or ''):
        out.append(('header-mismatch', 'phase'))
    stamp = util.parse_ts(head.get('written', '').split('·')[0].strip())
    if stamp is not None:
        written = stamp
    registry = newest_registry(lock)
    if registry:
        rewritten = util.file_mtime(registry)
        if written < rewritten:
            out.append(('baton-older-than-registry', ''))
        if now - rewritten > c['baton_registry_max_age_min'] * 60:
            out.append(('registry-stale', f'{int((now - rewritten) // 60)}min>{c["baton_registry_max_age_min"]:g}min'))
    out.extend(in_flight_findings(lock, sid))
    out.extend(order_findings(sid, sections.get(SECTIONS[0], ''), now))
    return out


def newest_registry(lock):
    import glob
    folder = registry_folder(lock)
    files = sorted(glob.glob(os.path.join(glob.escape(folder), 'SUPERVISOR-*.md')), key=util.file_mtime) if folder else []
    return files[-1] if files else None


def in_flight_findings(lock, sid):
    """A live source of B6 (a shell child of the session's CLI, a subagent) while the registry has no in-flight row of it."""
    pid = recycle.cli_pid(sid)
    live = len(recycle.shell_children(pid, ('supervisor-lock wait',))) if pid else 0
    path = recycle_transcript(sid)
    if path and recycle.open_subagent(path):
        live += 1
    if not live:
        return []
    rows = [r for r in recycle.flight_rows(lock) if recycle.in_flight(r) and r['owner'] == sid]
    return [] if rows else [('in-flight-unlisted', str(live))]


def recycle_transcript(sid):
    record = recycle.titles.app_records([sid]).get(sid) or {}
    cli = record.get('cliSessionId')
    return transcripts.session_files(cli, record.get('cwd'))[0] if isinstance(cli, str) and cli else None


def order_findings(sid, section, now):
    """One finding per developer message of the last 6 h that the «open orders» section does not quote."""
    path = recycle_transcript(sid)
    if not path:
        return []
    quoted = _plain(section)
    out = []
    for ts, _, text in developer.developer_messages(path, now, max_age=ORDER_WINDOW_S):
        probe = _plain(text)[:QUOTE_CHARS]
        if probe and probe not in quoted:
            out.append(('unquoted-order', time.strftime('%H:%M', time.localtime(ts))))
    return out


def cmd_baton(args):
    """`baton --lint --session S [--json] [--dir D]`."""
    if not recycle.enabled():
        print('RECYCLE-OFF session recycling is off (recycle.enabled)', file=sys.stderr)
        return EXIT_REFUSED
    project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None), args.session)
    with lock_mod.Store() as store:
        lock = store.read(project['key'])
    if lock is None:
        print(f'NO LOCK {project["key"]}', file=sys.stderr)
        return EXIT_REFUSED
    role = recycle.role_of(lock, args.session)
    if role is None:
        print(f'NOT A SESSION OF {lock["key"]}: {args.session}', file=sys.stderr)
        return EXIT_REFUSED
    findings = lint(lock, role, args.session)
    if args.json:
        print(json.dumps({'session': args.session, 'role': role, 'path': baton_path(lock, role), 'ok': not findings,
                          'findings': [{'code': code, 'detail': detail} for code, detail in findings]}, indent=2))
    elif findings:
        for code, detail in findings:
            print(f'BATON {code} {detail}'.rstrip())
    else:
        print('BATON-OK')
    return 1 if findings else 0
