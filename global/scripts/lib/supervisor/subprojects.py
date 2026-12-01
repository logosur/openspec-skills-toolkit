"""Declared subprojects: exact selection, validation and deterministic membership."""
import os
import re
import sys

from . import settings, util


_ID = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')


def select_declaration(project):
    """Return the one configured entry selected by this repository, or None.

    Selection uses only the project's exact known names and its existing directory matcher. Several matching selectors
    are refused rather than merged: configuration order must not become an implicit precedence rule.
    """
    from . import projects  # local: projects resolves scopes through this module

    configured = settings.CONFIG.get('subprojects')
    if not isinstance(configured, dict) or not configured:
        return None
    names = projects.project_names(project)
    matches_directory = projects.project_dir_matcher(project)
    matches = []
    for selector, declaration in configured.items():
        if not isinstance(selector, str):
            continue
        selector = selector.strip()
        if selector and (selector in names or matches_directory(selector)):
            matches.append((selector, declaration))
    if len(matches) > 1:
        raise ValueError('several selectors match this repository; declarations are not merged')
    return matches[0][1] if matches else None


def _string_list(value):
    return (isinstance(value, list)
            and all(isinstance(item, str) and bool(item.strip()) for item in value))


def _validate_paths(raw_paths, checkout):
    if not isinstance(raw_paths, list) or not raw_paths:
        raise ValueError('paths must be a non-empty list')
    root = os.path.realpath(checkout)
    paths = []
    for raw in raw_paths:
        if not isinstance(raw, str) or not raw.strip() or os.path.isabs(raw):
            raise ValueError('every path must be a non-empty repository-relative directory')
        normalized = os.path.normpath(raw)
        if normalized == '..' or normalized.startswith('..' + os.sep):
            raise ValueError('a path escapes the repository lexically')
        real = os.path.realpath(os.path.join(root, normalized))
        if real != root and not real.startswith(root + os.sep):
            raise ValueError('a path resolves outside the repository')
        if normalized not in paths:
            paths.append(normalized)
    return paths


def _validate(project, raw):
    if not isinstance(raw, dict):
        raise ValueError('the selected entry must be an object keyed by subproject id')
    validated = {}
    claimed = []
    for subproject_id, declaration in raw.items():
        if not isinstance(subproject_id, str) or not _ID.fullmatch(subproject_id) or subproject_id == 'main':
            raise ValueError('ids must be kebab-case and main is reserved')
        if not isinstance(declaration, dict):
            raise ValueError(f'{subproject_id} must be an object')
        unknown = set(declaration) - {'paths', 'branch_prefixes', 'changes', 'label'}
        if unknown:
            raise ValueError(f'{subproject_id} has unknown fields')
        paths = _validate_paths(declaration.get('paths'), project['checkout'])
        branch_prefixes = declaration.get('branch_prefixes', [])
        changes = declaration.get('changes', [])
        label = declaration.get('label', subproject_id)
        if not _string_list(branch_prefixes) or not _string_list(changes):
            raise ValueError(f'{subproject_id} branch_prefixes and changes must be lists of non-empty strings')
        if not isinstance(label, str) or not label.strip():
            raise ValueError(f'{subproject_id} label must be a non-empty string')
        for path in paths:
            for other_id, other in claimed:
                if other_id != subproject_id and (
                        path == other or path == '.' or other == '.'
                        or path.startswith(other.rstrip(os.sep) + os.sep)
                        or other.startswith(path.rstrip(os.sep) + os.sep)):
                    raise ValueError(f'paths of {subproject_id} and {other_id} overlap')
            claimed.append((subproject_id, path))
        validated[subproject_id] = {
            'paths': paths,
            'branch_prefixes': list(branch_prefixes),
            'changes': list(changes),
            'label': label,
        }
    return validated


def declarations(project):
    """The validated declarations selected by `project`; an invalid whole entry grants only implicit main."""
    try:
        raw = select_declaration(project)
        if raw is None:
            return {}
        return _validate(project, raw)
    except (OSError, ValueError) as exc:
        print(f'supervisor-lock: invalid subprojects for {project.get("name") or "project"}: {exc}', file=sys.stderr)
        return {}


def assignments_path(project):
    """Assignments are shared by all scopes of one repository, never by its scoped lock key."""
    return os.path.join(util.home(), 'assignments', (project.get('base_key') or project['key']) + '.json')


def read_assignment(project, session):
    """The deliberate assignment (`main` or an id) for this session in this repository, else None."""
    if not session:
        return None
    data = util.read_json(assignments_path(project), {})
    if not isinstance(data, dict):
        return None
    value = data.get(session)
    return value if value == 'main' or isinstance(value, str) else None


def resolve_membership(declaration, relative_directory, branch, explicit_assignment):
    """Return a declared id or None for main: explicit assignment, directory, branch, then main.

    An explicit main is the string `main`, which is distinct from an absent assignment. An assignment whose id is no
    longer declared remains authoritative but safely resolves to main; this function never rewrites it.
    """
    declaration = declaration if isinstance(declaration, dict) else {}
    if explicit_assignment is not None:
        return explicit_assignment if explicit_assignment in declaration and explicit_assignment != 'main' else None
    relative = None
    if isinstance(relative_directory, str) and relative_directory and not os.path.isabs(relative_directory):
        candidate = os.path.normpath(relative_directory)
        if candidate != '..' and not candidate.startswith('..' + os.sep):
            relative = candidate
    if relative is not None:
        for subproject_id, spec in declaration.items():
            for claimed in spec.get('paths') or []:
                if (claimed == '.' or relative == claimed
                        or relative.startswith(claimed.rstrip(os.sep) + os.sep)):
                    return subproject_id
    if isinstance(branch, str):
        for subproject_id, spec in declaration.items():
            if any(branch.startswith(prefix) for prefix in spec.get('branch_prefixes') or []):
                return subproject_id
    return None


def session_subproject(project, session, cwd):
    """Resolve one session through its own checkout; reject directories belonging to another repository."""
    from . import projects  # local: projects resolves scopes through this module

    if not isinstance(cwd, str) or not cwd or not os.path.isdir(cwd) or not projects.project_dir_matcher(project)(cwd):
        raise ValueError(f'session directory is outside the repository: {cwd!r}')
    declaration = declarations(project)
    explicit = read_assignment(project, session)
    top = projects.git(['rev-parse', '--show-toplevel'], cwd)
    if top is None:
        if project.get('kind') != 'workspace':
            raise ValueError(f'session directory is outside the repository: {cwd!r}')
        top = project['checkout']
    relative = os.path.relpath(os.path.realpath(cwd), os.path.realpath(top))
    branch = projects.git(['branch', '--show-current'], cwd) or ''
    return resolve_membership(declaration, relative, branch, explicit)
