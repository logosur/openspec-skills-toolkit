"""The opencode engine's two pure pieces: the event adapter and the private configuration (design D2 and D3 of
`fallback-opencode-engine`).

`opencode run --pure --format json` prints one JSON object per line. `Adapter` reads those lines **as they arrive**,
keeps only counters and the text of the last message, and `finish` turns them into the one result object that the
runner already reads from the Claude CLI (`runner.cli_result`, `credit_refused`, `credential_failure`): `type` `result`,
`is_error`, `api_error_status`, `api_error_type`, `result` and `usage`. Nothing here starts a process, reads a file or
touches the network, so the same lines always give the same object (`adapt` is the whole stream in one call).

What counts as a failure is only what the engine itself reports: an `error` event, a failed exit status, a stall the
launcher declares, or a stream that ends without a final step. Text of the model, of a file or of a command is never
read for a refusal. A line that is not JSON, not an object or of a type this module does not know is counted in
`ignored_lines` and ignored.

`private_config` is the configuration the launcher writes into the run's temporary directory: one provider, closed
permissions, and the credential only as the name of an environment variable.
"""
from __future__ import annotations

import json
import re

TESTED_VERSION = '1.19.6'   # the client the event shapes and the configuration were probed with (`doctor` warns on another)
KEY_ENV = 'FALLBACK_OPENCODE_API_KEY'   # the one variable that holds the credential in the engine's process
PROVIDER_PACKAGE = '@ai-sdk/openai-compatible'
SCHEMA = 'https://opencode.ai/config.json'

EVENT_TYPES = ('step_start', 'text', 'tool_use', 'step_finish', 'error')
FINAL_REASON = 'stop'   # the `reason` of the last `step_finish` of a run that ended by itself
TEXT_MAX = 1 << 20   # characters of the last message kept (its end, where a result line is)
LINE_MAX = 8 << 20   # bytes of one line read; a longer one is dropped unread
MESSAGE_MAX = 2000
TYPE_MAX = 200
STALL_KINDS = ('start', 'stall')


def parse_version(text) -> str | None:
    """The version the client printed for `--version`: its first line, when it is a dotted number (an optional
    pre-release or build suffix kept). Anything else, including a banner or an error, is None."""
    line = text.strip().splitlines()[0].strip() if isinstance(text, str) and text.strip() else ''
    return line if re.fullmatch(r'v?\d+\.\d+\.\d+[0-9A-Za-z.+-]{0,40}', line) else None


# ------------------------------------------------------------------------------------------------- the adapter

def _count(value) -> int:
    """A token count as the sum may use it: a whole number of zero or more, else 0."""
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else 0


def _status(value):
    """An HTTP status as a number, or None: the engine writes it as a number; a string of digits is read as one."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _error_type(body):
    """The provider's own error type: `error.type` of its answer body, which opencode keeps as a string that is parsed
    when it is JSON (a body that is not JSON, or has no such field, has no type)."""
    if isinstance(body, str):
        try:
            body = json.loads(body)
        except ValueError:
            return None
    error = body.get('error') if isinstance(body, dict) else None
    kind = error.get('type') if isinstance(error, dict) else None
    return kind[:TYPE_MAX] if isinstance(kind, str) and kind.strip() else None


class Adapter:
    """One run's events, fed line by line. Memory is the counters, the last error and the text of the last message
    (at most `TEXT_MAX` characters): it does not grow with the stream."""

    def __init__(self):
        self.lines = 0           # non-empty lines read
        self.ignored = 0         # lines that were not an event this module knows
        self._message = None     # the id of the message whose text is held
        self._text = ''
        self._final = False      # the last thing that happened was a step that ended with `FINAL_REASON`
        self._error = None       # the last `error` event: {'status', 'type', 'message'}
        self._usage = None       # None until a `step_finish` carries tokens

    # -- reading

    def feed(self, line) -> None:
        """One line of the engine's output, with or without its newline. Never raises."""
        if isinstance(line, bytes):
            if len(line) > LINE_MAX:
                self.lines += 1
                self.ignored += 1
                return
            line = line.decode('utf-8', errors='replace')
        elif len(line) > LINE_MAX:
            self.lines += 1
            self.ignored += 1
            return
        line = line.strip()
        if not line:
            return
        self.lines += 1
        try:
            event = json.loads(line)
        except ValueError:
            self.ignored += 1
            return
        kind = event.get('type') if isinstance(event, dict) else None
        if kind not in EVENT_TYPES:
            self.ignored += 1
            return
        part = event.get('part') if isinstance(event.get('part'), dict) else {}
        if kind == 'step_start':
            self._final = False
            self._message, self._text = part.get('messageID'), ''
        elif kind == 'text':
            self._on_text(part)
        elif kind == 'step_finish':
            self._final = part.get('reason') == FINAL_REASON
            self._on_tokens(part.get('tokens'))
        elif kind == 'error':
            self._on_error(event.get('error'))
        # `tool_use` is a known event with nothing to keep: what a tool printed is never read

    def _on_text(self, part: dict) -> None:
        text = part.get('text')
        if not isinstance(text, str):
            return
        message = part.get('messageID')
        if message != self._message:
            self._message, self._text = message, ''
        self._text = ((self._text + '\n' + text) if self._text else text)[-TEXT_MAX:]

    def _on_tokens(self, tokens) -> None:
        if not isinstance(tokens, dict):
            return
        cache = tokens.get('cache') if isinstance(tokens.get('cache'), dict) else {}
        # the parts, never `total`, which already adds the cache and the reasoning
        step = {'input': _count(tokens.get('input')), 'output': _count(tokens.get('output')),
                'reasoning': _count(tokens.get('reasoning')), 'cache_read': _count(cache.get('read')),
                'cache_write': _count(cache.get('write')), 'steps': 1}
        if self._usage is None:
            self._usage = dict.fromkeys(step, 0)
        for key, value in step.items():
            self._usage[key] += value

    def _on_error(self, error) -> None:
        error = error if isinstance(error, dict) else {}
        data = error.get('data') if isinstance(error.get('data'), dict) else {}
        message = data.get('message') if isinstance(data.get('message'), str) else error.get('message')
        if not isinstance(message, str) or not message.strip():
            name = error.get('name') if isinstance(error.get('name'), str) else 'unknown'
            message = f'opencode reported an error ({name})'
        self._error = {'status': _status(data.get('statusCode')), 'type': _error_type(data.get('responseBody')),
                       'message': message.strip()[:MESSAGE_MAX]}

    # -- the result

    def finish(self, exit_status, stalled=None, limit_s=None) -> dict:
        """The result object once the engine has ended or been stopped. `exit_status` is the engine's own (None when it
        was killed); `stalled` is `start` (no line at all within `start_s`) or `stall` (none for `stall_s` after the
        first), and `limit_s` the limit that was reached, both from the launcher."""
        stalled = stalled if stalled in STALL_KINDS else None
        failed = (self._error is not None or stalled is not None or exit_status != 0 or not self._final)
        result = {'type': 'result', 'subtype': 'error' if failed else 'success', 'is_error': failed}
        if self._error is not None:
            if self._error['status'] is not None:
                result['api_error_status'] = self._error['status']
            if self._error['type'] is not None:
                result['api_error_type'] = self._error['type']
        result['result'] = self._failure_text(exit_status, stalled, limit_s) if failed else self._text
        result['usage'] = dict(self._usage) if self._usage is not None else None
        result['ignored_lines'] = self.ignored
        return result

    def _failure_text(self, exit_status, stalled, limit_s) -> str:
        if self._error is not None:
            return self._error['message']
        if stalled == 'start':
            return f'opencode stalled at the start: no output line within {_seconds(limit_s)} of the start'
        if stalled == 'stall':
            return f'opencode stalled: no output line for {_seconds(limit_s)} after the last one'
        if exit_status not in (0, None):
            return f'opencode exited with status {exit_status} and no error event'
        if exit_status is None:
            return 'opencode was stopped before it finished'
        return 'opencode ended without a final step'


def _seconds(value) -> str:
    return f'{value:g} s' if isinstance(value, (int, float)) and not isinstance(value, bool) else 'the limit'


def adapt(lines, exit_status=0, stalled=None, limit_s=None) -> dict:
    """The result object of a whole stream: `lines` is any iterable of lines (a file, a list)."""
    adapter = Adapter()
    for line in lines:
        adapter.feed(line)
    return adapter.finish(exit_status, stalled, limit_s)


# ------------------------------------------------------------------------------------------ private configuration

def model_for_tier(provider: dict, tier: str = 'main') -> str:
    """The model id a run of `tier` (`main` or `small`) uses: `model_small` for the small tier when it is set, else the
    main `model`."""
    main = (provider.get('model') or '').strip()
    small = (provider.get('model_small') or '').strip()
    return (small or main) if tier == 'small' else main


def model_ref(provider: dict, tier: str = 'main') -> str:
    """The `-m` argument: the provider's name and the model, `<name>/<model>`."""
    return f'{provider["name"]}/{model_for_tier(provider, tier)}'


def permissions(ripgrep: bool = True) -> dict:
    """Closed by default (D5): everything is refused unless listed. Reading, editing, searching, listing and the shell are
    allowed; `glob` and `grep` only when a ripgrep binary is in the sandbox's view. Web access, questions, subagents,
    skills and directories outside the clone are refused, by name as well as by the default."""
    search = 'allow' if ripgrep else 'deny'
    return {'*': 'deny', 'read': 'allow', 'edit': 'allow', 'glob': search, 'grep': search, 'list': 'allow',
            'bash': 'allow', 'webfetch': 'deny', 'websearch': 'deny', 'question': 'deny', 'task': 'deny',
            'skill': 'deny', 'external_directory': 'deny'}


def private_config(provider: dict, tier: str, base_url: str, instructions=None, shell=None, ripgrep: bool = True,
                   key_env: str = KEY_ENV) -> dict:
    """The configuration object of one run (D3): `provider` is the chain entry (with its `name`), `tier` `main` or
    `small`, `base_url` the prefix of `/chat/completions` (`config.wire_base_url`), `instructions` the path of the
    project's instructions at the reviewed commit (omitted when None), `shell` the path of the wrapper every command
    goes through (D4) and `ripgrep` whether a `rg` binary is bound into the sandbox. One provider is defined and enabled,
    and it is both model roles. The credential is only ever `{env:<key_env>}`, never its value. The caller writes the
    object as JSON and names the file in `OPENCODE_CONFIG`."""
    name = provider['name']
    main, small = model_for_tier(provider, 'main'), model_for_tier(provider, 'small')
    used = model_for_tier(provider, tier)
    limit = provider.get('limit') if isinstance(provider.get('limit'), dict) else {}
    context, output = _count(limit.get('context')), _count(limit.get('output'))
    models = {}
    for model in dict.fromkeys((used, main, small)):
        entry = {'name': model, 'tool_call': True}
        if context and output:   # without a window opencode does not compact (D1)
            entry['limit'] = {'context': context, 'output': output}
        models[model] = entry
    config = {
        '$schema': SCHEMA,
        'enabled_providers': [name],
        'model': f'{name}/{used}',
        'small_model': f'{name}/{small}',
        'share': 'disabled', 'autoupdate': False, 'snapshot': False, 'lsp': False, 'formatter': False,
        'mcp': {}, 'plugin': [],
        'permission': permissions(ripgrep),
        'provider': {name: {'npm': PROVIDER_PACKAGE, 'name': name,
                            'options': {'baseURL': base_url, 'apiKey': '{env:%s}' % key_env},
                            'models': models}},
    }
    if instructions:
        config['instructions'] = [instructions]
    if shell:
        config['shell'] = shell
    return config
