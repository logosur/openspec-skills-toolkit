"""A stand-in for `resume-approval` that the callers' tests point SUPERVISOR_RESUME_APPROVAL at (change
resume-cost-approval). It records every call and answers what the test wrote into its verdict file, so a caller's
behaviour on WAIT, DENIED and GRANT is tested without the ledger, the estimates or any real session.

    fake = FakeApproval(directory)
    fake.verdicts({'local_a': ['WAIT', 'tokens', {'tokens': 400000, 'pct': 8, 'project': 'p'}], 'local_b': ['DENIED', 'denied']})   # others: GRANT
    fake.approved([{'target': 'local_a', 'text': '...', 'batch': 'b1', 'project': 'proj'}])
    fake.wakes([{'session': 'local_q', 'batch': 'b1', 'project': 'proj', 'cwd': '/p', 'text': '...', 'requested_at': 1.0}])
    fake.config(nothing_left=['b1'])   # `wake --refresh` finds nothing to decide in these batches
    os.environ['SUPERVISOR_RESUME_APPROVAL'] = fake.path
    fake.calls()   # [{'args': [...], 'texts': {...}}]
"""
import json
import os
import sys

SCRIPT = """#!{python}
import json, sys, time
args = sys.argv[1:]
state = {dir!r}
def load(name, default):
    try:
        return json.load(open(state + '/' + name))
    except (OSError, ValueError):
        return default
call = {{'args': args}}
for flag in ('--texts-file', '--text-file'):
    if flag in args:
        try:
            call['texts'] = json.load(open(args[args.index(flag) + 1])) if flag == '--texts-file' else open(args[args.index(flag) + 1]).read()
        except (OSError, ValueError):
            pass
open(state + '/calls.jsonl', 'a').write(json.dumps(call) + '\\n')
config = load('config.json', {{}})
if config.get('crash'):
    sys.exit(3)
if config.get('garbage'):
    print('not json')
    sys.exit(0)
if args[0] == 'admit':
    flags = ('--source', '--text-file', '--texts-file', '--json', '--peek', '--now')
    targets = []
    for a in args[args.index('--target') + 1:]:
        if a.startswith('--'):
            break
        targets.append(a)
    verdicts = load('verdicts.json', {{}})
    rows = []
    for t in targets:
        verdict, reason, *more = verdicts.get(t, ['GRANT', 'below threshold'])
        row = {{'target': t, 'verdict': verdict if verdict != 'BELOW' else 'GRANT below threshold', 'reason': reason}}
        row.update(more[0] if more else {{}})   # figures: tokens, pct, project
        rows.append(row)
    print(json.dumps({{'enabled': config.get('enabled', True), 'results': rows}}))
    sys.exit(0 if all(r['verdict'].startswith('GRANT') for r in rows) else 75)
if args[0] == 'desk':
    print(config.get('desk', ''), end='')
    sys.exit(0)
if args[0] == 'approved':
    print(json.dumps({{'enabled': config.get('enabled', True), 'approved': load('approved.json', [])}}))
    sys.exit(0)
if args[0] == 'wake':
    owed = load('wakes.json', [])
    if '--done' in args:
        for wake in owed:
            if wake['batch'] == args[args.index('--done') + 1]:
                wake['delivered_at'] = time.time()
        json.dump(owed, open(state + '/wakes.json', 'w'))
        sys.exit(0)
    if '--refresh' in args:
        named = args[args.index('--refresh') + 1:]
        decided = config.get('nothing_left', [])
        owed = [w for w in owed if w['batch'] in named and w['batch'] not in decided]
    print(json.dumps([w for w in owed if '--delivered' in args or not w.get('delivered_at')]))
    sys.exit(0)
sys.exit(2)
"""


class FakeApproval:
    def __init__(self, directory):
        self.dir = os.path.join(directory, 'fake-approval')
        os.makedirs(self.dir, exist_ok=True)
        self.path = os.path.join(self.dir, 'resume-approval')
        with open(self.path, 'w') as fh:
            fh.write(SCRIPT.format(python=sys.executable, dir=self.dir))
        os.chmod(self.path, 0o755)

    def _write(self, name, data):
        with open(os.path.join(self.dir, name), 'w') as fh:
            json.dump(data, fh)

    def verdicts(self, mapping):
        self._write('verdicts.json', mapping)

    def approved(self, rows):
        self._write('approved.json', rows)

    def wakes(self, rows=None):
        """Set the wakes of the open batches (`wake`), or read them back: `--done` stamps their `delivered_at`."""
        if rows is None:
            with open(os.path.join(self.dir, 'wakes.json')) as fh:
                return json.load(fh)
        return self._write('wakes.json', rows)

    def config(self, **values):
        self._write('config.json', values)

    def calls(self):
        try:
            with open(os.path.join(self.dir, 'calls.jsonl')) as fh:
                return [json.loads(line) for line in fh if line.strip()]
        except OSError:
            return []

    def admits(self):
        return [c for c in self.calls() if c['args'][0] == 'admit']
