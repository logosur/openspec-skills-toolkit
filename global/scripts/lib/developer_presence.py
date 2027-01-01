#!/usr/bin/env python3
"""Did the developer write in this Claude session a moment ago? One answer for every command that acts only on his order.

`heavy-job priority` and `project-pause resume` both need proof that he typed in the session that runs the command: a
text in a repository, a message from another session or a notice never counts. The proof is the session's own transcript,
read with the transcript readers of `supervisor-lock` (`session_files`, `last_proven_human_input`), which the caller loads
and passes in. Unknown counts as no.
"""
import os
import time


def ordered_here(module, minutes, cwd=None, session_id=None, now=None):
    """(True, seconds since his message) when the developer wrote in the calling session within `minutes`, else (False,
    why, in Spanish). `module` offers `session_files(session_id, cwd)` and `last_proven_human_input(path, cutoff)`; the
    session is CLAUDE_CODE_SESSION_ID unless `session_id` is given."""
    sid = (session_id if session_id is not None else os.environ.get('CLAUDE_CODE_SESSION_ID', '')).strip()
    if not sid:
        return False, 'no lo pide una sesión de Claude (falta CLAUDE_CODE_SESSION_ID)'
    now = time.time() if now is None else now
    try:
        path = module.session_files(sid, cwd or os.getcwd())[0]
        if not path:
            return False, 'no encuentro la conversación de esta sesión'
        seen = module.last_proven_human_input(path, now - minutes * 60)
    except TimeoutError:
        return False, 'la conversación de esta sesión es demasiado larga para comprobarlo a tiempo'
    except Exception as exc:
        return False, f'no se pudo comprobar ({exc.__class__.__name__}: {exc})'
    if seen is None:
        return False, f'el desarrollador no ha escrito en esta sesión en los últimos {minutes} min'
    return True, int(now - seen)
