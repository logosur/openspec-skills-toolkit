"""What a watcher at rest reads: one listing of the app's folders per pass, and no record read again.

The app keeps one record per session and account folder, tens of thousands in all. The watcher runs for hours, so what
it reads again in every pass is what it costs. Counts, never seconds."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

from scripts.toolkit.paths import REPO_ROOT

LIB = REPO_ROOT / 'global/scripts/lib'
ACCOUNTS = ('one', 'two', 'three')

# runs N passes of the readers the watcher uses, over a state nobody touches, and says what was read
DRIVER = '''
import builtins, collections, json, os, sys
sys.path.insert(0, sys.argv[1])
from supervisor import askdue, census, late_answers
app, passes, questions, folder = sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), sys.argv[5]
seen = collections.Counter()
real_scandir, real_open = os.scandir, builtins.open

def scandir(path='.'):
    if str(path).startswith(app + os.sep) and str(path).endswith(os.sep + 'org'):
        seen['listings'] += 1
    return real_scandir(path)

def opened(path, *args, **kw):
    if str(path).startswith(app + os.sep):
        seen['opens'] += 1
    return real_open(path, *args, **kw)

os.scandir, builtins.open = scandir, opened
owner = {'checkout': os.path.dirname(app), 'mailbox': None}
for _ in range(passes):
    census.begin_pass()
    list(census.read_json_files(census.app_glob(), live_only=True))
    list(census.read_json_files(census.app_glob(), live_only=True))
    for n in range(questions):
        item = {'id': f'Q{n}', 'asked_to': 'local_asked' if n % 2 else '0f0f0f0f-0000-0000-0000-000000000000',
                'question': 'x'}
        late_answers.look(item, 0.0, folder)
    askdue.archived_box(owner)
    census.end_pass()
seen['lookups_by_content'] = int('resume_cost' in sys.modules)   # reads every record to find one
print(json.dumps(seen))
'''

# a folder large enough to be kept between passes: (entries seen, folders listed) after each thing that happens to it
KEPT = '''
import json, os, sys
sys.path.insert(0, sys.argv[1])
from supervisor import census
app = sys.argv[2]
census.LISTING_KEPT_MIN = 0
listed, real = [], os.scandir
os.scandir = lambda path='.': (listed.append(path), real(path))[1]
folder = os.path.join(app, 'one', 'org')
record = os.path.join(folder, 'local_asked.json')
def look():
    del listed[:]
    census.begin_pass()
    found = dict(census.listing(os.path.join(app, '*', '*', 'local_*.json')))
    census.end_pass()
    return [len(found), len([p for p in listed if str(p).endswith('org')]), found[record][1]]
out = [look(), look()]
with open(record + '.tmp', 'w') as fh:
    fh.write('{}')
os.rename(record + '.tmp', os.path.join(folder, 'local_new.json'))
out.append(look())
with open(record, 'a') as fh:
    fh.write(' ')
out.append(look())
census.LISTING_KEPT_S = 0
out.append(look())
print(json.dumps(out))
'''

# a conversation that grows: what the second look gives, what a fresh one gives and how many earlier lines it read again
GROWN = '''
import json, os, sys
sys.path.insert(0, sys.argv[1])
from supervisor import human_turns, late_answers
folder = sys.argv[2]
path = os.path.join(folder, 'aaaaaaaa.jsonl')
def use(tool, name, args):
    return {'type': 'assistant', 'timestamp': '2027-01-01T10:00:00Z', 'message': {'role': 'assistant', 'content': [
        {'type': 'tool_use', 'id': tool, 'name': name, 'input': args}]}}
def result(tool, **extra):
    part = {'type': 'tool_result', 'tool_use_id': tool, 'content': 'x', 'is_error': bool(extra.pop('failed', False))}
    return {'type': 'user', 'timestamp': '2027-01-01T10:01:00Z', 'message': {'role': 'user', 'content': [part]}, **extra}
def add(*records):
    with open(path, 'a') as fh:
        fh.write(''.join(json.dumps(one, separators=(',', ':')) + chr(10) for one in records))
old = []
real = human_turns.iter_lines_reverse
def counted(*args, **kw):
    for line in real(*args, **kw):
        old.append(line) if kw.get('end') else None
        yield line
human_turns.iter_lines_reverse = counted
asked = {'questions': [{'question': 'Which one?', 'options': []}]}
add(*[use(f'b{n}', 'Bash', {'command': 'ls'}) for n in range(50)], use('t1', 'AskUserQuestion', asked))
out = [len(late_answers._held(path, 0.0, folder)['dialogs'])]
add(use('b99', 'Bash', {'command': 'no'}), result('b99', failed=True))
late_answers._held(path, 0.0, folder)
out.append(len(old))
del old[:]
add(result('t1', toolUseResult={'questions': asked['questions'], 'answers': {'Which one?': 'The first'}}))
grown = late_answers._held(path, 0.0, folder)
fresh = late_answers._scan(path, 0.0, None)
print(json.dumps(out + [len(old), grown['dialogs'], fresh['dialogs']]))
'''

# which polls of the watcher look at a session whose conversation is still, with and without something that time makes due
QUIET = '''
import json, os, sys
sys.path.insert(0, sys.argv[1])
from supervisor import reviews
from supervisor.bounded import engine
folder, pending = sys.argv[2], sys.argv[3] == 'pending'
path = os.path.join(folder, 'talk.jsonl')
open(path, 'w').close()
looked = []
def lines_for(row, now, machine, queues):
    looked.append(now)
    if pending:
        queues.setdefault('pending', set()).add(row['cli'])
    return '', []
engine.lines_for, engine.left_behind = lines_for, lambda *args: []
reviews.transcripts.session_files = lambda cli, cwd: (path, [])
quiet = {}
def poll(at):
    reviews.poll({'key': 'k'}, 'owner', [{'id': 'local_a', 'cli': 'c', 'cwd': folder, 'live': False}], now=at, quiet=quiet)
poll(1000.0), poll(1060.0), poll(1000.0 + reviews.QUIET_LOOK_S)
with open(path, 'a') as fh:
    fh.write('more')
poll(1360.0)
print(json.dumps(looked))
'''

# one look of one watcher, in a process of its own: what it had to work out, over what an earlier one left on disk
MINUTE = '''
import json, os, sys
sys.path.insert(0, sys.argv[1])
from supervisor import census, mission_clock, mission_progress, providers, work_steps
folder, transcript, repo = sys.argv[2], sys.argv[3], sys.argv[4]
done = {'classified': 0, 'merges': 0, 'looked_at': 0}
def counting(module, name, key, when=lambda args: True):
    real = getattr(module, name)
    def counted(*args, **kw):
        done[key] += bool(when(args))
        return real(*args, **kw)
    setattr(module, name, counted)
counting(mission_clock, '_wait_command', 'classified')
counting(work_steps, 'git', 'merges', lambda args: 'merge-tree' in args)
work, waited = mission_clock._read_spans(transcript, 4102444800.0)
done['spans'] = [sum(end - start for start, end in work), [[cause, end - start] for start, end, cause in waited]]
done['contained'] = mission_progress._adds_nothing(repo, sys.argv[5], sys.argv[6])
providers.SHARE_S = 60
done['queue'] = providers.heavy_job_state()
census.LISTING_KEPT_MIN = 0
records = os.path.join(folder, 'records')
census.begin_pass()
census.listing(os.path.join(records, '*.json'))
counting(census, '_signature', 'looked_at')
with open(os.path.join(records, 'new.tmp'), 'w') as fh:
    fh.write('{}')
os.rename(os.path.join(records, 'new.tmp'), os.path.join(records, f'new-{os.getpid()}.json'))
census.begin_pass()
census.listing(os.path.join(records, '*.json'))
print(json.dumps(done))
'''


class AtRestTest(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='watcher-rest-'))
        self.addCleanup(lambda: __import__('shutil').rmtree(self.tmp, ignore_errors=True))
        self.app = os.path.join(self.tmp, 'app')
        for account in ACCOUNTS:
            folder = Path(self.app, account, 'org')
            folder.mkdir(parents=True)
            self.record(folder, 'local_asked', False, 'work')
            self.record(folder, 'local_old', True, 'old work')
            self.record(folder, 'local_plain', True, 'more old work')

    def record(self, folder, sid, archived, title):
        (folder / f'{sid}.json').write_text(json.dumps(
            {'sessionId': sid, 'cliSessionId': f'cli-{sid}', 'cwd': self.tmp, 'isArchived': archived, 'title': title,
             'rest': 'x' * 5000}))

    def read(self, passes, questions=4):
        return self.run_driver(DRIVER, self.app, str(passes), str(questions), self.tmp)

    def run_driver(self, driver, *args):
        env = dict(os.environ, HOME=os.path.join(self.tmp, 'home'), PYTHONDONTWRITEBYTECODE='1',
                   SUPERVISOR_LOCK_HOME=os.path.join(self.tmp, 'lock'),
                   SUPERVISOR_SESSIONS_DIR=os.path.join(self.tmp, 'cli'),
                   SUPERVISOR_PROJECTS_DIR=os.path.join(self.tmp, 'projects'),
                   SUPERVISOR_APP_SESSIONS_GLOB=os.path.join(self.app, '*', '*', 'local_*.json'))
        done = subprocess.run([sys.executable, '-c', driver, str(LIB), *args],
                              capture_output=True, text=True, timeout=120, env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_passes_over_an_unchanged_state_read_no_record_again(self):
        two, six = self.read(2), self.read(6)
        self.assertEqual(six['opens'], two['opens'])
        self.assertEqual(six.get('lookups_by_content', 0), 0)

    def test_each_pass_lists_each_account_folder_once_whatever_asks(self):
        for questions in (1, 8):
            two, six = self.read(2, questions), self.read(6, questions)
            self.assertEqual(six['listings'] - two['listings'], 4 * len(ACCOUNTS), f'{questions} questions')

    def test_the_search_for_a_questions_session_opens_no_whole_record_of_another_title(self):
        # live reading: the head of the three records and the open one parsed; the search: the head of the two archived
        self.assertEqual(self.read(1, 0)['opens'], (3 + 1 + 2) * len(ACCOUNTS))

    def test_a_large_folder_is_listed_again_only_when_it_moves_or_after_a_while(self):
        first, still, renamed, in_place, later = self.run_driver(KEPT, self.app)
        self.assertEqual((first[1], still[1], renamed[1]), (len(ACCOUNTS), 0, 1))
        self.assertEqual(renamed[0], first[0] + 1)
        self.assertEqual(in_place[2], first[2])             # a rewrite in place moves no folder
        self.assertEqual(later[2], first[2] + 1)            # and is seen when the listing expires

    def test_a_conversation_that_grew_is_read_from_where_the_last_look_ended(self):
        before, after_another_tool, after_the_answer, grown, fresh = self.run_driver(GROWN, self.tmp)
        self.assertEqual(before, 0)
        self.assertEqual(after_another_tool, 1)             # one earlier line: nothing there is still being looked for
        self.assertEqual(after_the_answer, 3 + 1)           # back to the call of the answered question and no further
        self.assertEqual(grown, fresh)
        self.assertEqual(grown[0]['answers'], ['The first'])

    def test_a_quiet_session_is_looked_at_less_often_and_a_pending_one_every_time(self):
        self.assertEqual(self.run_driver(QUIET, self.tmp, 'quiet'), [1000.0, 1300.0, 1360.0])
        self.assertEqual(self.run_driver(QUIET, self.tmp, 'pending'), [1000.0, 1060.0, 1300.0, 1360.0])

    def test_what_one_watcher_worked_out_the_next_one_does_not(self):
        """Once a minute, in nine processes: the commands of a transcript are told apart once, a merge of two commits is
        tried once, the machine queue is read once, and a folder that moved has only its new files looked at."""
        def git(*args):
            return subprocess.run(['git', '-C', repo, '-c', 'user.name=t', '-c', 'user.email=t@t.test', *args],
                                  check=True, capture_output=True, text=True).stdout.strip()
        repo = os.path.join(self.tmp, 'repo')
        os.makedirs(repo)
        git('init', '-q')
        git('commit', '-q', '--allow-empty', '-m', 'one')
        first = git('rev-parse', 'HEAD')
        git('commit', '-q', '--allow-empty', '-m', 'two')
        records = Path(self.tmp, 'records')
        records.mkdir()
        for n in range(5):
            (records / f'{n}.json').write_text('{}')
        asked = Path(self.tmp, 'asked')
        queue = Path(self.tmp, 'heavy-job')
        queue.write_text(f'#!/bin/sh\necho >> {asked}\necho \'{{"queue": []}}\'\n')
        queue.chmod(0o755)
        transcript = Path(self.tmp, 'talk.jsonl')

        def said(minute, kind, *content):
            return json.dumps({'type': kind, 'timestamp': f'2027-01-01T10:{minute:02d}:00Z',
                               'message': {'content': list(content)}}) + '\n'

        def ran(minute, tool, command):
            return (said(minute, 'assistant', {'type': 'tool_use', 'id': tool, 'name': 'Bash', 'input': {'command': command}})
                    + said(minute + 2, 'user', {'type': 'tool_result', 'tool_use_id': tool, 'content': 'x'}))
        transcript.write_text(ran(0, 'a', 'python3 build.py') + ran(2, 'b', 'cloud-tests wait r1 --timeout 900'))

        def look():
            with unittest.mock.patch.dict(os.environ, SUPERVISOR_HEAVY_JOB=str(queue)):
                return self.run_driver(MINUTE, self.tmp, str(transcript), repo, git('rev-parse', 'HEAD'), first)
        one, two = look(), look()
        self.assertEqual((one['classified'], one['merges'], one['looked_at']), (2, 1, 1))
        self.assertEqual((two['classified'], two['merges'], two['looked_at']), (0, 0, 1))
        self.assertEqual(len(asked.read_text().splitlines()), 1)
        self.assertEqual((one['contained'], two['contained'], two['queue']), (True, True, {'queue': []}))
        self.assertEqual(one['spans'], [120.0, [['cloud', 120.0]]])
        self.assertEqual(two['spans'], one['spans'])
        with transcript.open('a') as fh:
            fh.write(ran(4, 'c', 'cloud-tests wait r2 --timeout 900'))
        grown = look()
        self.assertEqual(grown['classified'], 1)
        self.assertEqual(grown['spans'], [120.0, [['cloud', 240.0]]])


if __name__ == '__main__':
    unittest.main()
