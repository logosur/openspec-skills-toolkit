"""What is missing in the `mailbox` and `stores` configuration (design D1, D3, D5 of access-setup-assistant).

Computed from the merged config values and `stat` calls only: no key or credentials file is opened here, and an item
carries the dotted name of a setting and why it counts as missing, never a configured value or file content.
"""
from __future__ import annotations

import json

from . import output, settings

SKIP_RECORD = '~/.claude/state/access-setup/skipped.json'
KNOWN_BACKENDS = ('imap', 'local', 'connector')
PROVIDERS = ('play', 'ios')
PIECES = ('mailbox', 'stores')
IOS_IDS = ('key_id', 'issuer_id')


def item(setting: str, why: str) -> dict:
    """WHY is one of unset, placeholder, file_missing, invalid_config."""
    return {'setting': setting, 'why': why}


def backends_of(entry: dict) -> list[str]:
    """The backends of an account entry: the listed ones, else those it has a section for, else the local store."""
    given = entry.get('backends')
    if not isinstance(given, list):
        present = [name for name in KNOWN_BACKENDS if isinstance(entry.get(name), dict)]
        given = ['connector'] if 'connector' in present else (present or ['local'])
    return list(dict.fromkeys(str(name).strip().lower() for name in given))


def usable_account(entry: object) -> bool:
    return isinstance(entry, dict) and not settings.has_placeholder(entry)


def usable_app(entry: object) -> bool:
    return isinstance(entry, dict) and entry.get('provider') in PROVIDERS and not settings.has_placeholder(entry)


def why_unset(value: object) -> str:
    """Why a setting that counts as not set does so."""
    return 'placeholder' if settings.has_placeholder(value) else 'unset'


def _why_path(value: object) -> str | None:
    """What blocks a setting that names a file, or None when something exists at that path."""
    if settings.has_placeholder(value) or not value:
        return why_unset(value)
    return 'file_missing' if settings.is_absent(settings.expand(value)) else None


def _section(parent: dict, key: str) -> dict:
    return parent[key] if isinstance(parent.get(key), dict) else {}


def placeholder_items(table: str, name: str, entry: object) -> list[dict]:
    """One item per value of the entry TABLE.NAME that is still a placeholder."""
    return [item(setting, 'placeholder') for setting in settings.placeholder_fields(entry, f'{table}.{name}')]


def _table_items(config: dict, key: str, usable, invalid: bool) -> list[dict]:
    """The items of the `accounts` or `apps` table itself: nothing usable in it, then every unfilled placeholder."""
    table = config.get(key)
    entries = _section(config, key)
    items = []
    if not any(usable(entry) for entry in entries.values()):
        items.append(item(key, 'invalid_config' if invalid else why_unset(table)))
    for name, entry in sorted(entries.items()):
        items += placeholder_items(key, name, entry)
    return items


def mailbox_items(config: dict, invalid: bool = False) -> list[dict]:
    items = _table_items(config, 'accounts', usable_account, invalid)
    for name, entry in sorted(_section(config, 'accounts').items()):
        # an account with a second backend is never "not configured" for imap: another one may answer
        if not usable_account(entry) or backends_of(entry) != ['imap']:
            continue
        imap = _section(entry, 'imap')
        if not str(imap.get('host') or '').strip():
            items.append(item(f'accounts.{name}.imap.host', 'unset'))
        why = _why_path(str(imap.get('credentials_file') or '').strip())
        if why:
            items.append(item(f'accounts.{name}.imap.credentials_file', why))
    return items


def stores_items(config: dict, invalid: bool = False) -> list[dict]:
    items = _table_items(config, 'apps', usable_app, invalid)
    apps = _section(config, 'apps')
    for alias, app in sorted(apps.items()):
        if not isinstance(app, dict) or app.get('id'):
            continue
        provider = app.get('provider')
        if provider in PROVIDERS or settings.has_placeholder(provider):
            items.append(item(f'apps.{alias}.id', 'unset'))
    wanted = [app['provider'] for app in apps.values() if usable_app(app)]
    for provider in PROVIDERS:
        if provider not in wanted:
            continue
        section = _section(config, provider)
        if provider == 'ios':
            items += [item(f'ios.{field}', why_unset(section.get(field))) for field in IOS_IDS
                      if not section.get(field) or settings.has_placeholder(section.get(field))]
        why = _why_path(section.get('key_file'))
        if why:
            items.append(item(f'{provider}.key_file', why))
    return items


_ITEMS = {'mailbox': mailbox_items, 'stores': stores_items}


def missing_items(piece: str, config: dict, invalid: bool = False) -> list[dict]:
    """The missing items of PIECE for the merged CONFIG; INVALID when a layer's piece file could not be read."""
    return _ITEMS[piece](config if isinstance(config, dict) else {}, invalid)


def check(piece: str) -> list[dict]:
    """The missing items of PIECE as configured on this machine."""
    config, problem = settings.load(piece, {})
    return missing_items(piece, config, problem is not None)


def skip_record() -> dict:
    """The pieces whose setup was skipped, {piece: date}. A record that cannot be read is no record."""
    try:
        with open(settings.expand(SKIP_RECORD), encoding='utf-8') as handle:
            data = json.load(handle)
    except (OSError, ValueError, RecursionError):
        return {}
    return data if isinstance(data, dict) else {}


def not_configured_document(piece: str, missing: list[dict]) -> dict:
    return {'missing': [item(m['setting'], m['why']) for m in missing], 'not_configured': True, 'piece': piece,
            'setup': f'access-setup {piece}', 'skipped': piece in skip_record()}


def report(piece: str, missing: list[dict]):
    """The command cannot run because MISSING is not configured: one JSON line on stdout (with or without --json), one
    human line on stderr, exit 5. A skipped setup changes only the `skipped` field: the code is never silenced."""
    output.print_json(not_configured_document(piece, missing))
    what = ', '.join(f'{m["setting"]} ({m["why"]})' for m in missing)
    output.fail(piece, output.NOT_CONFIGURED,
                f'not configured: {what}; run `access-setup {piece}`, or `access-setup {piece} --skip`')
