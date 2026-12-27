"""What hooks/actions-launch-gate and scripts/actions-launch share: the config piece, the state folder and the check that a
session has loaded the GitHub Actions skill."""
import glob
import json
import os
from datetime import datetime

from toolkit_config import load_checked

# Failures of the runner or the network that a second launch of the same commit may get past. A bare «timeout» is not here:
# a job that runs out of time is a failure to diagnose.
TRANSIENT = [
    r'runner has received a shutdown signal', r'lost communication with the server', r'runner .*(?:went offline|not acquired)',
    r'ECONNRESET|ETIMEDOUT|EAI_AGAIN|ENOTFOUND', r'connection (?:reset|refused|timed out)', r'could not resolve host',
    r'temporary failure in name resolution', r'TLS handshake timeout', r'(?:HTTP|status|error)[^\n]{0,20}\b(?:429|50[0234])\b',
    r'\b50[234] (?:bad gateway|service unavailable|gateway time-?out)', r'rate limit exceeded', r'no space left on device']
DEFAULTS = {
    'enabled': False,
    'skill': 'expert-ci-cd-github-actions',
    'preflight': '~/.claude/scripts/github-actions-preflight',
    'check_timeout_min': 90,
    'check_valid_h': 24,
    'find_run_s': 60,
    'transient_patterns': TRANSIENT,
}


def config():
    return load_checked('actions-launch', DEFAULTS)


def preflight_installed(settings):
    return os.access(os.path.expanduser(settings['preflight']), os.X_OK)


def in_force(settings):
    """Launches are controlled: the machine turned it on and has the preflight tool, without which nothing could be launched."""
    return settings['enabled'] and preflight_installed(settings)


def state_dir():
    return os.path.expanduser('~/.claude/state/actions-launch')


def now_iso():
    return datetime.now().astimezone().isoformat(timespec='seconds')


def append(name, line):
    """Add a line to a log of the state folder. A log that cannot be written changes no decision."""
    try:
        os.makedirs(state_dir(), exist_ok=True)
        with open(os.path.join(state_dir(), name), 'a', encoding='utf-8') as handle:
            handle.write(line.replace('\n', ' ') + '\n')
    except OSError:
        pass


def skill_installed(skill):
    return os.path.isfile(os.path.expanduser(f'~/.claude/skills/{skill}/SKILL.md'))


def loads_skill(path, skill):
    """True when the transcript at `path` holds a `Skill` call for `skill` that came back without error, or its typed
    `/skill` command."""
    calls, name = set(), skill.encode()
    typed = f'<command-name>/{skill}</command-name>'
    try:
        with open(path, 'rb') as handle:
            for line in handle:
                if name not in line and not (calls and b'"tool_result"' in line):
                    continue
                try:
                    record = json.loads(line)
                    content = (record.get('message') or {}).get('content')
                except (ValueError, AttributeError):
                    continue
                items = [{'type': 'text', 'text': content}] if isinstance(content, str) else content
                for item in items if isinstance(items, list) else []:
                    if not isinstance(item, dict):
                        continue
                    if record.get('type') == 'assistant' and item.get('type') == 'tool_use' and item.get('name') == 'Skill' \
                            and str((item.get('input') or {}).get('skill') or '').lstrip('/').split(':')[-1] == skill:
                        calls.add(item.get('id'))
                    elif record.get('type') == 'user' and item.get('type') == 'tool_result':
                        if item.get('tool_use_id') in calls and not item.get('is_error'):
                            return True
                    elif record.get('type') == 'user' and str(item.get('text') or '').lstrip().startswith('<command-') \
                            and typed in item['text']:
                        return True
    except OSError:
        pass
    return False


def caller_transcript(payload):
    """The transcript of who makes a tool call: the subagent's own when the call is of one, else the session's."""
    path, agent = payload.get('transcript_path'), payload.get('agent_id')
    if not isinstance(path, str):
        return ''
    if not agent:
        return path
    folder = os.path.join(os.path.splitext(path)[0], 'subagents')
    return os.path.join(folder, f'agent-{str(agent).removeprefix("agent-")}.jsonl')


def session_transcripts(session):
    """The transcripts of a session id, those of its subagents included: a script cannot tell which of them called it."""
    root = os.path.expanduser('~/.claude/projects')
    name = glob.escape(session)
    return glob.glob(f'{root}/*/{name}.jsonl') + glob.glob(f'{root}/*/{name}/subagents/agent-*.jsonl')
