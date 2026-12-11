"""Read-only survey of what the app writes around a compaction in main transcripts.

Usage: python3 -I compaction_survey.py [N]   (N most recently modified main transcripts, default 40)

It opens `~/.claude/projects/*/*.jsonl` read-only and prints aggregates only: no path, no session id, no text.
For each `compact_boundary` system record and the `isCompactSummary` user record after it, it measures how many lines
apart they are, how much older the summary's stamp is than the boundary's, whether any stamped record before the
boundary is newer than it, and whether the summaries of one file keep increasing.
"""
import glob
import json
import os
import sys
from datetime import datetime


def stamp(value):
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()
    except ValueError:
        return None


def quantiles(values):
    values = sorted(values)
    if not values:
        return None
    return {'n': len(values), 'min': round(values[0], 1), 'p50': round(values[len(values) // 2], 1),
            'p90': round(values[int(len(values) * 0.9)], 1), 'max': round(values[-1], 1)}


def survey(limit):
    paths = [p for p in glob.glob(os.path.expanduser('~/.claude/projects/*/*.jsonl')) if os.path.getsize(p) > 0]
    paths.sort(key=os.path.getmtime, reverse=True)
    out = {'transcripts_read': 0, 'transcripts_with_compactions': 0, 'boundaries': 0, 'summaries': 0,
           'summary_without_boundary_before': 0, 'boundary_without_summary_after': 0, 'boundary_without_timestamp': 0,
           'summary_parent_is_its_boundary': 0, 'sidechain_boundaries_or_summaries': 0,
           'summary_older_than_previous_summary': 0, 'summary_older_than_previous_boundary': 0,
           'record_before_boundary_newer_than_it': 0, 'summary_newer_than_its_boundary': 0,
           'assistant_between_boundary_and_summary': 0}
    lines_apart, lag, lag_buckets = [], [], {'>0s': 0, '>60s': 0, '>300s': 0, '>3600s': 0}
    for path in paths[:limit]:
        out['transcripts_read'] += 1
        found = False
        boundary = None              # (line index, stamp, uuid, newest stamp read before it)
        newest = None                # newest stamp of any record other than a summary, in file order
        previous_summary = previous_boundary = None
        try:
            handle = open(path, 'rb')
        except OSError:
            continue
        with handle:
            for index, line in enumerate(handle):
                if b'"timestamp"' not in line and b'"compact_boundary"' not in line \
                        and b'"isCompactSummary"' not in line:
                    continue
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(rec, dict):
                    continue
                at = stamp(rec.get('timestamp'))
                if rec.get('type') == 'system' and rec.get('subtype') == 'compact_boundary':
                    found = True
                    out['boundaries'] += 1
                    out['sidechain_boundaries_or_summaries'] += rec.get('isSidechain') is True
                    out['boundary_without_timestamp'] += at is None
                    out['boundary_without_summary_after'] += boundary is not None
                    if at is not None and newest is not None and newest > at:
                        out['record_before_boundary_newer_than_it'] += 1
                    boundary = (index, at, rec.get('uuid'))
                elif rec.get('type') == 'user' and rec.get('isCompactSummary') is True:
                    out['summaries'] += 1
                    out['sidechain_boundaries_or_summaries'] += rec.get('isSidechain') is True
                    if boundary is None:
                        out['summary_without_boundary_before'] += 1
                    else:
                        lines_apart.append(index - boundary[0])
                        out['summary_parent_is_its_boundary'] += rec.get('parentUuid') == boundary[2]
                        if boundary[1] is not None and at is not None:
                            delta = boundary[1] - at
                            lag.append(delta)
                            out['summary_newer_than_its_boundary'] += delta < 0
                            for key, edge in (('>0s', 0), ('>60s', 60), ('>300s', 300), ('>3600s', 3600)):
                                lag_buckets[key] += delta > edge
                        if previous_summary is not None and at is not None and at < previous_summary:
                            out['summary_older_than_previous_summary'] += 1
                        if previous_boundary is not None and at is not None and at < previous_boundary:
                            out['summary_older_than_previous_boundary'] += 1
                        previous_boundary = boundary[1]
                    previous_summary = at if at is not None else previous_summary
                    boundary = None
                    continue
                if boundary is not None and rec.get('type') == 'assistant' and rec.get('isSidechain') is not True:
                    out['assistant_between_boundary_and_summary'] += 1
                if at is not None:
                    newest = at if newest is None else max(newest, at)
        out['transcripts_with_compactions'] += found
    out['lines_from_boundary_to_summary'] = quantiles(lines_apart)
    out['boundary_minus_summary_s'] = quantiles(lag)
    out['boundary_minus_summary_buckets'] = lag_buckets
    return out


if __name__ == '__main__':
    print(json.dumps(survey(int(sys.argv[1]) if len(sys.argv) > 1 else 40), indent=1))
