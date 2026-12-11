"""Projects that stay on the plan during a fallback episode (config key `plan_projects`).

A project the machine lists there is treated as if no episode were active: its sessions, its supervisor, its
scheduled work and its cloud runs keep using the plan, so the project can still be fixed and improved while the rest of
the machine waits for the plan or runs on the reserve provider. Every piece that changes behaviour in an episode asks
this one module, so they all resolve a project the same way.

Standard library only and no subprocess: pieces that never import the rest of the module (`routines`,
`session-nudge`, `cloud-tests`, `handoff-guard`, the supervisor) use it too, and the hook runs it on every call. The
project of a directory is the main checkout of its repository (a linked worktree resolves to the checkout it was made
from), read from the `.git` entries on disk. Any doubt answers False, which is the ordinary episode behaviour.
"""
from __future__ import annotations

import os

PIECE = 'fallback-mode'
KEY = 'plan_projects'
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
    """Whether the session or routine working in `cwd` belongs to a project that stays on the plan in an episode.
    `listed` is the already loaded `plan_projects` (the hook has the whole config); None reads the machine's piece.
    A reserve process (`CLAUDE_FALLBACK_RUN`) never is one: its working directory is a run's clone."""
    if os.environ.get('CLAUDE_FALLBACK_RUN') == '1':
        return False
    names = configured() if listed is None else clean(listed)
    if not names:
        return False
    try:
        return matches(project_of(cwd), names)
    except Exception:
        return False
