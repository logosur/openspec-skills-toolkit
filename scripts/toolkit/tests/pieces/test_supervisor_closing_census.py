"""The closing census of global/scripts/supervisor-lock: which rows are sessions still to close and archive.

A remote access (Remote Control) connection writes a CLI registry record like any session, but it carries no
`hostSessionId` and the app keeps no record of it: the app cannot archive it, so nothing may demand closing it.
"""
import json
import os
import unittest

from scripts.toolkit.tests.pieces import test_supervisor_lock as sl

REMOTE_ID = '00000000-0000-4000-8000-000000000010'


class ClosingCensusTest(sl.Base):
    def setUp(self):
        super().setUp()
        self.repo_path = self.repo('demo-repo')
        self.cli = self.mkdir('cli-sessions')
        self.app = self.mkdir('app-sessions/acct/org')
        self.env.update(SUPERVISOR_SESSIONS_DIR=self.cli,
                        SUPERVISOR_APP_SESSIONS_GLOB=os.path.join(self.tmp, 'app-sessions', '*', '*', 'local_*.json'))
        r = self.run_cli('acquire', '--dir', self.repo_path, '--session', 'local_sup')
        self.assertEqual(r.returncode, 0, r.stderr)

    def write(self, folder, name, record):
        with open(os.path.join(folder, name + '.json'), 'w') as fh:
            json.dump(record, fh)

    def cli_record(self, cli_id, name, entrypoint, **extra):
        """A CLI registry record with a live process (this one), idle since the epoch."""
        self.write(self.cli, cli_id, {'pid': os.getpid(), 'sessionId': cli_id, 'cwd': self.repo_path, 'name': name,
                                      'kind': 'interactive', 'entrypoint': entrypoint, 'status': 'idle',
                                      'bridgeSessionId': 'session_' + name, 'updatedAt': 1000, **extra})

    def remote_access_record(self):
        self.cli_record(REMOTE_ID, 'demo-repo-10', 'sdk-cli', nameSource='derived')

    def app_record(self, local_id, cli_id):
        self.write(self.app, local_id, {'sessionId': local_id, 'cliSessionId': cli_id, 'cwd': self.repo_path,
                                        'title': 'Finished work ' + local_id, 'lastActivityAt': 1000,
                                        'isArchived': False})

    def local_sessions(self):
        """Finished app sessions: one with its process, one without, one whose app record is not there (yet)."""
        self.app_record('local_live', 'cli-live')
        self.cli_record('cli-live', 'live', 'claude-desktop', hostSessionId='local_live')
        self.app_record('local_gone', 'cli-gone')
        self.cli_record('cli-unrecorded', 'unrecorded', 'claude-desktop', hostSessionId='local_unrecorded')

    def listed(self, command, key):
        r = self.run_cli(command, '--dir', self.repo_path, '--json')
        self.assertIn(r.returncode, (0, 6), r.stderr)   # `open` exits 6 when sessions are open
        return sorted(e['id'] for e in json.loads(r.stdout)[key])

    def watcher_cache_and_stop_block(self):
        """The ids the watcher leaves for the Stop hook, and what that hook then says."""
        r = self.run_cli('wait', '--dir', self.repo_path, '--owner', 'local_sup', '--timeout', '1',
                         '--interval', '0.2', '--all-idle-after', '0')
        self.assertEqual(r.returncode, 0, r.stderr)
        out = self.python(sl.LOADER + f'''
import json
lock = load('supervisor_lock')
project = lock._module('projects').resolve({self.repo_path!r})
owner = lock._module('lock').Store().read(project['key'])
closable = lock._module('closable')
cache = closable.read_closable_cache(project['key'], 'local_sup')
print(json.dumps([sorted(e['id'] for e in cache['closable']), closable.closable_block(owner, 'local_sup')]))
''')
        return json.loads(out)

    def test_a_remote_access_record_is_not_a_session_to_close(self):
        self.remote_access_record()
        self.assertEqual(self.listed('closable', 'closable'), [])
        self.assertEqual(self.listed('open', 'open'), [])

    def test_the_stop_hook_never_demands_closing_a_remote_access_record(self):
        self.remote_access_record()
        self.assertEqual(self.watcher_cache_and_stop_block(), [[], ''])

    def test_a_remote_access_record_does_not_hold_the_release(self):
        self.remote_access_record()
        r = self.run_cli('release', '--dir', self.repo_path, '--session', 'local_sup', '--verdict', 'done')
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_finished_local_sessions_are_still_listed_and_demanded(self):
        self.local_sessions()
        expected = ['local_gone', 'local_live', 'local_unrecorded']
        self.assertEqual(self.listed('closable', 'closable'), expected)
        self.assertEqual(self.listed('open', 'open'), expected)
        cached, block = self.watcher_cache_and_stop_block()
        self.assertEqual(cached, expected)
        self.assertTrue(any(local_id in block for local_id in expected), block)
        r = self.run_cli('release', '--dir', self.repo_path, '--session', 'local_sup', '--verdict', 'done')
        self.assertEqual(r.returncode, 6, r.stdout + r.stderr)

    def test_only_the_local_sessions_count_next_to_a_remote_access_record(self):
        self.remote_access_record()
        self.local_sessions()
        expected = ['local_gone', 'local_live', 'local_unrecorded']
        self.assertEqual(self.listed('closable', 'closable'), expected)
        self.assertEqual(self.listed('open', 'open'), expected)

    def test_the_printed_census_still_shows_a_remote_access_record(self):
        self.remote_access_record()
        r = self.run_cli('sessions', '--dir', self.repo_path, '--json')
        self.assertEqual([row['id'] for row in json.loads(r.stdout)], [REMOTE_ID], r.stderr)


if __name__ == '__main__':
    unittest.main()
