"""Work left in a project and the rules of a supervisor on guard."""
import contextlib
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import traceback
from datetime import datetime

from . import census, closing, language, lint, lock as lock_mod, projects, providers, settings, subprojects, util


# ---------------------------------------------------------------- work left: the backlog and the guard
# A supervisor on guard while documented work is left is a stopped supervisor. Three controls check it:
#   - `backlog`: the open tasks of the project's OpenSpec changes, read from disk. Each change with open tasks is WORK
#     until it is done or parked with a kind and a reason (it expires, so a third party is asked again).
#   - `beat --phase guardia` refuses (7) while there is WORK, while a message of the developer on guard has no outcome,
#     or while the registry has no guard section (settings.GUARD_SECTION); the Stop hook blocks a guard in the same
#     cases.
#   - a message the developer types to a supervisor on guard is an order until it leaves guard or records
#     `beat --no-work`.
BACKLOG_KINDS = ('tercero', 'limite-duro', 'protegido', 'superado')
BACKLOG_PARK_H = 72
BACKLOG_PARK_MAX_H = 336
BACKLOG_WHY_MIN = 20
BACKLOG_REANNOUNCE_S = 6 * 3600
GUARD_SECTION_MIN_LINES = 4
_RE_OPEN_TASK = re.compile(r'^\s*[-*]\s+\[ \]\s+(\S.*)$', re.M)


def on_guard(owner):
    return str((owner or {}).get('phase') or '').strip().lower().startswith('guardia')


_RE_ARCHIVED = re.compile(r'^\d{4}-\d{2}-\d{2}-(.+)$')
_GIT_TIMEOUT_S = 10


def _git(base, *args, stdin=None):
    """stdout of a local git command in `base`, or None (never fetches, never raises)."""
    try:
        out = subprocess.run(['git', '-C', base, *args], input=stdin, capture_output=True, timeout=_GIT_TIMEOUT_S,
                             env=dict(os.environ, GIT_OPTIONAL_LOCKS='0', GIT_TERMINAL_PROMPT='0'))
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout if out.returncode == 0 else None


def integration_ref(base):
    """The branch the project integrates into: what origin/HEAD points at, else local main, else master; None if
    `base` is not a repository or has none of them."""
    out = _git(base, 'rev-parse', '--abbrev-ref', 'origin/HEAD')
    ref = (out or b'').decode(errors='replace').strip()
    if ref and ref != 'origin/HEAD':
        return ref
    for name in ('main', 'master'):
        if _git(base, 'rev-parse', '--verify', '-q', f'refs/heads/{name}^{{commit}}') is not None:
            return name
    return None


def _open_lines(text):
    return [' '.join(m.split()) for m in _RE_OPEN_TASK.findall(text)]


def _tree_changes(base, sub=''):
    """{name: open task lines} for the changes in the working tree of `base` (the archive folder excluded); `sub` is a
    folder of `base` that has an OpenSpec tree of its own (a declared subproject path)."""
    out = {}
    root = os.path.join(glob.escape(base), glob.escape(sub)) if sub else glob.escape(base)
    for tasks in sorted(glob.glob(os.path.join(root, 'openspec', 'changes', '*', 'tasks.md'))):
        name = os.path.basename(os.path.dirname(tasks))
        if name == 'archive':
            continue
        try:
            with open(tasks, encoding='utf-8', errors='replace') as fh:
                out[name] = _open_lines(fh.read())
        except OSError:
            continue
    return out


def _ref_changes(base, ref, sub=''):
    """({name: open task lines}, {archived names}) for the changes on `ref`, read with local git; None on failure."""
    prefix = sub.rstrip('/') + '/' if sub else ''
    listing = _git(base, 'ls-tree', '-r', '--name-only', ref, '--', prefix + 'openspec/changes')
    if listing is None:
        return None
    paths, archived = [], set()
    for path in listing.decode(errors='replace').splitlines():
        parts = path[len(prefix):].split('/')
        if len(parts) >= 4 and parts[2] == 'archive':
            m = _RE_ARCHIVED.match(parts[3])
            archived.add(m.group(1) if m else parts[3])
        elif len(parts) == 4 and parts[3] == 'tasks.md':
            paths.append(path)
    changes = {}
    if paths:
        blob = _git(base, 'cat-file', '--batch', stdin=''.join(f'{ref}:{p}\n' for p in paths).encode())
        if blob is None:
            return None
        pos = 0
        for path in paths:
            nl = blob.index(b'\n', pos)
            header = blob[pos:nl].split()
            if len(header) < 3 or header[1] != b'blob':
                pos = nl + 1
                continue
            size = int(header[2])
            text = blob[nl + 1:nl + 1 + size].decode('utf-8', errors='replace')
            pos = nl + 1 + size + 1
            changes[path[len(prefix):].split('/')[2]] = _open_lines(text)
    return changes, archived


def _base_changes(base, sub=''):
    """{name: open task lines} of one repository. A checkout whose HEAD does not contain its integration branch reads
    the changes of that branch (no fetch), plus the working-tree changes the branch neither has nor archived; any other
    checkout (up to date, ahead, no repository or no integration branch) reads its working tree as before."""
    tree = _tree_changes(base, sub)
    ref = integration_ref(base)
    if ref is None or _git(base, 'merge-base', '--is-ancestor', ref, 'HEAD') is not None:
        return tree
    read = _ref_changes(base, ref, sub)
    if read is None:
        return tree
    changes, archived = read
    for name, lines in tree.items():
        if name not in changes and name not in archived:
            changes[name] = lines
    return changes


def _trees(root, declared):
    """[(relative tree folder, git base, sub folder)] of the OpenSpec trees under `root`: its own, else those of its
    direct subfolders (a folder that groups repositories), plus those nested in a declared subproject path."""
    trees, seen = [], set()

    def add(rel, base, sub=''):
        if rel not in seen:
            seen.add(rel)
            trees.append((rel, base, sub))

    if os.path.isdir(os.path.join(root, 'openspec', 'changes')):
        add('', root)
    else:
        for name in sorted(os.listdir(root)):
            if os.path.isdir(os.path.join(root, name, 'openspec', 'changes')):
                add(name, os.path.join(root, name))
    for path in sorted({p for spec in declared.values() for p in spec.get('paths') or [] if p != '.'}):
        if os.path.isdir(os.path.join(root, path)):
            add(path, root, path)
    return trees


def backlog_items(checkout, project=None):
    """[{id, open, first, digest}] for every OpenSpec change with unchecked tasks under `checkout` (or, for a folder
    that groups repositories, under its direct subfolders). Archived changes do not count. A checkout that lags behind
    its integration branch is read from that branch (`_base_changes`). Never raises.

    With a scoped `project` (a repository that declares subprojects) the trees nested in the declared paths are read
    too, each item keeps its source folder (`dir`, relative to the checkout) and only the changes this scope owns are
    returned (`subprojects.change_owner`); the root's view, `main`, returns those of every scope (H5)."""
    out = []
    scoped = project is not None and 'subproject' in project
    try:
        root = os.path.realpath(checkout or '')
        declared = subprojects.declarations(project) if scoped else {}
        for rel, base, sub in _trees(root, declared):
            prefix = rel + ':' if rel else ''
            for name, lines in sorted(_base_changes(base, sub).items()):
                if not lines:
                    continue
                folder = os.path.join(rel, 'openspec', 'changes', name)
                if (scoped and not subprojects.whole_project(project)
                        and subprojects.change_owner(declared, folder, name) != project['subproject']):
                    continue
                digest = hashlib.sha1('\n'.join(lines).encode()).hexdigest()[:12]
                item = {'id': prefix + name, 'open': len(lines), 'first': lines[0][:120], 'digest': digest}
                if scoped:
                    item['dir'] = folder
                out.append(item)
    except Exception:
        try:
            util.hook_log('hook-errors.log', 'backlog\n' + traceback.format_exc().rstrip())
        except Exception:
            pass
    return out


def owner_scope(owner):
    """The scoped project view of a lock record when its repository declares subprojects, else None (the unscoped,
    legacy reading). Never raises."""
    if not isinstance(owner, dict) or not owner.get('checkout'):
        return None
    if not settings.CONFIG.get('subprojects') and not subprojects.own_declaration(owner):
        return None
    try:
        view = projects.project_of_lock(owner)
    except (Exception, SystemExit):
        return None
    return view if 'subproject' in view else None


USAGE_WATCH = '~/.claude/scripts/usage-watch'   # module `usage`, optional: without it there are no USAGE lines
USAGE_TIMEOUT_S = 8
_ANSWER_BY = None   # inside answer_by(): the time.monotonic() by which a slow usage-watch is cut off


@contextlib.contextmanager
def answer_by(deadline):
    """The scope of a run whose caller kills it (the stop gate): usage-watch is cut off by `deadline`, so that the run
    still answers with everything else. A run the gate kills answers nothing and the action passes unchecked."""
    global _ANSWER_BY
    previous, _ANSWER_BY = _ANSWER_BY, deadline
    try:
        yield
    finally:
        _ANSWER_BY = previous


def usage_items(checkout):
    """Authorised usage-watch findings of the project that its supervisor applies (usage-watch, design D10), as backlog
    work: [{id, open, first, digest, usage: True}]. Each stays work until `usage-watch apply ID --how TEXT`. Without
    the script, or when it fails, nothing is added and the failure is logged, never raised."""
    script = os.path.expanduser(USAGE_WATCH)
    if not os.path.isfile(script):
        return []
    try:
        timeout = USAGE_TIMEOUT_S if _ANSWER_BY is None else min(USAGE_TIMEOUT_S, _ANSWER_BY - time.monotonic())
        if timeout <= 0:
            raise RuntimeError('usage-watch list not run: the hook has no time left')
        r = subprocess.run([sys.executable, script, 'list', '--project', os.path.realpath(checkout or ''), '--state',
                            'authorized', '--applier', 'project-supervisor', '--json'],
                           capture_output=True, text=True, timeout=timeout)
        if r.returncode != 0:
            raise RuntimeError(f'usage-watch list exit {r.returncode}: {r.stderr.strip()[:300]}')
        found = json.loads(r.stdout or '[]')
        out = []
        for f in found if isinstance(found, list) else []:
            if not isinstance(f, dict) or not isinstance(f.get('id'), str):
                continue
            text = ' '.join(str((f.get('proposal') or {}).get('text') or '').split())
            out.append({'id': f['id'], 'open': 1, 'first': f'{f.get("rule")}: {text}'[:200],
                        'digest': hashlib.sha1(f['id'].encode()).hexdigest()[:12], 'usage': True})
        return out
    except Exception:
        try:
            util.hook_log('hook-errors.log', 'backlog usage-watch\n' + traceback.format_exc().rstrip())
        except Exception:
            pass
        return []


def backlog_path(key):
    return os.path.join(util.home(), 'backlog', f'{key}.json')


def read_parks(key):
    parks = util.read_json(backlog_path(key), {})
    return parks if isinstance(parks, dict) else {}


def parks_for(key, project):
    """The parks that hold in this view (`subprojects.scope_keys`)."""
    found = {}
    for one in subprojects.scope_keys(dict(project, key=key)) if project is not None else [key]:
        found.update(read_parks(one))
    return found


def backlog_state(key, checkout, now=None, project=None):
    """(work, parked): changes with open tasks that nobody parked, and the parked ones with their record. A park is
    void once it expires or once the open tasks of the change are no longer the ones it was written for. `key` is the
    scoped lock key and `project` its scoped view: both choose the partition (default: the whole repository)."""
    now = time.time() if now is None else now
    parks = parks_for(key, project)
    work, parked = [], []
    for item in backlog_items(checkout, project):
        park = parks.get(item['id'])
        if (isinstance(park, dict) and park.get('digest') == item['digest'] and (util.num(park.get('until')) or 0) > now):
            parked.append(dict(item, **{k: park.get(k) for k in ('kind', 'why', 'until')}))
        else:
            work.append(item)
    if project is None or project.get('subproject') is None:
        # never parked: applying the finding is what ends it. They belong to the repository, so only main (or an
        # unscoped view) lists them: two supervisors never apply the same finding.
        work += usage_items(checkout)
    return work, parked


def backlog_lines(work, parked):
    lines = [f'USAGE {w["id"]} {w["first"]}' if w.get('usage') else f'WORK {w["id"]} open={w["open"]} «{w["first"]}»'
             for w in work]
    lines += [f'PARKED {p["id"]} as={p["kind"]} open={p["open"]} '
              f'until={datetime.fromtimestamp(p["until"]).strftime("%d-%m %H:%M")} «{p["why"]}»' for p in parked]
    return lines


def cmd_backlog(args):
    project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None), args.session)
    key = project['key']
    if args.park or args.unpark:
        with lock_mod.Store() as store:
            owner = store.read(key)
            if owner is None or owner.get('session_id') != args.session:
                return lock_mod.not_owner(key)
            parks = read_parks(key)
            if args.unpark:
                parks.pop(args.unpark, None)
                if subprojects.whole_project(project):   # the root takes back what a scope parked too
                    for other in subprojects.scope_keys(project)[:-1]:
                        theirs = read_parks(other)
                        if theirs.pop(args.unpark, None) is not None:
                            util.write_json_atomic(backlog_path(other), theirs)
            else:
                item = next((i for i in backlog_items(project['checkout'], project) if i['id'] == args.park), None)
                if item is None:
                    own = (f' de {project["subproject"] or "main"} (el de otro subproyecto no se aparca desde aquí)'
                           if project.get('subproject') else '')
                    print(f'NOT FOUND {args.park}: no es un change con tareas abiertas{own}', file=sys.stderr)
                    return 2
                why = ' '.join((args.why or '').split())
                folded = util.fold_text(why)
                words = language._RE_WORD.findall(folded)
                if (sum(w in language._EN_WORDS for w in words) >= 3
                        and sum(w in language._EN_WORDS for w in words) > sum(w in language._ES_WORDS for w in words)):
                    print('IN ENGLISH: el motivo lo lee el desarrollador en la tanda final: escríbelo en español.', file=sys.stderr)
                    return 2
                if re.search(r'\ben (vuelo|marcha|curso|cola)\b|\bin (flight|progress)\b|\bse revisa al acabar\b', folded):
                    print('IN FLIGHT: lo que está en marcha, en cola o esperando a tu propio deploy no se aparca: es '
                          'trabajo en vuelo (registro, «Trabajo en vuelo»). Se aparca solo lo que ningún agente puede hacer.',
                          file=sys.stderr)
                    return 2
                if args.kind not in BACKLOG_KINDS or len(why) < BACKLOG_WHY_MIN:
                    print(f'USAGE: --as {"|".join(BACKLOG_KINDS)} --why "<qué falta, de quién depende y qué comprobaste; '
                          f'{BACKLOG_WHY_MIN} caracteres o más>"', file=sys.stderr)
                    return 2
                default_h = BACKLOG_PARK_MAX_H if args.kind in ('limite-duro', 'protegido') else BACKLOG_PARK_H
                hours = max(1.0, min(float(args.hours if args.hours is not None else default_h), BACKLOG_PARK_MAX_H))
                parks[item['id']] = {'kind': args.kind, 'why': why[:400], 'digest': item['digest'],
                                     'until': time.time() + hours * 3600, 'at': util.now_iso(), 'by': args.session}
            os.makedirs(os.path.dirname(backlog_path(key)), exist_ok=True)
            util.write_json_atomic(backlog_path(key), parks)
    work, parked = backlog_state(key, project['checkout'], project=project if 'subproject' in project else None)
    if getattr(args, 'json', False):
        print(json.dumps({'work': work, 'parked': parked}, ensure_ascii=False))
    else:
        for line in backlog_lines(work, parked):
            print(line)
        print(f'BACKLOG work={len(work)} parked={len(parked)}')
    return 7 if work else 0


def guard_section_ok(owner):
    """True when the registry of the lock explains the guard: a section headed settings.GUARD_SECTION with at least
    GUARD_SECTION_MIN_LINES lines. True also when the registry cannot be read (never blocks on a missing file)."""
    path = owner.get('registry') or ''
    try:
        # the lock keeps the registry of the cycle that took it; each later cycle opens a new SUPERVISOR-<stamp>.md
        # next to it without `acquire`, so the one that counts is the newest of the folder
        folder = path if os.path.isdir(path) else os.path.dirname(path)
        files = sorted(glob.glob(os.path.join(glob.escape(folder), 'SUPERVISOR-*.md')), key=util.file_mtime) if folder else []
        if files:
            path = files[-1]
        if not path or not os.path.isfile(path):
            return True
        with open(path, encoding='utf-8', errors='replace') as fh:
            text = fh.read()
    except OSError:
        return True
    head = util.fold_text(lint.GUARD_SECTION)
    section = None
    for line in text.splitlines():
        if util.fold_text(line).strip().startswith(head):
            section = []
        elif section is not None:
            if line.startswith('## '):
                break
            if line.strip():
                section.append(line)
    return section is not None and len(section) >= GUARD_SECTION_MIN_LINES


def guard_refusal(owner, local):
    """Why this lock may not be (or stay) on guard, as text for the supervisor, or ''. Never raises."""
    try:
        if (providers.pause_of(owner.get('checkout')) or providers.fallback_of(project=owner.get('checkout'))):
            return ''
        order = owner.get('guard_order')
        if isinstance(order, dict) and order.get('text'):
            return (f'el desarrollador te escribió estando de guardia [{order.get("at")}] «{order.get("text")}» y no '
                    f'consta qué hiciste con ello. Si pide trabajo, lo da por supuesto o describe lo que espera recibir, '
                    f'es la orden que abre el ciclo siguiente: `supervisor-lock beat --session {local} --phase F1`, un '
                    f'registro nuevo con ese objetivo y el primer paso lanzado en este turno. Solo si no pide ni implica '
                    f'trabajo (un agradecimiento, una confirmación sin más, una pregunta que ya contestaste): '
                    f'`supervisor-lock beat --session {local} --no-work "<por qué ese mensaje no pide trabajo>"`. '
                    f'Anotarlo como decisión y seguir de guardia deja su mensaje sin atender')
        work, _ = backlog_state(owner.get('key'), owner.get('checkout'), project=owner_scope(owner))
        if work:
            listed = '; '.join(f'{w["id"]} ({w["open"]} tareas; la primera: «{w["first"]}»)' for w in work[:6])
            more = f' y {len(work) - 6} más' if len(work) > 6 else ''
            return (f'el proyecto tiene trabajo documentado sin hacer: {listed}{more}. La guardia es para cuando no queda '
                    f'nada que una sesión pueda hacer. Sal de guardia (`supervisor-lock beat --session {local} --phase '
                    f'F1`) y lánzalo en este turno, lo que se pueda en paralelo. Lo que de verdad no puedas hacer se '
                    f'aparca change a change, con lo que comprobaste: `supervisor-lock backlog --session {local} --park '
                    f'<change> --as {"|".join(BACKLOG_KINDS)} --why "<qué falta, de quién depende, qué probaste>"` '
                    f'(caduca a las {BACKLOG_PARK_H} h, para volver a mirarlo). «tercero» y «limite-duro» son para lo '
                    f'que ningún agente puede hacer con navegador, emulador, ssh, cuentas de prueba o una API ya '
                    f'configurada; si solo una parte del change depende de otro, se hace el resto')
        if not guard_section_ok(owner):
            return (f'tu registro no explica la guardia. Antes de quedarte de guardia recorres, por este orden, de dónde '
                    f'puede salir trabajo y lo escribes en una sección «{lint.GUARD_SECTION}» del registro, una línea por '
                    f'fuente con lo que miraste: (1) sus mensajes en tu sesión desde el ciclo anterior; (2) sus respuestas '
                    f'a la tanda final; (3) `supervisor-lock backlog`; (4) la meta escrita del proyecto (CLAUDE.md, README, '
                    f'su estado y su registro de decisiones) y el siguiente paso hacia ella. Si alguna da trabajo que '
                    f'una sesión puede hacer, no hay guardia: es el ciclo siguiente. Si de la meta sale un paso pero no '
                    f'está escrito cuál, lo elige el panel')
    except Exception:
        try:
            util.hook_log('hook-errors.log', 'guard-refusal\n' + traceback.format_exc().rstrip())
        except Exception:
            pass
    return ''


IDLE_BLOCK_EVERY_S = 30 * 60
_WAIT_ONLY = ('supervisor-lock wait', 'heavy-job', 'cloud-tests wait', 'cloud-tests request', 'sleep ')


def idle_stamp_path(owner):
    return os.path.join(util.home(), 'backlog', (owner.get('key') or 'lock') + '.idle-blocked')


def _idle_state(work):
    """{change id: open task count} for the unparked open work: never reads task wording."""
    return {str(w['id']): int(w['open']) for w in work}


def _idle_state_equal(saved, current):
    return (isinstance(saved, dict) and len(saved) == len(current)
            and all(isinstance(saved.get(k), int) and not isinstance(saved.get(k), bool) and saved[k] == v
                    for k, v in current.items()))


def idle_block(owner, local, payload, now=None):
    """Stop-hook reason for a supervisor in a cycle when nobody is working (no busy session of the project, no
    subagent or command of its own other than waits) while changes with open tasks are left; '' otherwise. A
    supervisor that reports a wait (the machine queue, a test, a child session) instead of launching what does not
    depend on it is idle. At most once per IDLE_BLOCK_EVERY_S per lock while the open changes and their open task
    counts stay identical; any change in them blocks again at once."""
    try:
        if on_guard(owner) or (providers.pause_of(owner.get('checkout')) or providers.fallback_of(project=owner.get('checkout'))):
            return ''
        tasks = payload.get('background_tasks')
        if not isinstance(tasks, list):
            return ''  # the app did not say what it has running: never guess
        for task in tasks:
            if not isinstance(task, dict) or str(task.get('status') or 'running').lower() not in ('running', 'pending'):
                continue
            text = ' '.join(str(task.get(f) or '') for f in ('command', 'description'))
            if str(task.get('type') or '').lower() != 'shell' or not any(w in text for w in _WAIT_ONLY):
                return ''  # a subagent, or a command that is not a wait: somebody is working
        now = time.time() if now is None else now
        stamp = idle_stamp_path(owner)
        work, _ = backlog_state(owner.get('key'), owner.get('checkout'), now=now, project=owner_scope(owner))
        if not work:
            try:
                os.remove(stamp)
            except OSError:
                pass
            return ''
        state = _idle_state(work)
        prev = util.read_json(stamp, None)
        last = util.num(prev.get('at')) if isinstance(prev, dict) else None
        if last is not None and 0 <= now - last < IDLE_BLOCK_EVERY_S and _idle_state_equal(prev.get('state'), state):
            return ''
        project = projects.project_of_lock(owner)
        mine = {local, owner.get('session_id')}
        helpers = closing.scope_owners(project)
        # for the root every session of the project counts as somebody working, but not the helpers of any scope
        other = (set(), set(), []) if subprojects.whole_project(project) else closing.other_supervision(project)
        for row in census.collect_sessions(project, False, {}):
            if (row['id'] in mine or row.get('cli') in mine or closing.is_helper_row(row, owner)
                    or closing.retired_role(row, owner)
                    or any(closing.is_helper_row(row, one) for one in helpers)
                    or closing.is_other_supervision_row(row, other)):
                continue
            if row.get('live') and row.get('status') == 'busy':
                return ''
        util.write_json_atomic(stamp, {'at': now, 'state': state})
        listed = '; '.join(f'{w["id"]} ({w["open"]}; «{w["first"][:80]}»)' for w in work[:6])
        more = f' y {len(work) - 6} más' if len(work) > 6 else ''
        return (f'Antes de terminar el turno: en {owner.get("project")} no trabaja nadie ahora mismo (ninguna sesión del '
                f'proyecto ocupada, ningún subagente tuyo; solo esperas) y quedan {len(work)} change(s) con tareas '
                f'abiertas sin aparcar: {listed}{more}. Esperar no es trabajar. Verifica el alcance y la dependencia. Actúa en este turno solo sobre trabajo '
                f'autorizado e independiente. Agrupa la pieza para su responsable actual. Si todo espera, deja la señal '
                f'de reanudación. No abras agentes para ocupar la espera ni repitas sondeos. Lo que ningún '
                f'agente puede hacer se aparca con lo que comprobaste (`supervisor-lock backlog --session {local} --park '
                f'<change> --as … --why "…"`). Respeta pausas y órdenes de ahorro.')
    except Exception:
        try:
            util.hook_log('hook-errors.log', 'idle-block\n' + traceback.format_exc().rstrip())
        except Exception:
            pass
        return ''


def guard_block(owner, local):
    """Stop-hook reason for a supervisor on guard that has work left, or ''."""
    if not on_guard(owner):
        return ''
    why = guard_refusal(owner, local)
    if not why:
        return ''
    return (f'Antes de terminar el turno: estás de guardia en {owner.get("project")} y {why}. De guardia con trabajo '
            f'pendiente es estar parada: lo primero es actuar, sin esperar al desarrollador.')
