"""Where the root of a project opens sessions: in its own project (supervision-hierarchy, H51).

  judge(call, key)   (action, text) of a `start_session`, or None when its folder is of the project `key`. `deny`: it is of
                     another one and the developer did not order it in that session. `count`: nothing here says whose it is

His order is a line of the brief, «Order: <his words>», and it counts when he typed those words in that session, whenever
it was, in a message that names the other project, or answered a dialog with them, when the question or the answer names it.
What a summary, a brief or another session says that he said is not his.
"""
import json
import os
import re
import time

from . import answered, human_turns, lock as lock_mod, subprojects, transcripts, util, work_role, work_steps

ORDER = re.compile(r'^[\s>*_-]*(?:Order|Orden)\s*:[\s*_]*(.+?)\s*$', re.M | re.I)
SCAN_S = 1.5
MAX_LISTED = 300


def _words(text):
    return re.findall(r'[^\W_]+', util.fold_text(text))


def _own(path, call, key):
    """True when a folder is of this project: a worktree, a scope, or a folder inside its checkout that nobody else supervises."""
    place = work_role.place_of(path, call.session.locks)
    if place:
        return lock_mod.base_key_of(place.lock) == key
    return work_role._inside(path, call.checkout)


def _groups(path, call, key):
    """True when a folder that is in no checkout holds the repository of another project, in it or one level down."""
    level = [path]
    for _ in range(2):
        below = []
        for folder in level:
            try:
                with os.scandir(folder) as found:
                    below += [one.path for one in found if one.is_dir() and not one.name.startswith('.')][:MAX_LISTED]
            except OSError:
                continue
        level = below[:MAX_LISTED]
        if any(os.path.exists(os.path.join(one, '.git')) and not _own(os.path.realpath(one), call, key) for one in level):
            return True
    return False


def _typed(call):
    """(his words, the text they belong to) of what he typed or answered in this session, the newest first, as far as the time
    allows. The question belongs to an answer."""
    path = transcripts.session_files(call.session.cli, call.cwd)[0]
    until = time.monotonic() + SCAN_S
    for line in human_turns.iter_lines_reverse(path) if path else ():
        if time.monotonic() > until:
            raise TimeoutError
        answers = b'"answers"' in line
        if not answers and b'"human"' not in line and b'"humanTurn"' not in line:
            continue
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict):
            continue
        for question, answer, _written in answered.dialog_answers(rec) if answers else ():
            yield answer, f'{question} {answer}'
        if human_turns.proven_human_input(rec) and human_turns._typed(rec):
            text = human_turns.human_text(rec)
            yield text, text


def _ordered(call, text, name):
    """'' when he ordered it, else what is missing."""
    from .work_role_cmd import MIN_QUOTE
    quotes = [words for words in map(_words, ORDER.findall(text)) if words]
    if not quotes:
        return 'el encargo no lleva su orden'
    whole = ''.join(_words(name))
    parts = {one for one in _words(name) if len(one) > 3}
    seen = False
    try:
        for said, around in ((_words(one), _words(where)) for one, where in _typed(call)):
            for quote in quotes:
                if quote == said or len(quote) >= MIN_QUOTE and f' {" ".join(quote)} ' in f' {" ".join(said)} ':
                    seen = True
                    if whole in ''.join(around) or parts & set(around):
                        return ''
    except TimeoutError:
        return 'no ha dado tiempo a leer la conversación entera y en lo leído no está su orden'
    except OSError:
        return 'la conversación no se puede leer'
    return f'el mensaje suyo con esas palabras no nombra «{name}»' if seen else \
        'esas palabras no están en lo que él ha escrito en esta sesión'


def judge(call, key):
    given = {name: one for name, one in call.given.items() if isinstance(one, str) and one.strip()}
    folder, other = given.get('cwd'), given.get('repository')
    if not folder and not other:
        return ('count', None) if given.get('preset') or given.get('host') else None
    lock = None
    if folder and given.get('target') != 'ssh' and not given.get('host'):
        path = os.path.realpath(os.path.join(call.cwd or '/', os.path.expanduser(folder)))
        if _own(path, call, key):
            return None
        place = work_role.place_of(path, call.session.locks)
        checkout = work_steps.checkout_of(path)
        lock = place.lock if place else None
        if not lock and not checkout and not _groups(path, call, key):
            return 'count', None
        top = lock.get('checkout') if lock else None
        if not top and checkout:
            common = work_role.common_dir(checkout[0])
            top = os.path.dirname(common) if os.path.basename(common) == '.git' else checkout[0]
        name = os.path.basename(top or path)
    elif other:
        name = other.rstrip('/').rpartition('/')[2].removesuffix('.git')
        config = work_steps.read(os.path.join(work_role.common_dir(call.checkout), 'config')) if other.count('/') else ''
        if re.search(rf'[/:]{re.escape(other.removesuffix(".git"))}(?:\.git)?/?\s*$', config, re.M | re.I):
            return None
    else:
        return 'count', None
    lacks = _ordered(call, '\n'.join(filter(None, (given.get('prompt'), given.get('background')))), name)
    if not lacks:
        return None
    if lock:
        label = subprojects.lock_label(lock)
        root = f'La supervisora de «{name}»{f" ({label})" if label else ""} es la sesión {lock.get("session_id")}: ese trabajo es suyo.'
    else:
        root = f'«{name}» no tiene supervisora.'
    return 'deny', (f'Una supervisora solo abre sesiones en su proyecto, y esa carpeta es de «{name}». {root} Si el desarrollador lo ha '
                    f'ordenado en esta misma sesión, repite la llamada con una línea propia en el encargo, «Order: <sus palabras>», '
                    f'copiadas de un mensaje suyo que nombre ese proyecto: ahora {lacks}. Si no lo ha ordenado, no la abras: '
                    f'apúntalo con `~/.claude/scripts/ask-queue add` y sigue con lo tuyo.')
