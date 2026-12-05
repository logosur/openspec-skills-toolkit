"""Session recycling, measuring: what each recycle of the last days cost and saved (`recycle --report`).

Reads only what already exists: the markers (the newest recycle of each session), the history logs (the older ones, with
only their role, trigger and context before) and the transcripts of the sessions after their clear. It never writes.
"""
import glob
import json
import os
import re
import time
from datetime import datetime

from . import ctxread, recycle, titles, transcripts, util

CALLS = 20
APPLIED_LINE = re.compile(r'^(\S+) recycle applied (\S+) role=(\S+) trigger=(\S+) ctx=(\d+)')


def calls_after(path, since, limit=CALLS):
    """The contexts of the first `limit` main-chain assistant calls of the transcript from `since` on."""
    out = []
    try:
        with open(path, 'rb') as handle:
            for line in handle:
                if b'"usage"' not in line:
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(rec, dict) or rec.get('isSidechain') is True or rec.get('type') != 'assistant' \
                        or (rec.get('message') or {}).get('model') == '<synthetic>':
                    continue
                stamp = util.parse_ts(rec.get('timestamp'))
                tokens = ctxread._usage_tokens(rec)
                if tokens is None or stamp is None or stamp < since:
                    continue
                out.append(tokens)
                if len(out) >= limit:
                    break
    except OSError:
        return []
    return out


def _iso(stamp):
    return datetime.fromtimestamp(stamp).astimezone().isoformat(timespec='seconds')


def _entry(sid, marker, now):
    applied, cleared, picked = (util.num(marker.get(k)) for k in ('applied_at', 'cleared_at', 'picked_up_at'))
    entry = {'session': sid, 'role': marker.get('role'), 'trigger': marker.get('trigger'),
             'ctx_before': marker.get('ctx_before'), 'applied_at': _iso(applied) if applied else None,
             'cleared': cleared is not None, 'picked_up': picked is not None,
             'pickup_delay_s': int(picked - cleared) if picked is not None and cleared is not None else None,
             'ctx_first_after': None, 'ctx_mean_after': None, 'calls_after': 0,
             'declined': marker.get('declined_at') is not None, 'error': marker.get('error') or None}
    if cleared is None:
        return entry
    record = titles.app_records([sid]).get(sid) or {}
    cli = record.get('cliSessionId') if isinstance(record.get('cliSessionId'), str) else None
    path = transcripts.session_files(cli, record.get('cwd'))[0] if cli else None
    if path:
        contexts = calls_after(path, cleared - 60 if cli != marker.get('cli_before') else cleared)
        if contexts:
            entry.update(ctx_first_after=contexts[0], ctx_mean_after=int(sum(contexts) / len(contexts)),
                         calls_after=len(contexts))
    return entry


def _logged(since, known):
    """Older recycles that only the history logs remember: role, trigger and context before."""
    out = []
    for path in sorted(glob.glob(os.path.join(glob.escape(os.path.join(util.home(), 'history')), '*.log'))):
        try:
            with open(path) as handle:
                lines = handle.readlines()
        except OSError:
            continue
        for line in lines:
            found = APPLIED_LINE.match(line)
            stamp = util.parse_ts(found.group(1)) if found else None
            if not found or stamp is None or stamp < since:
                continue
            sid = found.group(2)
            if any(s == sid and abs(stamp - applied) < 5 for s, applied in known):
                continue
            out.append({'session': sid, 'role': found.group(3), 'trigger': found.group(4), 'ctx_before': int(found.group(5)),
                        'applied_at': _iso(stamp), 'cleared': None, 'picked_up': None, 'pickup_delay_s': None,
                        'ctx_first_after': None, 'ctx_mean_after': None, 'calls_after': 0, 'declined': None, 'error': None,
                        'source': 'log'})
    return out


def report(days=7, now=None):
    now = time.time() if now is None else now
    since = now - days * 86400
    entries, known = [], []
    for path in sorted(glob.glob(os.path.join(glob.escape(recycle.marker_dir()), '*.json'))):
        sid = os.path.basename(path)[:-5]
        marker = util.read_json(path, {})
        applied = util.num(marker.get('applied_at')) if isinstance(marker, dict) else None
        if applied is None or applied < since:
            continue
        known.append((sid, applied))
        entries.append(_entry(sid, marker, now))
    entries.extend(_logged(since, known))
    return {'days': days, 'recycles': entries}


def cmd_report(args):
    days = args.days if args.days is not None else 7
    data = report(days)
    if args.json:
        print(json.dumps(data, indent=2, sort_keys=True))
        return 0
    for e in data['recycles']:
        print(f'{e["applied_at"]} {e["session"]} {e["role"]} {e["trigger"]} ctx_before={e["ctx_before"]} '
              f'ctx_first_after={e["ctx_first_after"]} ctx_mean_after={e["ctx_mean_after"]} pickup_delay_s={e["pickup_delay_s"]}')
    if not data['recycles']:
        print(f'NONE no recycle in the last {days:g} days')
    return 0
