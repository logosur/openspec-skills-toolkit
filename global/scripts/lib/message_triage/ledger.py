"""The ledger of orders, only read, through its command (MT26; D11). Without it, or when it fails, nothing changes.

The command and its output come from the configuration (`ledger_command`): JSON, a list of requests or an object with one
under `requests` or `orders`, each with `id`, `text` and `delivered`."""
import json
import subprocess

from . import store

TIMEOUT = 3
MOST = 20


def open_requests(command, project):
    """The open requests that were delivered to the session, [] without a ledger."""
    if not command:
        return []
    try:
        done = subprocess.run(list(command), capture_output=True, text=True, timeout=TIMEOUT, cwd=project or None,
                              stdin=subprocess.DEVNULL)
        data = json.loads(done.stdout) if done.returncode == 0 else None
        if isinstance(data, dict):
            data = data.get('requests', data.get('orders'))
        if not isinstance(data, list):
            raise ValueError('not a list of requests')
    except (OSError, ValueError, TypeError, subprocess.SubprocessError) as exc:
        store.event('error', where='ledger', error=type(exc).__name__)
        return []
    return [one for one in data if isinstance(one, dict) and one.get('text') and one.get('delivered') is not False][:MOST]


def identifier(requests, message):
    """The identifier of the order that this message is, when the ledger has it."""
    mine = ' '.join(message.split()).casefold()
    for one in requests:
        text = ' '.join(str(one['text']).split()).casefold()
        if text and (text in mine or mine in text):
            return str(one.get('id') or '')
    return ''
