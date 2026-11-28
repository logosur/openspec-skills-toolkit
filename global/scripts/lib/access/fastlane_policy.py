"""What `stores fastlane` may ask of fastlane (design D7 and D8 of access-setup-assistant). Pure: no I/O.

An allow-list that writes the command itself. The caller's words are parsed into one of six operations and the
argument list is built from validated values only: no caller word reaches fastlane any other way. Production can be
read and never written; there is no lane, no submission and no passthrough. Anything not recognised is refused.
"""
from __future__ import annotations

import re
import unicodedata
from typing import NamedTuple

PLAY, IOS = 'play', 'ios'
TESTING_TRACKS = frozenset(('internal', 'alpha', 'beta'))
READ_TRACKS = TESTING_TRACKS | {'production'}
RELEASE_STATUSES = frozenset(('completed', 'draft'))
DEFAULT_RELEASE_STATUS = 'completed'
SUFFIXES = {'aab': '.aab', 'apk': '.apk', 'mapping': '.txt'}      # the parameters that name a file of the caller
USAGE_LINE = 'usage: stores fastlane APP OPERATION [key:value ...]'

_DIGITS = re.compile(r'[0-9]+')                                   # ASCII only, never \d
_APP_ID = re.compile(r'[A-Za-z][A-Za-z0-9_-]*(\.[A-Za-z0-9_-]+)+')
_ANY = None                                                       # a file path: any value that passes the common rules


class Operation(NamedTuple):
    provider: str
    required: dict        # key -> the exact set of values, a compiled pattern, or _ANY
    optional: dict


_READ = Operation(PLAY, {'track': READ_TRACKS}, {})
OPERATIONS = {
    'track_version_codes': _READ,
    'track_release_names': _READ,
    'upload': Operation(PLAY, {'track': TESTING_TRACKS},
                        {'aab': _ANY, 'apk': _ANY, 'mapping': _ANY, 'release_status': RELEASE_STATUSES}),
    'promote': Operation(PLAY, {'from': TESTING_TRACKS, 'to': TESTING_TRACKS, 'version_code': _DIGITS},
                         {'release_status': RELEASE_STATUSES}),
    'testflight_build_number': Operation(IOS, {}, {}),
    'app_store_build_number': Operation(IOS, {}, {}),
}


class Usage(Exception):
    """Too few words: exit 2."""


class Refused(Exception):
    """A request outside the allow-list: exit 6. The message names what was refused."""


class Request(NamedTuple):
    app: str
    operation: str
    provider: str
    values: dict          # parameter -> value, as typed


def _blank_or_unprintable(value: str) -> bool:
    return not value or any(ch.isspace() or unicodedata.category(ch) == 'Cc' for ch in value)


def _accepts(rule, value: str) -> bool:
    if rule is _ANY:
        return True
    if isinstance(rule, frozenset):
        return value in rule
    return rule.fullmatch(value) is not None


def parse(words) -> Request:
    """The request in WORDS (what follows `stores fastlane`), or Refused, or Usage."""
    words = list(words)
    for word in words:
        if word.startswith('-'):
            raise Refused(f'option "{word}": no option is accepted')
    if len(words) < 2:
        raise Usage(USAGE_LINE)
    app, name, parameters = words[0], words[1], words[2:]
    if name not in OPERATIONS:
        raise Refused(f'operation "{name}" is not one of {", ".join(OPERATIONS)}')
    operation = OPERATIONS[name]
    rules = {**operation.required, **operation.optional}
    values: dict[str, str] = {}
    for word in parameters:
        key, colon, value = word.partition(':')           # the first colon only
        if not colon or key not in rules:
            raise Refused(f'"{word}" is not a parameter of {name}')
        if key in values:
            raise Refused(f'"{word}": {key} is given twice')
        if _blank_or_unprintable(value):
            raise Refused(f'"{word}": the value of {key} is empty or holds a space or a control character')
        if not _accepts(rules[key], value):
            raise Refused(f'"{word}" is not an allowed value of {key} for {name}')
        values[key] = value
    for key in operation.required:
        if key not in values:
            raise Refused(f'{name} without {key}:')
    if name == 'upload' and ('aab' in values) == ('apk' in values):
        raise Refused('upload takes exactly one of aab: and apk:')
    if name == 'promote' and values['from'] == values['to']:
        raise Refused(f'promote from and to the same track "{values["to"]}"')
    return Request(app, name, operation.provider, values)


def valid_app_id(app_id: object) -> bool:
    """A dotted identifier: what a package name or a bundle id from the config must be."""
    return isinstance(app_id, str) and _APP_ID.fullmatch(app_id) is not None


_PLAY_READS = {'track_version_codes': 'google_play_track_version_codes',
               'track_release_names': 'google_play_track_release_names'}
_IOS_READS = {'testflight_build_number': 'latest_testflight_build_number',
              'app_store_build_number': 'app_store_build_number'}
# Everything `supply` uploads unless told not to: the public listing and its images come first.
_SKIP_LISTING = ('--skip_upload_metadata', 'true', '--skip_upload_changelogs', 'true',
                 '--skip_upload_images', 'true', '--skip_upload_screenshots', 'true')


def arguments(request: Request, app_id: str, files: dict) -> list[str]:
    """The fastlane argument list of REQUEST (design D8). APP_ID comes from the config; FILES maps each file
    parameter of the request to the absolute path to pass."""
    name, values = request.operation, request.values
    if name in _PLAY_READS:
        return ['run', _PLAY_READS[name], f'package_name:{app_id}', f'track:{values["track"]}']
    if name in _IOS_READS:
        return ['run', _IOS_READS[name], f'app_identifier:{app_id}']
    status = values.get('release_status', DEFAULT_RELEASE_STATUS)
    if name == 'upload':
        kind = 'aab' if 'aab' in values else 'apk'
        argv = ['supply', '--package_name', app_id, '--track', values['track'], f'--{kind}', files[kind],
                '--release_status', status,
                '--skip_upload_aab', 'false' if kind == 'aab' else 'true',
                '--skip_upload_apk', 'false' if kind == 'apk' else 'true', *_SKIP_LISTING]
        return argv + (['--mapping', files['mapping']] if 'mapping' in values else [])
    if name == 'promote':
        return ['supply', '--package_name', app_id, '--track', values['from'], '--track_promote_to', values['to'],
                '--version_code', values['version_code'], '--track_promote_release_status', status,
                '--skip_upload_aab', 'true', '--skip_upload_apk', 'true', *_SKIP_LISTING]
    raise Refused(f'operation "{name}" has no argument list')      # never a default command
