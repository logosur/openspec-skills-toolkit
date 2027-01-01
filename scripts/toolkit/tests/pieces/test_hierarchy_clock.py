"""The clock of each open mission and what it finds (H45 of supervision-hierarchy).

The cases are those of an order that took 14 hours with about 9 of them idle: two usage limits, a short test behind a
long one and a queue that held jobs with a slot free. Synthetic machine only: transcripts, queue, history, cloud ledger
and plan readings are files written here, on a clock the tests give.
"""
import importlib
import json
import os
import sys
import time
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces.test_hierarchy_findings import FindingsBase
from scripts.toolkit.tests.pieces.test_mission_progress import iso
from scripts.toolkit.tests.pieces.test_work_role import library

missions, watch, clock = (importlib.import_module(f'{library().__name__}.{name}')
                          for name in ('missions', 'mission_watch', 'mission_clock'))

MIN = 60


def stamp(epoch):
    return time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(epoch))


class ClockBase(FindingsBase):
    def ago(self, minutes):
        return self.now - minutes * MIN

    def entry(self, minutes, kind, *content, **extra):
        return dict(extra, type=kind, timestamp=stamp(self.ago(minutes)),
                    message={'role': kind, 'content': list(content) or [{'type': 'text', 'text': 'x'}]})

    def busy(self, start, end):
        """Records every four minutes from `start` to `end` minutes ago."""
        return [self.entry(m, 'assistant') for m in range(start, end - 1, -4)]

    def limit(self, minutes, resets):
        return self.entry(minutes, 'assistant', isApiErrorMessage=True, error='rate_limit', apiError='usage_limit_reached',
                          apiErrorParams={'rate_limit_info': {'resetsAt': int(self.ago(resets))}})

    def command(self, minutes, text, call='c1'):
        return self.entry(minutes, 'assistant', {'type': 'tool_use', 'id': call, 'name': 'Bash', 'input': {'command': text}})

    def result(self, minutes, call='c1'):
        return self.entry(minutes, 'user', {'type': 'tool_result', 'tool_use_id': call, 'content': 'ok'})

    def order(self, opened, entries, **fields):
        """A mission opened `opened` minutes ago, carried by a session with this transcript."""
        self.alive('cli-w', 'local_w')
        rec = self.carried('session', 'local_w', host=None, worktree=False, **fields)
        path = os.path.join(self.env['SUPERVISOR_PROJECTS_DIR'], 'demo', 'cli-w.jsonl')
        self.write(path, ''.join(json.dumps(one) + '\n' for one in entries))
        last = max((one['timestamp'] for one in entries), default=stamp(self.now))
        at = time.mktime(time.strptime(last[:19], '%Y-%m-%dT%H:%M:%S')) - time.timezone
        os.utime(path, (at, at))
        record = missions.path_of(self.key, rec['id'])
        with open(record) as fh:
            data = json.load(fh)
        data['opened'] = iso(self.ago(opened))
        data['progress']['at'] = iso(self.ago(opened))
        self.write(record, data)
        return missions.get(self.key, rec['id'])

    def clocked(self, rec, later=0):
        return clock.clock(self.key, rec, self.now + later * MIN)

    def said(self, later=0):
        return [line for line in self.lines(later) if line.startswith('CLOCK')]

    def minutes(self, spans):
        return {cause: round(seconds / MIN) for cause, seconds in spans.items()}


class GapsTest(ClockBase):
    """The two gaps of the order: a limit from minute 800 to 515 ago and another from 400 to 147 ago."""

    def entries(self):
        return [*self.busy(840, 800), self.limit(800, 515), *self.busy(515, 400), self.limit(400, 147),
                *self.busy(147, 0)]

    def test_both_gaps_are_waiting_on_the_usage_limit_and_none_is_lost(self):
        measured = self.clocked(self.order(840, self.entries()))
        self.assertEqual(self.minutes(measured['waiting']), {'usage limit': 538})
        self.assertEqual(measured['lost'], {})
        self.assertAlmostEqual(measured['worked'] / MIN, 840 - 538, delta=2)

    def test_while_the_limit_lasts_the_round_says_it(self):
        rec = self.order(840, self.entries()[:-len(self.busy(147, 0))])
        lines = self.said(-200)
        self.assertEqual(len(lines), 1)
        self.assertIn(f'CLOCK {rec["id"]} stalled usage limit', lines[0])
        self.assertIn('cambia de cuenta', lines[0])

    def test_after_the_reset_the_time_is_lost_from_the_first_minute(self):
        rec = self.order(400, [*self.busy(400, 300), self.limit(300, 100)])
        measured = self.clocked(rec)
        self.assertEqual(self.minutes(measured['lost']), {'after usage limit': 100})
        self.assertIn(f'CLOCK {rec["id"]} stalled after usage limit 300 min', self.said()[0])

    def test_a_silence_with_no_reason_is_nobody(self):
        rec = self.order(200, self.busy(200, 120))
        self.assertEqual(self.minutes(self.clocked(rec)['lost']), {'nobody': 120})
        self.assertIn(f'CLOCK {rec["id"]} stalled nobody 120 min', self.said()[0])

    def test_a_mission_without_a_date_is_counted_from_what_its_session_did(self):
        rec = self.order(200, self.busy(200, 120))
        for opened in (None, '1970-01-01T00:02:00+00:00'):
            measured = self.clocked(dict(rec, opened=opened))
            self.assertEqual(self.minutes(measured['lost']), {'nobody': 120}, opened)
            self.assertEqual(round(measured['worked'] / MIN), 80)
        self.assertEqual(self.clocked(dict(rec, opened=None, carrier=None))['lost'], {})

    def test_with_a_step_of_the_ladder_due_the_clock_names_that_one(self):
        rec = self.order(200, self.busy(200, 120))
        lines = [line for line in self.lines() if rec['id'] in line and not line.startswith('ORDER')]
        self.assertEqual(len(lines), 2)
        step = lines[0].split()[2]
        self.assertIn(f'`MISSION {rec["id"]} {step}`', lines[1])

    def test_it_closes_only_when_the_order_moves(self):
        rec = self.order(200, self.busy(200, 120))
        found = watch.news(self.key, self.now)
        watch.mark(self.key, found, self.now)
        self.assertTrue(any(rec['id'] in line for line in self.said(60)))
        rec = self.order_again([*self.busy(200, 120), *self.busy(4, 0)])
        self.assertFalse(any(line.startswith('CLOCK') and 'stalled' in line for line in self.said()))

    def order_again(self, entries):
        path = os.path.join(self.env['SUPERVISOR_PROJECTS_DIR'], 'demo', 'cli-w.jsonl')
        self.write(path, ''.join(json.dumps(one) + '\n' for one in entries))

    def test_a_long_command_is_work_and_a_wait_command_names_what_it_waits_for(self):
        entries = [self.command(180, 'python3 build.py'), self.result(120),
                   self.command(119, '~/.claude/scripts/cloud-tests wait r1 --timeout 900', 'c2'), self.result(60, 'c2'),
                   *self.busy(60, 0)]
        measured = self.clocked(self.order(180, entries))
        self.assertEqual(self.minutes(measured['waiting']), {'cloud': 59})

    def test_the_share_of_waiting_passes_the_limit(self):
        rec = self.order(840, self.entries())
        lines = self.said()
        self.assertEqual(len(lines), 1)
        self.assertIn(f'CLOCK {rec["id"]} waiting 64% (usage limit)', lines[0])

    def test_an_approval_only_he_can_give_is_said_at_once(self):
        rec = self.order(20, self.busy(20, 0))
        script = os.path.join(os.path.dirname(__file__), '../../../../global/scripts/ask-queue')
        patch = mock.patch.dict(os.environ, {'ASK_QUEUE_BIN': os.path.realpath(script)})
        patch.start()
        self.addCleanup(patch.stop)
        queue = watch.providers.ask_queue_module()
        path = queue.queue_path(queue.project_root(self.repo))
        self.write(path, json.dumps({'id': 'q1', 'ts': iso(self.ago(1)), 'status': 'open',
                                     'blocks': f'mission {rec["id"]}: the store upload'}) + '\n')
        self.assertIn(f'CLOCK {rec["id"]} approval q1', self.said()[0])

    def test_the_report_carries_worked_and_lost_minutes_with_the_cause(self):
        self.order(400, [*self.busy(400, 300), self.limit(300, 100)], )
        line = clock.report_lines(self.key, self.now)[0]
        self.assertIn('100 min trabajando', line)
        self.assertIn('200 esperando (usage limit 200)', line)
        self.assertIn('100 perdidos (after usage limit 100)', line)


class QueueTest(ClockBase):
    def queue(self, waiting_min, free=0, label='unit tests', holder_min=60):
        state = {'slot_count': 2, 'free_effective': free, 'admission': {'reason': None, 'text': None},
                 'jobs': [{'label': 'whole suite', 'cwd': self.repo, 'pid': os.getpid(), 'slots': [0],
                           'started_ts': self.ago(holder_min), 'project': 'demo'}],
                 'queue': [{'label': label, 'cwd': self.repo, 'pid': os.getpid(), 'queued': iso(self.ago(waiting_min)),
                            'position': 1}], 'light': {}}
        script = os.path.join(self.tmp, 'fake-heavy-job')
        self.write(script, f'#!{sys.executable}\nprint({json.dumps(state)!r})\n')
        os.chmod(script, 0o755)
        patch = mock.patch.dict(os.environ, {'SUPERVISOR_HEAVY_JOB': script})
        patch.start()
        self.addCleanup(patch.stop)

    def history(self, label, minutes):
        events = [{'event': 'queued', 'job': 'j1', 't': self.ago(500), 'label': label},
                  {'event': 'admitted', 'job': 'j1', 't': self.ago(500), 'label': label},
                  {'event': 'ended', 'job': 'j1', 't': self.ago(500) + minutes * MIN, 'code': 0}]
        path = os.path.join(self.tmp, 'history.jsonl')
        self.write(path, ''.join(json.dumps(one) + '\n' for one in events))
        patch = mock.patch.dict(os.environ, {'HEAVY_JOB_HISTORY': path})
        patch.start()
        self.addCleanup(patch.stop)

    def test_the_queue_is_read(self):
        self.queue(waiting_min=10)
        self.assertEqual(watch.providers.heavy_job_state()['queue'][0]['label'], 'unit tests')

    def test_a_short_test_behind_a_long_one(self):
        self.queue(waiting_min=10)
        self.history('unit tests', 2)
        line = self.said()[0]
        self.assertIn('CLOCK queue', line)
        self.assertIn('«unit tests» lleva 10 min esperando para 2 min de trabajo', line)
        self.assertIn('«whole suite»', line)
        self.assertIn('--short', line)

    def test_a_wait_shorter_than_its_work_says_nothing(self):
        self.queue(waiting_min=10)
        self.history('unit tests', 60)
        self.assertEqual(self.said(), [])

    def test_a_slot_free_with_jobs_waiting(self):
        self.queue(waiting_min=12, free=1)
        line = self.said()[0]
        self.assertIn('CLOCK queue', line)
        self.assertIn('hueco libre', line)

    def test_a_queued_cloud_run_behind_the_time_its_suite_takes(self):
        runs = {'old': {'run': 'old', 'state': 'done', 'suite': 'unit', 'dispatched': self.ago(300),
                        'finished': self.ago(298)},
                'new': {'run': 'new', 'state': 'queued', 'suite': 'unit', 'queued_at': self.ago(30)}}
        folder = os.path.join(self.tmp, 'cloud-state')
        os.makedirs(folder)
        self.write(os.path.join(folder, 'demo.json'),
                   {'common': os.path.realpath(os.path.join(self.repo, '.git')), 'runs': runs})
        patch = mock.patch.dict(os.environ, {'CLOUD_TESTS_STATE': folder})
        patch.start()
        self.addCleanup(patch.stop)
        line = self.said()[0]
        self.assertIn('CLOCK queue', line)
        self.assertIn('nube «unit» lleva 30 min esperando para 2 min de trabajo', line)


class PaceTest(ClockBase):
    def readings(self, rows):
        import resume_calibration
        import resume_cost
        folder = os.path.join(self.tmp, 'resume')
        os.makedirs(folder, exist_ok=True)
        patch = mock.patch.object(resume_cost, 'state_dir', return_value=folder)
        patch.start()
        self.addCleanup(patch.stop)
        self.write(resume_calibration.readings_path(), ''.join(
            json.dumps({'at': self.ago(ago), 'account': 'a', 'window': 'five_hour', 'utilization': used,
                        'resets_at': iso(self.ago(-resets))}) + '\n' for ago, used, resets in rows))

    def setUp(self):
        super().setUp()
        clock.calibration()             # puts scripts/lib on the path

    def test_the_window_would_be_used_up_before_it_resets(self):
        self.order(10, self.busy(10, 0))
        self.readings([(40, 40, 180), (0, 60, 180)])
        line = self.said()[0]
        self.assertIn('CLOCK pace five_hour', line)
        self.assertIn('60 %', line)
        self.assertIn('30 %/h', line)

    def test_a_pace_that_lasts_says_nothing(self):
        self.order(10, self.busy(10, 0))
        self.readings([(40, 10, 180), (0, 12, 180)])
        self.assertEqual(self.said(), [])

    def test_a_reading_too_old_says_so(self):
        self.order(10, self.busy(10, 0))
        self.readings([(200, 40, 100), (180, 45, 100)])
        self.assertIn('CLOCK pace unknown', self.said()[0])
        found = watch.news(self.key, self.now)
        watch.mark(self.key, found, self.now)
        with open(self.lock_file) as fh:
            owner = json.load(fh)
        self.assertNotIn('pace unknown', watch.stop_block(owner, 'local_sup', self.now))

    def test_the_developer_reads_what_was_not_moved_in_plain_words(self):
        rec = self.order(200, self.busy(200, 120), )
        found = [one for one in watch.findings(self.key, self.now) if one.kind == 'CLOCK']
        self.assertEqual([watch._undone(self.key, one) for one in found], [f'no movió «{rec["goal"]}»'])


if __name__ == '__main__':
    unittest.main()
