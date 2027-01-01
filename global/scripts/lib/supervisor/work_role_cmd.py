"""`supervisor-lock role` and `supervisor-lock steps`, and what the listings say of the role of each session (work_role)."""
import copy
import json
import os
import re
import sys
import time
import types

from . import census, child_skills, human_turns, kinds, lock as lock_mod, projects, settings, transcripts, util, work_role, work_steps
from developer_presence import ordered_here   # scripts/lib: settings puts it on the path

EXIT_REFUSED = 3
READERS = types.SimpleNamespace(session_files=transcripts.session_files,
                                last_proven_human_input=human_turns.last_proven_human_input)
MIN_QUOTE = 3           # words: a shorter quote counts only when it is all he wrote
SAYS_SUPPORT = {'apoyo', 'soporte', 'support'}      # words of his that name the role
NAMES = {work_role.FEATURE: 'feature', work_role.SUPPORT: 'apoyo'}


class Refused(Exception):
    pass


def _target(session):
    """(Session, its folder) of an app id or a CLI id."""
    cli = session
    if session.startswith('local_'):
        cli = next((one for one in census.session_aliases(session) if not one.startswith('local_')), None)
        if cli is None:
            raise Refused(f'no encuentro la sesión {session}')
    folder = child_skills._row(cli, None)['cwd']
    found = work_role.Session(cli, folder)
    if session.startswith('local_') and found.app != session:
        raise Refused(f'no encuentro la sesión {session}')
    return found, folder


def _caller():
    session = os.environ.get('CLAUDE_CODE_SESSION_ID', '').strip()
    return work_role.Session(session, os.getcwd()) if session else None


def _check_slug(slug, place):
    tree = work_role.holding(place, slug)
    if not tree:
        raise Refused(f'no hay ningún cambio «{slug}» en openspec/changes/ de este proyecto. Prepáralo antes con '
                      f'prepara-tarea, o declara la feature sin --slug')
    if work_steps.finished(tree, slug):
        raise Refused(f'el cambio «{slug}» ya está terminado y no cubre trabajo nuevo. Nombra el cambio de este trabajo, o '
                      f'declara la feature sin --slug y prepáralo')


def _signal_text(standing):
    one = standing.forced
    return f'la rama {one["value"]}' if one['kind'] == 'branch' else f'el cambio nuevo {os.path.basename(one["value"])}'


def _by_itself(rec, place, order):
    """Refuse the support a session gives itself while it is a feature or the disk says so."""
    standing = work_role.judge(copy.deepcopy(rec), place) if place else None
    said = f' ({_signal_text(standing)})' if standing and standing.forced else ''
    if work_role.role_of(rec, place and place.tree) == work_role.FEATURE or said:
        raise Refused(f'el trabajo de esta sesión es una feature{said} y ella sola no puede quitarse los pasos. Puede '
                      f'pasarla a apoyo la supervisora del proyecto, con `supervisor-lock role support --session '
                      f'{order} --why "<motivo>"`, o el desarrollador si lo escribe en esta sesión, con --order "<sus palabras>"')


def _words(text):
    return re.findall(r'\w+', util.fold_text(text))


def _wrote(order, caller):
    """True when the words given as his are, one after another, in something he typed in the calling session a moment ago.
    Case, accents, spaces and punctuation do not count."""
    path, quote = transcripts.session_files(caller.cli, os.getcwd())[0], _words(order)
    if not path or not quote:
        return False
    try:
        texts = human_turns.typed_since(path, time.time() - settings.PRESENCE_MIN * 60)
    except (OSError, TimeoutError):
        return False
    return any(quote == said or len(quote) >= MIN_QUOTE and f' {" ".join(quote)} ' in f' {" ".join(said)} '
               for said in map(_words, texts))


def _declare(args, caller):
    role, why, order = args.role, ' '.join((args.why or '').split()), ' '.join((args.order or '').split())
    if role == work_role.SUPPORT and args.slug:
        util.die('--slug goes with feature', 2)
    if role == work_role.SUPPORT and not why and not order:
        util.die('--why is required: the concrete reason why this work is not a feature', 2)
    target, folder = _target(args.session) if args.session else (caller, os.getcwd())
    own = target.cli == caller.cli
    if target.outside:
        raise Refused('esa sesión no necesita papel: es una supervisora, una sesión auxiliar o una ejecución sin conversación')
    rec = work_role.read(*target.ids) or {}
    place = work_role.home_place(rec, target.locks, folder)
    if order:
        here, reason = ordered_here(READERS, settings.PRESENCE_MIN)
        if not here:
            raise Refused(f'{reason}. Con --order solo vale lo que el desarrollador haya escrito en la sesión que ejecuta '
                          f'la orden en los últimos {settings.PRESENCE_MIN:g} min')
        if role == work_role.SUPPORT and not SAYS_SUPPORT & set(_words(order)):
            raise Refused('esas palabras no nombran el papel. Para pasar a apoyo, la cita del desarrollador tiene que decir '
                          'apoyo, soporte o support')
        if not _wrote(order, caller):
            raise Refused(f'esas palabras no aparecen en lo que el desarrollador ha escrito en esta sesión en los últimos '
                          f'{settings.PRESENCE_MIN:g} min. --order lleva una cita literal suya sobre este papel, de '
                          f'{MIN_QUOTE} palabras seguidas o más, o su mensaje entero si es más corto')
        by, by_id = 'developer', None
    elif own:
        by, by_id = 'self', None
    else:
        by_id = place and work_role.speaks_for(caller.ids, place, target.locks)
        if by_id is None:
            raise Refused('el papel de otra sesión solo lo cambia la supervisora de su proyecto')
        by = 'supervisor'
    if role == work_role.SUPPORT and by == 'self':
        _by_itself(rec, place, target.app or target.cli)
    if args.slug:
        _check_slug(args.slug, place)

    def run(rec):
        if role == work_role.FEATURE:
            work_role.set_role(rec, role, by, why or order, by_id=by_id, slug=args.slug)
            work_role.go_to_change(rec, place, target.locks)
        elif by == 'self':
            work_role.set_role(rec, role, by, why, under=rec.get('under'))   # who gave it is still who answers for it
        else:
            work_role.grant_support(rec, by, order or why, by_id=by_id, place=place)
    new = work_role.change(target.ids, run)
    util.hook_log('hook.log', f'work-role {target.app or target.cli} {role} by {by} {by_id or ""} '
                              f'slug={new.get("slug") or "-"}: {new.get("why", "")[:200]}')
    return target, place, new


def _describe(session, place, rec):
    seen = work_role.view(rec, place)
    data = {'session': session.app or session.cli, 'role': seen.role, 'by': rec.get('by'), 'by_id': rec.get('by_id'),
            'why': rec.get('why'), 'at': rec.get('at'), 'awaiting': seen.pending, 'slug': seen.slug, 'state': seen.state,
            'touched': len(rec.get('touched', ())), 'denied': rec.get('denied', 0), 'released': rec.get('released', []),
            'outside': session.outside, 'steps': []}
    if seen.role == work_role.FEATURE and seen.state != 'nosteps':
        started = child_skills.loaded(session.cli)
        data['steps'] = [{**step, 'started_here': step['name'] in started} for step in seen.steps]
    return data


def _role_line(data):
    if data['role'] is None:
        return ('papel: no le hace falta (supervisora, sesión auxiliar o ejecución sin conversación)' if data['outside'] else
                'papel: sin declarar. Decláralo con `supervisor-lock role support --why "<motivo>"` o '
                '`supervisor-lock role feature [--slug <cambio>]`; en caso de duda, feature')
    who = f'{data["by"]}{" " + data["by_id"] if data["by_id"] else ""}'
    line = f'papel: {NAMES[data["role"]]} | dado por: {who} | motivo: {data["why"] or "-"} | desde: {data["at"]}'
    if data['role'] == work_role.FEATURE:
        line += f' | cambio: {data["slug"] or "ninguno todavía"}'
    else:
        line += f' | ficheros del producto: {data["touched"]}'
    return line + (' | por confirmar: ha llegado trabajo nuevo, decláralo otra vez antes de cambiar el producto'
                   if data['awaiting'] else '')


def cmd_role(args):
    """`[feature|support]`: declare or release a role, or show the record."""
    caller = _caller()
    if caller is None and (args.role or not args.session):
        util.die('CLAUDE_CODE_SESSION_ID is missing: this runs in the session that declares its role', 2)
    if not args.role and (args.slug or args.why or args.order):
        util.die('say which role: feature or support', 2)
    try:
        if args.role:
            session, place, rec = _declare(args, caller)
        else:
            session, folder = _target(args.session) if args.session else (caller, os.getcwd())
            rec = work_role.read(*session.ids) or {}
            place = work_role.home_place(rec, session.locks, folder)
    except Refused as exc:
        print(f'REFUSED: {exc}. No se ha cambiado nada.', file=sys.stderr)
        return EXIT_REFUSED
    data = _describe(session, place, rec)
    data['in_project'] = _in_project(session, os.getcwd() if session is caller else folder)
    print(json.dumps(data, indent=2, ensure_ascii=False) if args.json else
          f'{_role_line(data)}\nen el proyecto: {in_project_text(data["in_project"]).partition("=")[2]}')
    return 0


def _in_project(session, cwd):
    """What the session is in its project: that of the lock it holds, else that of its folder."""
    row = {'id': session.app or session.cli, 'cli': session.cli, 'cwd': cwd, 'title': _title(session)}
    held = next((one for one in lock_mod.all_lock_files() if one.get('session_id') in kinds.ids_of(row)), None)
    try:
        key = lock_mod.base_key_of(held) if held else projects.resolve(cwd)['key']
    except SystemExit:          # the folder is gone, or is in no repository
        key = None
    return in_project([row], key)[row['id']]


def _title(session):
    return next((rec.get('title') for rec in kinds._app_records(set(session.ids))[0]), None)


def cmd_steps(args):
    """What the disk says of the steps of a session. Exit 0 when nothing is owed."""
    if not args.session and _caller() is None:
        util.die('--session is required outside a session', 2)
    try:
        session, folder = _target(args.session) if args.session else (_caller(), os.getcwd())
    except Refused as exc:
        print(f'REFUSED: {exc}.', file=sys.stderr)
        return EXIT_REFUSED
    rec = work_role.read(*session.ids) or {}
    data = _describe(session, work_role.home_place(rec, session.locks, folder), rec)
    owed = [step['name'] for step in data['steps'] if not step['done']]
    complete = (data['role'] == work_role.SUPPORT or data['role'] is None and data['outside']
                or data['role'] == work_role.FEATURE and not owed)
    if args.json:
        print(json.dumps({**data, 'missing': owed, 'complete': complete}, indent=2, ensure_ascii=False))
        return 0 if complete else 1
    print(_role_line(data))
    if data['role'] == work_role.FEATURE and not data['steps']:
        print('pasos: ninguno que comprobar, porque donde trabaja no hay openspec/')
    for step in data['steps']:
        found = 'hecho' if step['done'] else 'falta ' + '; '.join(step['missing'])
        print(f'{step["name"]}: {found} | {"iniciado" if step["started_here"] else "no iniciado"} en esta sesión')
    return 0 if complete else 1


# ----------------------------------------------------------------------------------------------------- the listings

def in_project(rows, key):
    """{row id: {role, owner, mission, finish, deadline}}: what each session is in the project (H3). A row whose records
    cannot be read is `unknown`; it never costs the listing."""
    def one(row):
        try:
            found = kinds.role(row, key)
        except Exception as exc:
            util.hook_log('hook-errors.log', f'role of {row.get("id")}: {exc}')
            found = kinds.Role(kinds.UNKNOWN)
        return {'role': found.name, **{name: getattr(found, name) for name in kinds.Role._fields[1:]}}
    return {row['id']: one(row) for row in rows}


def in_project_text(found):
    values = {name: ','.join(value) if isinstance(value, (list, tuple)) else value for name, value in found.items()}
    return ' '.join(f'{name}={value or "-"}' for name, value in values.items())


def column(ids, cwd, known):
    """What `sessions` says of the role of a session, or '' without a record."""
    rec = work_role.read(*ids)
    if not rec or not (rec.get('role') or rec.get('denied')):
        return ''
    if not rec.get('role'):
        return 'rol=sin declarar'
    place = work_role.home_place(rec, known, cwd)
    seen = work_role.view(rec, place)
    if seen.role == work_role.SUPPORT:
        words = ['rol=apoyo', f'ficheros={len(rec.get("touched", ()))}']
    else:
        words = ['rol=feature', seen.slug or 'sin-cambio']
        words += ['sin-openspec'] if seen.state == 'nosteps' else [f'faltan={",".join(seen.missing)}'] if seen.missing else []
    return ' '.join(words + (['por-confirmar'] if seen.pending else []))


def columns(rows):
    """{row id: column} for census rows. An error costs the columns, never the listing."""
    @child_skills._fails_open({})
    def role_columns():
        if not settings.session_roles_on():
            return {}
        known = work_role.locks()
        found = {row['id']: column([row['id'], row.get('cli')], row.get('cwd'), known) for row in rows}
        return {one: text for one, text in found.items() if text}
    return role_columns()


def owed(session, cwd):
    """The missing steps of a session as `closable` names them, or ''."""
    text = columns([{'id': session, 'cli': None, 'cwd': cwd}]).get(session, '')
    return text if 'faltan=' in text else ''
