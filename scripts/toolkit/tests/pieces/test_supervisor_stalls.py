"""WAITLOOP: a session whose own thread only waits (supervisor/stalls.py). Its agents: test_supervisor_reviews.py.

The transcripts are synthetic: a wait cut into pieces of three minutes, as a session writes it when each command is
bounded, so the transcript never goes quiet and only the lack of progress gives it away."""
import json
import os
import re
import time

from scripts.toolkit.tests.pieces.test_supervisor_waits import JOB_ID
from scripts.toolkit.tests.pieces.test_supervisor_waits_signal import SignalBase

POLL = "timeout 175 bash -c 'until curl -sf http://demo.test; do sleep 5; done'"
CAPTURE = 'timeout 900 bash capture.sh trial | tail -30'


class StallBase(SignalBase):
    def setUp(self):
        super().setUp()
        self.projects = self.mkdir('projects')
        self.env['SUPERVISOR_PROJECTS_DIR'] = self.projects
        self.heavy = {'queue': [], 'slots': []}
        self.fake_heavy = os.path.join(self.tmp, 'heavy-job')
        self.write(self.fake_heavy, f'#!/bin/sh\ncat {self.tmp}/heavy.json\n')
        os.chmod(self.fake_heavy, 0o755)
        self.env['SUPERVISOR_HEAVY_JOB'] = self.fake_heavy
        self.set_heavy()
        self.calls = 0
        self.main_transcript([(0.1, None, 'text', 'los ayudantes siguen')])

    # ------------------------------------------------------------ the machine queue

    def set_heavy(self, queue=(), slots=()):
        self.write(os.path.join(self.tmp, 'heavy.json'), json.dumps({'queue': list(queue), 'slots': list(slots)}))

    def queued(self, pid, **extra):
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime(self.now - 600))
        return dict({'position': 7, 'pid': pid, 'label': 'demo capture', 'queued': stamp}, **extra)

    # ------------------------------------------------------------ transcripts

    def stamp(self, minutes_ago):
        at = self.now - minutes_ago * 60
        return time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(at)) + '.%03dZ' % (at % 1 * 1000)

    def records(self, events):
        """Transcript lines of `events`: (minutes ago, minutes it took or None while it runs, tool, input[, result])."""
        out = []
        for ago, took, tool, value, *result in events:
            if tool == 'text':
                out.append((ago, 'assistant', [{'type': 'text', 'text': value}]))
                continue
            self.calls += 1
            call = f'toolu_{self.calls}'
            args = {'command': value} if tool == 'Bash' else value
            out.append((ago, 'assistant', [{'type': 'tool_use', 'id': call, 'name': tool, 'input': args}]))
            if took is not None:
                out.append((ago - took, 'user', [dict({'type': 'tool_result', 'tool_use_id': call, 'content': 'ok'},
                                                      **(result[0] if result else {}))]))
        out.sort(key=lambda r: -r[0])
        return ''.join(json.dumps({'type': kind, 'timestamp': self.stamp(ago),
                                   'message': {'role': kind, 'content': items}}) + '\n' for ago, kind, items in out)

    def folder(self):
        return os.path.join(self.projects, re.sub(r'[^A-Za-z0-9-]', '-', self.repo_dir))

    def place(self, path, events):
        self.write(path, self.records(events))
        last = self.now - min(max(0, ago - (took or 0)) for ago, took, *_ in events) * 60
        os.utime(path, (last, last))
        return path

    def main_transcript(self, events):
        return self.place(os.path.join(self.folder(), 'cli-a.jsonl'), events)

    def agent(self, name, events, **meta):
        base = os.path.join(self.folder(), 'cli-a', 'subagents', f'agent-{name}')
        path = self.place(base + '.jsonl', events)
        self.write(base + '.meta.json', json.dumps(dict({'description': f'pieza {name}'}, **meta)))
        return path

    def waiting(self, since=20, last=POLL):
        """An edit `since` minutes ago, then waits of three minutes one after another, the last one still running."""
        events, ago = [(since, 0.1, 'Edit', {'file_path': '/x/a.py'})], since - 0.2
        while ago > 3:
            events += [(ago, 2.9, 'Bash', POLL)]
            ago -= 3
        return events + [(ago, None, 'Bash', last)]

    # ------------------------------------------------------------ running the detector

    def poll(self, minutes=0, rows=None):
        rows = rows or [{'id': 'local_a', 'cli': 'cli-a', 'cwd': self.repo_dir, 'live': True, 'transcript': None}]
        return self.py('''
            from supervisor import stalls
            result = stalls.poll({'key': 'demo'}, 'local_sup', %r, NOW + %r * 60)
            ''' % (rows, minutes))

    def running(self, pid, command, child=None, **kw):
        self.add_wait(pid, self.cli_pid, command, cwd=self.repo_dir, **kw)
        if child:
            self.add_proc(child, pid, ['python3', 'heavy-job', 'run', '--kind', 'e2e'], age=600)


class WatcherTest(StallBase):
    def stalled(self, lines):
        return [l for l in lines if l.startswith('WAITLOOP')]

    def test_a_session_that_only_waits_wakes_the_supervisor_once(self):
        self.main_transcript(self.waiting(20))
        self.running(101, POLL, age=60)
        line, = self.stalled(self.watch())
        self.assertIn('WAITLOOP local_a main', line)
        self.assertIn('sin avance desde las ' + time.strftime('%H:%M', time.localtime(self.now - 19.9 * 60)), line)
        self.assertIn('until curl', line)
        self.assertEqual(self.stalled(self.watch(timeout='1')), [])       # re-armed: the same episode is not told again

    def test_a_line_that_did_not_come_out_is_due_again(self):
        self.main_transcript(self.waiting(40))
        self.running(101, POLL, age=60)
        rows = [{'id': 'local_a', 'cli': 'cli-a', 'cwd': self.repo_dir, 'live': True, 'transcript': None}]
        said = self.py('''
            from supervisor import stalls, told
            poll = lambda: len(stalls.poll({'key': 'demo'}, 'local_sup', %r, NOW))
            with told.deferring([]):   # a round that prints nothing: what it kept to save is dropped
                lost = poll()
            result = [lost, poll(), poll()]
            ''' % (rows,))
        self.assertEqual(said, [1, 1, 0])

    def test_a_thread_seen_at_work_by_one_poll_is_told_when_it_stops(self):
        self.main_transcript([(1, None, 'Edit', {'file_path': '/x/a.py'})])
        self.running(101, POLL, age=60)
        self.assertEqual(self.poll(), [])
        self.main_transcript(self.waiting(20))
        self.assertIn('WAITLOOP local_a main', self.poll(16)[0])

    def test_the_agents_listing_gives_the_last_progress(self):
        self.agent('waits', self.waiting(20))
        self.agent('writes', [(5, 0.1, 'Write', {'file_path': '/x/b.py'}), (0.5, None, 'Read', {'file_path': '/x'})])
        self.running(101, POLL, age=60)
        out = self.cli_run('waits', '--agents', '--dir', self.repo_dir).stdout.splitlines()
        by_name = {l.split(' ')[2]: l for l in out if ' agent-' in l}
        self.assertTrue(by_name['agent-waits'].startswith('WAITLOOP'), out)
        self.assertTrue(by_name['agent-writes'].startswith('ACTIVE'), out)
        self.assertIn('hace 4 min: Write', by_name['agent-writes'])
        self.assertEqual(out[-1].split(' ')[:3], ['agents:', '2', 'live'])


class StalledTest(StallBase):
    def test_a_queue_is_a_wait_and_is_named(self):
        self.main_transcript(self.waiting(20, CAPTURE))
        self.running(101, CAPTURE, child=102, age=120)
        self.set_heavy(queue=[self.queued(102)])
        line, = self.poll()
        self.assertIn('en cola de heavy-job (puesto 7, «demo capture», 10 min en cola)', line)

    def test_a_long_command_still_in_the_queue_is_a_wait(self):
        self.main_transcript([(25, 0.1, 'Edit', {}), (24, None, 'Bash', CAPTURE)])
        self.running(101, CAPTURE, child=102, age=24 * 60)
        self.set_heavy(queue=[self.queued(102)])
        self.assertEqual(len(self.poll()), 1)

    def test_a_detached_job_in_the_queue_is_a_wait(self):
        wait = f'heavy-job wait {JOB_ID} --timeout 170'
        self.main_transcript(self.waiting(20, wait))
        self.running(101, wait, age=60)
        self.add_job(state='queued')
        self.assertIn(f'cola de heavy-job (trabajo {JOB_ID})', self.poll()[0])

    def test_a_new_episode_is_told_again(self):
        self.main_transcript(self.waiting(20))
        self.running(101, POLL, age=60)
        self.assertEqual((len(self.poll()), self.poll(5)), (1, []))
        self.now += 60 * 60
        self.main_transcript(self.waiting(20))
        self.assertEqual(len(self.poll()), 1)

    def test_a_job_that_never_got_its_turn_is_not_progress(self):
        refused = {'is_error': True, 'content': 'Exit code 75\nheavy-job: no slot'}
        self.main_transcript([(30, 0.1, 'Edit', {}), (29, 14, 'Bash', 'heavy-job run --max-wait 800 --kind e2e -- x', refused)]
                   + self.waiting(14)[1:])
        self.running(101, POLL, age=60)
        self.assertEqual(len(self.poll()), 1)


class NoAlarmTest(StallBase):
    def test_a_long_test_that_really_runs(self):
        self.main_transcript(self.waiting(40, CAPTURE))
        self.running(101, CAPTURE, child=102, age=35 * 60)
        holder = {'pid': 103, 'wrapper_pid': 102, 'mode': 'run', 'label': 'demo capture'}
        self.set_heavy(slots=[{'slot': 0, 'held': True, 'holder': holder}])
        self.assertEqual(self.poll(), [])
        self.set_heavy()                       # it ended a moment ago: the agent has had no time to do anything yet
        self.assertEqual(self.poll(1), [])
        self.assertEqual(self.poll(14), [])

    def test_waiting_for_a_test_launched_in_the_background_before_the_last_edit(self):
        self.main_transcript([(40, 0.1, 'Bash', 'python3 -m demo.suite', {'content': 'Command running in background with ID: b1'})]
                   + self.waiting(20))
        self.running(101, 'python3 -m demo.suite', age=40 * 60)
        self.running(102, POLL, age=60)
        self.assertEqual(self.poll(), [])

    def test_waiting_for_a_detached_job_that_runs(self):
        wait = f'heavy-job wait {JOB_ID} --timeout 170'
        self.main_transcript(self.waiting(40, wait))
        self.running(101, wait, age=60)
        self.add_job(state='running')
        self.assertEqual(self.poll(), [])

    def test_a_cloud_run_asked_by_its_status(self):
        ask = 'sleep 178; cloud-tests status | grep e152'
        self.main_transcript(self.waiting(20, ask))
        self.running(101, ask, age=60)
        key = self.py('from supervisor import projects\nresult = projects.resolve(%r)["key"]' % self.repo_dir)
        runs = {'20261201-101500-e152': 'sent', '20261201-101600-aaaa': 'queued'}
        self.set_cloud(runs, key=key)
        self.assertEqual(self.poll(), [])                       # it runs in the cloud: a long test, not a wait
        runs['20261201-101500-e152'] = 'queued'
        self.set_cloud(runs, key=key)
        self.assertIn('en cola de la nube (20261201-101500-e152)', self.poll(16)[0])

    def test_its_agents_are_not_judged_here(self):
        self.agent('w', self.waiting(20))
        self.assertEqual(self.poll(), [])

    def test_a_session_that_writes_between_its_waits(self):
        self.main_transcript(self.waiting(40) + [(8, 0.1, 'Write', {'file_path': '/x/c.py'})])
        self.running(101, POLL, age=60)
        self.assertEqual(self.poll(), [])
        self.main_transcript(self.waiting(40) + [(8, 0.1, 'Bash', 'git commit -qm x')])
        self.assertEqual(self.poll(), [])

    def test_a_session_that_only_reads(self):
        self.main_transcript([(30, 0.1, 'Edit', {})] + [(ago, 0.5, 'Read', {}) for ago in range(25, 1, -1)]
                   + [(1, None, 'Bash', 'grep -rn demo .')])
        self.assertEqual(self.poll(), [])

    def test_a_session_in_a_dialog(self):
        self.main_transcript(self.waiting(40)[:-1] + [(2, None, 'AskUserQuestion', {'questions': []})])
        self.assertEqual(self.poll(), [])

    def test_a_session_that_waits_for_its_agents(self):
        self.main_transcript(self.waiting(40))
        self.agent('w', [(2, 0.1, 'Edit', {}), (1, None, 'Read', {})])
        self.running(101, POLL, age=60)
        self.assertEqual(self.poll(), [])
        os.remove(os.path.join(self.folder(), 'cli-a', 'subagents', 'agent-w.jsonl'))
        self.assertEqual(self.poll(5), [])     # they ended a moment ago: a whole window starts again
        self.assertIn('WAITLOOP local_a main', self.poll(16)[0])


class KindTest(StallBase):
    def test_what_counts_as_work(self):
        commands = {
            POLL: 'wait', 'sleep 100; tail -3 out.log': 'wait', f'heavy-job wait {JOB_ID} --timeout 170': 'wait',
            'make all && sleep 5': 'work', 'python3 build.py': 'work', "sed -i 's/a/b/' x": 'work', 'git commit -m x': 'work',
            "cat > x.py <<'E'\nprint(1)\nE": 'work', 'heavy-job run --kind tests -- pytest a': 'work',
            'git status --short': 'read', 'grep -rn a . 2>/dev/null | head': 'read',
            'heavy-job status --json | python3 -c "import json"': 'read'}
        got = self.py('''
            from supervisor import stalls
            result = [stalls.kind_of('Bash', {'command': c}, 180)[0] for c in %r]
            ''' % list(commands))
        self.assertEqual(dict(zip(commands, got)), commands)

    def test_a_share_over_one_is_refused(self):
        got = self.py('''
            from supervisor import settings
            result = [settings.watchdog_value('stall_wait_share', {'stall_wait_share': v}) for v in (0.5, 1.2, 0)]
            ''')
        self.assertEqual(got, [0.5, 0.6, 0.6])
