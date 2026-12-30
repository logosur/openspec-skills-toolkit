"""Which tool calls change something (MT10), and which are never held (MT13)."""
import os
import re
import tempfile

from supervisor import shell_writes

FILE_TOOLS = {'Write': 'file_path', 'Edit': 'file_path', 'MultiEdit': 'file_path', 'NotebookEdit': 'notebook_path'}
TASK_TOOLS = {'mcp__ccd_session__start_session': 'prompt', 'mcp__ccd_session__hand_off_to_session': 'remaining_plan'}
GIT_STATE = ('MERGE_HEAD', 'rebase-merge', 'rebase-apply', 'CHERRY_PICK_HEAD', 'REVERT_HEAD')
# a command with one of these is never held, whatever else it does
_RELEASE = re.compile(
    r'\bgit\b[^;&|\n]*?\s(?:merge|rebase|cherry-pick|revert|push)(?=\s|$)'
    r'|(?:^|[;&|(\n]|\b(?:make|run|ddev|composer|bash|sh)\s)[ \t]*[^\s;&|]*deploy[^\s;&|]*(?=\s|$|[;&|)])')


def shell_command(tool, tool_input):
    """The command line of a tool that runs one, else None."""
    if tool in ('Bash', 'Monitor') or (tool.startswith('mcp__') and tool.endswith('__run_in_terminal')):
        command = tool_input.get('command')
        return command if isinstance(command, str) else ''
    return None


def checkout_of(path):
    """(folder of the checkout, its git directory) that `path` is in, or (None, None)."""
    here = os.path.realpath(path)
    while True:
        dot = os.path.join(here, '.git')
        if os.path.isdir(dot):
            return here, dot
        if os.path.isfile(dot):
            try:
                with open(dot, encoding='utf-8') as fh:
                    pointed = fh.read().partition('gitdir:')[2].strip()
            except OSError:
                pointed = ''
            return here, os.path.join(here, pointed) if pointed else None
        if here == os.path.dirname(here):
            return None, None
        here = os.path.dirname(here)


def mid_operation(folder):
    gitdir = checkout_of(folder)[1] if folder else None
    return bool(gitdir) and any(os.path.exists(os.path.join(gitdir, name)) for name in GIT_STATE)


def inside(path, folder):
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def exempt(path, scratch):
    """True for a path whose writing is not an acting call: an OpenSpec change, the scratch folder, a temporary file
    outside every checkout, a device."""
    real = os.path.realpath(path)
    if '/openspec/changes/' in real or real.startswith('/dev/'):
        return True
    if scratch and inside(real, os.path.realpath(scratch)):
        return True
    return inside(real, os.path.realpath(tempfile.gettempdir())) and checkout_of(real)[0] is None


def acting(tool, tool_input, cwd, scratch):
    """{'paths': changed files that count, 'commits': bool} of a call that changes something, else None."""
    if not isinstance(tool_input, dict):
        return None
    cwd = cwd if isinstance(cwd, str) else os.getcwd()
    paths, commits = [], False
    if tool in FILE_TOOLS:
        path = tool_input.get(FILE_TOOLS[tool])
        paths = [os.path.join(cwd, path)] if isinstance(path, str) and path else []
    elif tool in TASK_TOOLS:
        return {'paths': [], 'commits': False} if tool_input.get(TASK_TOOLS[tool]) else None
    else:
        command = shell_command(tool, tool_input)
        if not command or _RELEASE.search(command):
            return None
        found = shell_writes.changes(command, cwd)
        paths, commits = found.paths, bool(found.commits)
    paths = [one for one in paths if not exempt(one, scratch)]
    if not paths and not commits:
        return None
    if any(mid_operation(folder) for folder in [cwd] + [os.path.dirname(one) for one in paths]):
        return None
    return {'paths': paths, 'commits': commits}
