"""Projects that stay on the plan during a fallback episode (`plan_projects` or approved `stay_on_plan` override).

A project stays on the plan when either its approved project override (`.claude/toolkit-override/fallback-mode.json`,
`{"stay_on_plan": true}`, class `grant`) says so or the machine's `plan_projects` list names it. It is then treated as
if no episode were active: its sessions, its supervisor, its scheduled work and its cloud runs keep using the plan, so
the project can still be fixed and improved while the rest of the machine waits for the plan or runs on the reserve
provider. An approved override cannot be undone by editing the machine list. Every piece that changes behaviour in an
episode asks this one module, so they all resolve a project the same way.

Standard library only and no subprocess: pieces that never import the rest of the module (`routines`,
`session-nudge`, `cloud-tests`, `handoff-guard`, the supervisor) use it too, and the hook runs it on every call. The
project of a directory is the main checkout of its repository (a linked worktree resolves to the checkout it was made
from), read from the `.git` entries on disk. Any doubt answers False, which is the ordinary episode behaviour.
"""
from __future__ import annotations

import os

PIECE = 'fallback-mode'
KEY = 'plan_projects'
OVERRIDE_KEY = 'stay_on_plan'
SOURCE_MACHINE = 'machine_list'
SOURCE_OVERRIDE = 'project_override'
MAX_DEPTH = 64


def clean(value) -> list[str]:
    """The entries of a `plan_projects` value that can name a project: non-blank strings. Anything else is dropped."""
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def configured() -> list[str]:
    """The machine's `plan_projects`, read from the config piece. Unreadable or absent: no project."""
    try:
        from toolkit_config import load as raw_load
        return clean((raw_load(PIECE) or {}).get(KEY))
    except Exception:
        return []


def from_override(cwd) -> bool:
    """True when the project's approved project-override (`fallback-mode.json`) declares `stay_on_plan: true`."""
    try:
        import project_override
        where = os.path.expanduser(str(cwd)) if cwd else None
        return project_override.flag(PIECE, OVERRIDE_KEY, where)
    except Exception:
        return False


def override_projects() -> list[str]:
    """Sorted main checkouts of projects whose approved project-override currently has `stay_on_plan: true`."""
    try:
        import project_override
        return project_override.approved_flags(PIECE, OVERRIDE_KEY)
    except Exception:
        return []


def any_plan_project(listed=None) -> bool:
    """True when at least one project stays on the plan (via the machine list or an approved project override)."""
    names = configured() if listed is None else clean(listed)
    return bool(names or override_projects())


def entries(listed=None) -> list[dict]:
    """Every project kept on the plan, with where that comes from (`machine_list`, `project_override`, or both).

    Each item is `{'project': <name>, 'path': <real main checkout or None>, 'sources': [...]}`.
    An approved override whose checkout matches an entry in `plan_projects` is folded with it so the project appears
    once with both sources. Never raises."""
    try:
        machine = list(dict.fromkeys(configured() if listed is None else clean(listed)))
    except Exception:
        machine = []
    overrides = override_projects()
    rows = []
    used_machine = set()
    for main in overrides:
        sources = []
        for entry in machine:
            if matches(main, [entry]):
                used_machine.add(entry)
                if SOURCE_MACHINE not in sources:
                    sources.append(SOURCE_MACHINE)
        sources.append(SOURCE_OVERRIDE)
        rows.append({'project': os.path.basename(main) or main, 'path': main, 'sources': sources})
    seen_paths = set()
    for entry in machine:
        if entry in used_machine:
            continue
        is_path = os.sep in entry or entry.startswith('~')
        real = os.path.realpath(os.path.expanduser(entry)) if is_path else None
        if real and real in seen_paths:
            continue
        if real:
            seen_paths.add(real)
        name = (os.path.basename(real) or entry) if real else entry
        rows.append({'project': name, 'path': real, 'sources': [SOURCE_MACHINE]})
    counts = {}
    for row in rows:
        counts[row['project']] = counts.get(row['project'], 0) + 1
    for row in rows:
        if counts[row['project']] > 1 and row['path']:
            parent = os.path.basename(os.path.dirname(row['path']))
            if parent:
                row['project'] = f'{parent}/{row["project"]}'
    rows.sort(key=lambda r: (r['project'], r['path'] or ''))
    return rows


def _read(path: str) -> str | None:
    try:
        with open(path, encoding='utf-8') as fh:
            return fh.read(4096).strip()
    except (OSError, ValueError):
        return None


def project_of(cwd) -> str | None:
    """The main checkout of the repository that holds `cwd`, or None when `cwd` is in none or the layout is unusual."""
    try:
        here = os.path.realpath(os.path.expanduser(str(cwd or os.getcwd())))
    except (OSError, ValueError):
        return None
    for _ in range(MAX_DEPTH):
        dot_git = os.path.join(here, '.git')
        if os.path.isdir(dot_git):
            return here
        if os.path.isfile(dot_git):
            text = _read(dot_git) or ''
            if not text.startswith('gitdir:'):
                return None
            git_dir = os.path.realpath(os.path.join(here, text[len('gitdir:'):].strip()))
            common = _read(os.path.join(git_dir, 'commondir'))
            if common is None:
                return here   # a submodule or a separate git dir: the directory is its own project
            common = os.path.realpath(os.path.join(git_dir, common))
            return os.path.dirname(common) if os.path.basename(common) == '.git' else common
        parent = os.path.dirname(here)
        if parent == here:
            return None
        here = parent
    return None


def matches(project, listed) -> bool:
    """Whether `project` (a main checkout path) is named by `listed`: an entry equal to its directory name or to its
    real path (`~` allowed)."""
    if not project:
        return False
    project = os.path.realpath(project)
    for text in clean(listed):
        if text == os.path.basename(project) or os.path.realpath(os.path.expanduser(text)) == project:
            return True
    return False


def plan_project(cwd, listed=None) -> bool:
    """Whether the session or routine working in `cwd` belongs to a project that stays on the plan in an episode:
    either its approved project override declares `stay_on_plan: true` or the machine's `plan_projects` lists it.
    `listed` is the already loaded `plan_projects` (the hook has the whole config); None reads the machine's piece.
    An approved override cannot be undone by editing `plan_projects`. A reserve process (`CLAUDE_FALLBACK_RUN`) never
    is one: its working directory is a run's clone."""
    if os.environ.get('CLAUDE_FALLBACK_RUN') == '1':
        return False
    if from_override(cwd):
        return True
    names = configured() if listed is None else clean(listed)
    if not names:
        return False
    try:
        return matches(project_of(cwd), names)
    except Exception:
        return False
