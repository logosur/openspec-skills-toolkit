"""The skill file a supervisor runs on: freshness and lint."""
import glob
import os
import re
from datetime import datetime

from . import census, lock as lock_mod, reloaddigest, settings, transcripts, util


def skill_file():
    return os.path.expanduser(os.environ.get('SUPERVISOR_SKILL_FILE', settings.SKILL_FILE))


def skill_mtime():
    """Newest mtime (float) of the skill file and of reference/*.md next to it, or None when SKILL.md is missing."""
    try:
        newest = os.stat(skill_file()).st_mtime
    except OSError:
        return None
    for path in glob.glob(os.path.join(glob.escape(os.path.dirname(skill_file())), 'reference', '*.md')):
        newest = max(newest, util.file_mtime(path))
    return newest


def skill_name():
    """Name of the supervisor's skill: the folder of the configured skill file (what the Skill tool is called with)."""
    return os.path.basename(os.path.dirname(os.path.expanduser(settings.SKILL_FILE)))


def reload_globs():
    value = os.environ.get('SUPERVISOR_RELOAD_GLOBS')
    return [p for p in value.split(os.pathsep) if p] if value else list(settings.RELOAD_GLOBS)


def reload_floor():
    """Newest mtime of what a skill reload covers: the skill (with its references), the global rules and the
    supervisor-lock code (`reload_globs`, the list the message gate uses). A load older than this missed an update."""
    newest = skill_mtime() or 0.0
    for pattern in reload_globs():
        for path in glob.glob(os.path.expanduser(pattern)):
            newest = max(newest, util.file_mtime(path))
    return newest


def reload_digest():
    """Content digest of what a skill reload covers: the skill and its references, every `reload_globs` file and the
    supervision config (`skill_seen_hash` records it). Content, not mtime: a copy that keeps an old mtime still moves it."""
    skill = skill_file()
    return reloaddigest.digest(reload_globs() + [os.path.join(glob.escape(os.path.dirname(skill)), 'reference', '*.md')],
                               [skill, reloaddigest.config_file()])


def skill_load_proof(session):
    """Whether `session`'s own transcript shows it loaded the skill after the newest update (`reload_floor`).

    ('loaded', epoch of that load); ('not-loaded', floor) when a transcript was read and has none, or the scan ran over
    its budget, which the supervisor fixes by invoking the skill; ('no-transcript', None) when none can be found or
    read, which it cannot fix: the caller then fails open and says so."""
    floor = reload_floor()
    read_any = False
    for path in census.transcripts_of(session):
        try:
            when = transcripts.skill_load_after(path, skill_name(), floor)
        except TimeoutError:
            read_any = True
            continue
        except OSError:
            continue
        read_any = True
        if when is not None:
            return 'loaded', when
    return ('not-loaded', floor) if read_any else ('no-transcript', None)


GUARD_SECTION = settings.GUARD_SECTION


# ---------------------------------------------------------------- skill lint
# Fixes to the skill tend to grow its core past the 20,000 characters the app keeps after a compaction (the cut then
# falls before the sections that must survive it), and to leave in the detail files the text a fix replaced.
# `skill-lint` fails on both, and the self-test runs it on the installed skill.
SKILL_CORE_MAX_CHARS = 17500      # the body, without the frontmatter
SKILL_FILE_MAX_BYTES = 20000      # the whole file: the strictest reading of «the first 20,000»
SKILL_ANCHORS = settings.SKILL_ANCHORS   # what the core must keep within the part a compaction keeps
SKILL_STALE = (
    (r'TANDA FINAL`? y libera el cerrojo', 'tras la tanda final no se libera el cerrojo: se queda de guardia'),
    (r'el cerrojo sin liberar', 'el cerrojo no se libera al terminar: guardia'),
    (r'ni aunque (?:[eé]l )?acabe de escribir', 'una sesión que el desarrollador lleva en persona sí puede preguntarle'),
    (r'tambi[eé]n la deniega\s+aunque haya escrito', 'con el desarrollador delante la pregunta pasa'),
    (r'Al recargarla tras el (?:segundo )?cambio', 'los pasos de recarga van en reference/cambios.md, no en el núcleo'),
)


def lint_roots():
    env = os.environ.get('SUPERVISOR_LINT_ROOTS')
    if env is not None:
        return [p for p in env.split(os.pathsep) if p]
    claude = os.path.expanduser('~/.claude')
    return [os.path.dirname(skill_file()), os.path.join(claude, 'rules'),
            os.path.join(claude, 'commands', 'supervisa-sesiones.md')] + [os.path.expanduser(p) for p in settings.SKILL_LINT_ROOTS]


def skill_lint():
    """Problems of the installed skill, as lines; [] when it is sound."""
    problems = []
    path = skill_file()
    try:
        raw = open(path, 'rb').read()
    except OSError:
        return [f'MISSING {path}']
    text = raw.decode('utf-8', errors='replace')
    body = text.split('\n---\n', 1)[1] if text.startswith('---\n') and '\n---\n' in text else text
    if len(body) > SKILL_CORE_MAX_CHARS:
        problems.append(f'CORE_TOO_LONG {len(body)} caracteres de núcleo (máximo {SKILL_CORE_MAX_CHARS})')
    if len(raw) > SKILL_FILE_MAX_BYTES:
        problems.append(f'FILE_TOO_LONG {len(raw)} bytes (máximo {SKILL_FILE_MAX_BYTES}: la app corta ahí al compactar)')
    kept = raw[:SKILL_FILE_MAX_BYTES].decode('utf-8', errors='replace')
    for anchor in SKILL_ANCHORS:
        if anchor not in kept:
            problems.append(f'ANCHOR_MISSING «{anchor}» no está en la parte del núcleo que sobrevive a una compactación')
    for ref in sorted(set(re.findall(r'reference/[\w.-]+\.md', text))):
        if not os.path.isfile(os.path.join(os.path.dirname(path), ref)):
            problems.append(f'REFERENCE_MISSING {ref}')
    files = []
    for root in lint_roots():
        if os.path.isfile(root):
            files.append(root)
        else:
            files += [f for f in glob.glob(os.path.join(glob.escape(root), '**', '*.md'), recursive=True)]
    for name in sorted(set(files)):
        if '.bak' in os.path.basename(name) or os.path.basename(name) == 'cambios.md':
            continue  # a history of the fixes quotes what each one replaced
        try:
            content = open(name, encoding='utf-8', errors='replace').read()
        except OSError:
            continue
        for pattern, why in SKILL_STALE:
            for m in re.finditer(pattern, content, re.I):
                line = content.count('\n', 0, m.start()) + 1
                problems.append(f'STALE {name}:{line} «{m.group(0)}»: {why}')
    return problems


def cmd_skill_lint(args):
    problems = skill_lint()
    for line in problems:
        print(line)
    print(f'SKILL_LINT {"FAIL" if problems else "ok"} {len(problems)}')
    return 1 if problems else 0


def skill_newer(lock):
    """A time (float) when the lock's owner has not read the skill or read an older version, else None.

    Without `skill_seen` the owner never read it (acquire/reclaim do not record it): any existing skill file counts.
    Two signals, either one reports: the skill or a reference is newer than the read (mtime), or the lock holds
    `skill_seen_hash` and the digest of every file a reload covers (the skill, its references, the global rules, the
    supervisor code and the supervision config) differs from the one recorded when the owner loaded it, so a change
    that keeps an old mtime (`cp -p`, a restore) is still seen, and a `touch` of a rule alone is not a change. A lock
    from before the digest (no hash) is judged by mtime only.
    """
    mtime = skill_mtime()
    if mtime is None:
        return None
    seen = util.num(lock.get('skill_seen'))
    if seen is None:
        return mtime
    if mtime > seen + 1e-6:
        return mtime   # the skill files are newer than the read: the old rule, kept
    stored = lock.get('skill_seen_hash')
    if isinstance(stored, str) and stored and reload_digest() != stored:
        return reload_floor() or mtime   # same or older mtime but another content (cp -p, a restore, a rule, the config)
    return None


def skill_changed_line(project, owner_id):
    """SKILL_CHANGED line when `owner_id` holds the project lock and the skill file is newer than what it has read."""
    lock = lock_mod.Store().read(project['key'])
    if lock is None or lock.get('session_id') != owner_id:
        return None
    mtime = skill_newer(lock)
    if mtime is None:
        return None
    stamp = datetime.fromtimestamp(mtime).astimezone().isoformat(timespec='seconds')
    if util.num(lock.get('skill_seen')) is None:
        return (f'SKILL_CHANGED {stamp} (the skill has not been read since the lock was taken: invoke supervisa-sesiones, '
                f'open the question mailbox (F0b-F0c), then: supervisor-lock beat --session {owner_id} --skill-seen)')
    return (f'SKILL_CHANGED {stamp} (re-invoke supervisa-sesiones and re-read the reference files you are using, then: '
            f'supervisor-lock beat --session {owner_id} --skill-seen)')
