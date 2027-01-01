"""What the developer ordered to leave asleep: `asleep` in the `supervision.json` a project keeps about itself.

Its entries are `*` (every session of the project), a subproject id or `main` (the sessions of that scope, its supervisor
included), or the id of one session. Nothing automatic wakes such a session, no question offers it and no report counts it as
stopped. Only its stopped state is concerned: what he types there works as always, and then it is a session like any other.
It asks for less, so it is in force as soon as it is written; it ends when the entry is taken out. Never raises."""
from . import settings, subprojects


def entries(directory):
    """The `asleep` entries the project of `directory` declares."""
    found = settings.project_get('supervision', 'asleep', directory, []) if directory else []
    return [e for e in found if isinstance(e, str) and e]


def lock(owner):
    """True when the supervision of this lock is asleep by order."""
    declared = entries((owner or {}).get('checkout'))
    return bool(declared) and ('*' in declared or ((owner or {}).get('subproject') or 'main') in declared
                               or bool(_every_id({owner.get('session_id')} - {None}) & set(declared)))


def holds(session, cwd=None, ids=()):
    """True when this session is asleep by order, by any of its ids."""
    try:
        return _holds({session, *ids} - {None}, cwd)
    except Exception:
        return False


def _holds(ids, cwd):
    from . import lock as lock_mod, projects  # local: lock imports the modules that ask here

    if not cwd:
        cwd = _directory_of(ids)
    owners = [o for o in lock_mod.all_lock_files() if ids & set(subprojects._lock_session_ids(o))]
    places = {p for p in (cwd, *(o.get('checkout') for o in owners)) if p}
    declared = {p: entries(p) for p in places}
    if not any(declared.values()):
        return False
    ids = _every_id(ids)
    if any('*' in found or ids & set(found) for found in declared.values()):
        return True
    if owners:
        return any(lock(o) for o in owners)
    scope = subprojects.session_subproject(projects.resolve(cwd), next(iter(sorted(ids))), cwd)
    return (scope or 'main') in declared[cwd]


def _every_id(ids):
    """These ids and the other ones of their sessions: the entry may name the id of the app or the one of the conversation."""
    import resume_cost  # scripts/lib: settings puts it on the path

    records = [resume_cost.app_record_of(one) or {} for one in sorted(ids)]
    return ids | {i for record in records for i in (record.get('sessionId'), record.get('cliSessionId')) if i}


def _directory_of(ids):
    import resume_cost  # scripts/lib: settings puts it on the path

    for one in sorted(ids):
        record = resume_cost.app_record_of(one)
        if record and record.get('cwd'):
            return record['cwd']
    return None
