"""Check paired, task-scoped usage-watch measurements locally. Never call a model or read a transcript."""
import argparse
import json
import re
from pathlib import Path

CALLS = ('main', 'subagent', 'advisor', 'total')
TOKENS = ('in', 'cw5', 'cw1h', 'cr', 'out')


def counters(data, keys):
    if not isinstance(data, dict) or set(data) != set(keys):
        raise ValueError('missing or unexpected counters')
    if not all(type(n) is int and n >= 0 for n in data.values()):
        raise ValueError('invalid count')
    return data


def validate(run):
    if not isinstance(run, dict) or run.get('complete') is not True or run.get('passed') is not True:
        raise ValueError('incomplete or failed run')
    for key in ('case', 'result', 'environment', 'run'):
        if not isinstance(run.get(key), str) or not run[key].strip():
            raise ValueError('missing comparison identity')
    if not isinstance(run.get('tree'), str) or not re.fullmatch('[0-9a-f]{40}', run['tree']):
        raise ValueError('missing tree')
    if type(run.get('elapsed_ms')) is not int or run['elapsed_ms'] <= 0:
        raise ValueError('missing elapsed time')
    calls = counters(run.get('calls'), CALLS)
    tokens = counters(run.get('tokens'), TOKENS)
    if calls['total'] != sum(calls[k] for k in CALLS[:-1]) or bool(calls['total']) != bool(sum(tokens.values())):
        raise ValueError('inconsistent accounting')


def compare(before, after):
    for run in (before, after):
        validate(run)
    if before['run'] == after['run'] or any(before[k] != after[k] for k in ('case', 'result', 'environment')):
        raise ValueError('runs are not comparable')
    delta = {group: {k: after[group][k] - n for k, n in before[group].items()} for group in ('tokens', 'calls')}
    delta['elapsed_ms'] = after['elapsed_ms'] - before['elapsed_ms']
    delta['total_tokens'] = sum(delta['tokens'].values())
    delta['excluding_cache_reads'] = delta['total_tokens'] - delta['tokens']['cr']
    return delta


def evidence(pair):
    """An explicit savings assertion in a contract needs reproducible, anonymised totals."""
    if not isinstance(pair, dict) or set(pair) != {'before', 'after'}:
        raise ValueError('savings require before and after measurements')
    delta = compare(pair['before'], pair['after'])
    if delta['total_tokens'] >= 0:
        raise ValueError('no token savings in the supplied pair')
    if delta['excluding_cache_reads'] > 0:
        raise ValueError('mixed result: fewer total tokens but more input, writes and output combined')
    return {key: pair[key]['tree'] for key in pair} | {'delta': delta}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('before', type=Path)
    parser.add_argument('after', type=Path)
    args = parser.parse_args(argv)
    try:
        delta = compare(*(json.loads(p.read_text(encoding='utf-8')) for p in (args.before, args.after)))
    except (ValueError, OSError):
        print('UNVERIFIED: need two complete, comparable measurements')
        return 2
    print(json.dumps(delta, sort_keys=True))
    return 0 if delta['total_tokens'] < 0 else 1


if __name__ == '__main__':
    raise SystemExit(main())
