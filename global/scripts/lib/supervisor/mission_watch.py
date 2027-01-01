"""What the root of a project has to hear about its missions (supervision-hierarchy, H7, H8, H16, H25).

The root is the session that holds the lock of the whole project.
"""
from . import lock as lock_mod, settings


def watches_as_root(project, session):
    """True when `session` holds the lock of the whole project and the hierarchy applies there. The supervisor of a scope
    is not the root."""
    if not session or project.get('subproject') or not settings.hierarchy_on(project.get('checkout')):
        return False
    return (lock_mod.Store().read(project['key']) or {}).get('session_id') == session
