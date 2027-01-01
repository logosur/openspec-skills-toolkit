"""R10 of recover-hung-supervisor: what a stop writes is not activity. Synthetic machine only."""
import importlib
import json
import os
import shutil
import tempfile
import time
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces.test_work_role import library

stopped, record = (importlib.import_module(f'{library().__name__}.{name}')
                   for name in ('stopped', 'recovery.record'))

HUNG_S = 90 * 60
IDS = ['local_sup', 'cli-sup']


class StoppedAfterAStopTest(unittest.TestCase):
    def setUp(self):
        self.tmp = os.path.realpath(tempfile.mkdtemp(prefix='recovery-stopped-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.now = time.time()
        self.transcript = os.path.join(self.tmp, 'cli-sup.jsonl')
        patches = [mock.patch.dict(os.environ, {'SUPERVISOR_LOCK_HOME': os.path.join(self.tmp, 'home')}),
                   mock.patch.object(stopped, 'identity', return_value=(IDS, self.tmp, 'Supervisor')),
                   mock.patch.object(stopped.cold_wake, 'alive', return_value=True),
                   mock.patch.object(stopped.transcripts, 'session_files', return_value=(self.transcript, [])),
                   mock.patch.object(stopped, '_last_call_ts', return_value=None),
                   mock.patch.object(stopped, 'account_transition_at', return_value=None),
                   mock.patch.object(stopped, '_paused_marker', return_value=None)]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)

    def said(self, *rows):
        """The transcript: one record per (seconds ago, type, extra), its file last written at the newest one."""
        with open(self.transcript, 'w') as fh:
            for ago, kind, extra in rows:
                stamp = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(self.now - ago))
                fh.write(json.dumps({'type': kind, 'timestamp': stamp, 'message': {'content': 'x'}, **extra}) + '\n')
        newest = self.now - min(ago for ago, _kind, _extra in rows)
        os.utime(self.transcript, (newest, newest))

    def attempt(self, ordered_ago=120):
        with record.locked() as data:
            rid = record.add(data, {'session': 'local_sup', 'at': self.now - 200, 'project': 'demo'})
            if ordered_ago is not None:
                data['attempts'][rid].update(step='stopped', ordered_at=self.now - ordered_ago)

    def info(self):
        return stopped.stopped_info('local_sup', rows=[], now=self.now)

    def hung_then_stopped(self, *after):
        self.said((HUNG_S, 'assistant', {}), (60, 'user', {}), *after)

    def test_the_record_of_the_stop_does_not_warm_it(self):
        self.attempt()
        self.hung_then_stopped()
        info = self.info()
        self.assertTrue(info['stopped'])
        self.assertAlmostEqual(info['last_activity'], self.now - HUNG_S, delta=2)

    def test_once_the_model_answers_it_is_as_today(self):
        self.attempt()
        self.hung_then_stopped((30, 'assistant', {}))
        self.assertFalse(self.info()['stopped'])

    def test_an_error_of_the_service_is_no_answer(self):
        self.attempt()
        self.hung_then_stopped((30, 'assistant', {'isApiErrorMessage': True}))
        self.assertTrue(self.info()['stopped'])

    def test_an_answer_that_is_not_known_is_cold(self):
        self.attempt()
        self.said((60, 'user', {}))
        self.assertTrue(self.info()['stopped'])

    def test_before_the_order_to_stop_nothing_changes(self):
        self.attempt(ordered_ago=None)
        self.hung_then_stopped()
        self.assertFalse(self.info()['stopped'])

    def test_no_attempt_nothing_changes(self):
        self.hung_then_stopped()
        self.assertFalse(self.info()['stopped'])

    def test_an_unreadable_file_of_attempts_lets_no_transcript_time_count(self):
        os.makedirs(os.path.dirname(record.path()))
        with open(record.path(), 'w') as fh:
            fh.write('{broken')
        self.hung_then_stopped()
        self.assertTrue(self.info()['stopped'])


if __name__ == '__main__':
    unittest.main()
