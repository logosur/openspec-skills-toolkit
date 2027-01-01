"""What may be archived (change supervision-hierarchy, H14, H18, H19, I16; MODIFIED subproject-membership).

`demo-repo` declares the subprojects `app-web` and `marketing`. The root is the owner of the `main` lock. A session is
a candidate of `closable` when its work ended: its mission was closed, its question was answered, it was replaced, or it
has been quiet with nothing that keeps it open.
"""
import hashlib
import json
import os
import shutil
import subprocess
import time
import unittest

from scripts.toolkit.tests.pieces import test_supervisor_lock as base
from scripts.toolkit.tests.pieces.test_supervisor_lock import LOADER, REPO_ROOT

IDLE_SHORT = 30 * 60        # past presence_min (20), well short of the two hours of a quiet work session
IDLE_LONG = 5 * 3600
CHANGE = 'missions.update(key, made["id"], lambda rec: (rec.update(repo=repo, **extra), ' \
         'missions.set_carrier(rec, "session", carrier)))'


def ago(seconds):
    return int((time.time() - seconds) * 1000)


def stamp(seconds):
    return time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() - seconds))


class Archive(base.SubprojectSessionsBase):
    def setUp(self):
        super().setUp()
        self.projects = self.mkdir('transcripts')
        self.queue = self.mkdir('ask-queue')
        self.env.update(SUPERVISOR_PROJECTS_DIR=self.projects, ASK_QUEUE_DIR=self.queue,
                        ASK_QUEUE_BIN=str(REPO_ROOT / 'global/scripts/ask-queue'))
        self.acquire('main', 'local_root')
        self.session('local_root')
        self.key = self.base['key']
        self.root = os.path.realpath(self.repo_path)

    # ------------------------------------------------------------------------------------------------- the machine

    def idle(self, local, seconds=IDLE_SHORT, **kw):
        self.app_record(local, kw.get('title') or f'demo-repo · {local}', kw.get('cwd') or self.root, seconds)
        return self.session(local, updated=ago(seconds), **kw)

    def app_record(self, local, title, cwd, seconds, created=1):
        folder = os.path.join(self.app, 'account', 'org')
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, local + '.json'), 'w') as fh:
            json.dump({'sessionId': local, 'cliSessionId': 'cli_' + local, 'createdAt': created, 'title': title,
                       'cwd': cwd, 'lastActivityAt': ago(seconds), 'isArchived': False}, fh)

    def said(self, local, *turns, age=IDLE_SHORT):
        """The transcript of a session: («him», text), («it», text) or (tool name, its input)."""
        rows = []
        for n, (who, what) in enumerate(turns):
            when = stamp(age - n)
            if who == 'him':
                rows.append({'type': 'user', 'timestamp': when, 'origin': {'kind': 'human'},
                             'message': {'role': 'user', 'content': what}})
                continue
            part = {'type': 'text', 'text': what} if who == 'it' else \
                {'type': 'tool_use', 'id': f't{n}', 'name': who, 'input': what}
            rows.append({'type': 'assistant', 'timestamp': when, 'message': {'role': 'assistant', 'content': [part]}})
            if who != 'it':
                rows.append({'type': 'user', 'timestamp': when, 'message': {'role': 'user', 'content': [
                    {'type': 'tool_result', 'tool_use_id': f't{n}', 'content': 'ok'}]}})
        folder = os.path.join(self.projects, 'demo')
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, f'cli_{local}.jsonl')
        with open(path, 'w') as fh:
            fh.write(''.join(json.dumps(row) + '\n' for row in rows))
        os.utime(path, (time.time() - age, time.time() - age))

    def mission(self, carrier, kind='feature', state=None, **extra):
        finish = [] if kind == 'answer' else ['commit']
        r = self.module_run(f'''
lock = load('supervisor_lock')
missions = lock._module('missions')
key, repo, extra, carrier = {self.key!r}, {self.root!r}, {extra!r}, {carrier!r}
made = missions.open_(key, goal='synthetic goal', source={{'kind': 'order', 'ref': 'message'}}, finish={finish!r},
                      kind={kind!r}, owner='root')
{CHANGE}
if {state!r}:
    missions.update(key, made['id'], lambda rec: rec.update(state={state!r}))
print(made['id'])
''')
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def items(self, *items):
        name = os.path.basename(self.root)
        path = os.path.join(self.queue, f'{name}-{hashlib.sha1(self.root.encode()).hexdigest()[:8]}.jsonl')
        with open(path, 'w') as fh:
            for n, item in enumerate(items):
                fh.write(json.dumps({'id': f'q-{n}', 'project': self.root, 'question': 'synthetic?', **item}) + '\n')

    def released(self, scope, owner, mailbox=None):
        closed = os.path.join(self.home, '.claude', 'supervisor', 'closed')
        os.makedirs(closed, exist_ok=True)
        entry = {'key': f'{self.key}--{scope}', 'session': owner, 'subproject': scope}
        if mailbox:
            entry['mailbox'] = mailbox
        with open(os.path.join(closed, f'{self.key}--{scope}.json'), 'a') as fh:
            fh.write(json.dumps(entry) + '\n')

    def beat(self, scope, owner, *flags):
        r = self.run_cli('beat', '--dir', self.repo_path, '--subproject', scope, '--session', owner, *flags)
        self.assertEqual(r.returncode, 0, r.stderr)

    # ---------------------------------------------------------------------------------------------------- the list

    def report(self, scope='main'):
        r = self.run_cli('closable', '--dir', self.repo_path, '--subproject', scope, '--json')
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        return json.loads(r.stdout)

    def closable(self, scope='main'):
        return {e['id']: e for e in self.report(scope)['closable']}

    def kept(self, scope='main'):
        return {e['id']: e['why'] for e in self.report(scope).get('kept', [])}


class MissionTest(Archive):
    def test_a_closed_mission_is_archived_without_waiting_two_hours(self):
        self.idle('local_done')
        self.mission('local_done', state='closed')
        self.assertIn('local_done', self.closable())

    def test_an_open_mission_keeps_its_session_however_long_it_is_quiet(self):
        self.idle('local_work', IDLE_LONG)
        self.mission('local_work')
        self.assertNotIn('local_work', self.closable())

    def test_a_done_mission_is_closed_first(self):
        self.idle('local_done', IDLE_LONG)
        mission = self.mission('local_done', state='done')
        self.assertNotIn('local_done', self.closable())
        self.assertIn(mission, self.kept()['local_done'])
        self.assertIn('mission close', self.kept()['local_done'])

    def test_he_drives_it(self):
        self.idle('local_done')
        self.said('local_done', ('him', 'one more thing'), ('it', 'done'), age=5 * 60)
        self.mission('local_done', state='closed')
        self.assertNotIn('local_done', self.closable())

    def test_unsaved_work_in_the_worktree_of_a_closed_mission(self):
        tree = self.worktree('topic/closed', 'demo-repo-closed')
        with open(os.path.join(tree, 'note.txt'), 'w') as fh:
            fh.write('not committed\n')
        self.idle('local_done', IDLE_LONG, cwd=tree)
        self.mission('local_done', state='closed', worktree=tree)
        self.assertNotIn('local_done', self.closable())
        self.assertIn('note.txt', self.kept()['local_done'])

    def test_a_damaged_record_is_not_finished(self):
        self.idle('local_any', IDLE_LONG)
        folder = os.path.join(self.home, '.claude', 'supervisor', 'missions', self.key)
        os.makedirs(folder)
        with open(os.path.join(folder, 'm-broken.json'), 'w') as fh:
            fh.write('{')
        self.assertNotIn('local_any', self.closable())
        self.assertIn('local_any', self.kept())


class AnswerTest(Archive):
    def test_a_question_already_answered_needs_no_mission_done(self):
        self.idle('local_q')
        self.said('local_q', ('him', 'why is it slow?'), ('it', 'the query'))
        self.mission('local_q', kind='answer')
        self.assertIn('local_q', self.closable())

    def test_the_same_one_with_work_on_disk(self):
        self.idle('local_q')
        note = os.path.join(self.repo_path, 'note.txt')
        with open(note, 'w') as fh:
            fh.write('not committed\n')
        self.said('local_q', ('him', 'why?'), ('Write', {'file_path': note}), ('it', 'because'))
        self.mission('local_q', kind='answer')
        self.assertNotIn('local_q', self.closable())
        self.assertIn('note.txt', self.kept()['local_q'])

    def test_not_before_presence_min(self):
        self.idle('local_q', 5 * 60)
        self.said('local_q', ('him', 'why?'), ('it', 'because'), age=5 * 60)
        self.mission('local_q', kind='answer')
        self.assertNotIn('local_q', self.closable())


class AskedTest(Archive):
    def test_a_question_asked_in_it_holds_it_and_is_named(self):
        self.idle('local_work', IDLE_LONG)
        self.items({'status': 'asked', 'asked_to': 'local_work'})
        self.assertNotIn('local_work', self.closable())
        self.assertIn('q-0', self.kept()['local_work'])
        self.items({'status': 'answered', 'asked_to': 'local_work'})
        self.assertIn('local_work', self.closable())

    def test_the_session_that_asked_it_without_saying_where(self):
        self.idle('local_work', IDLE_LONG)
        self.items({'status': 'asked', 'session': 'cli_local_work'})
        self.assertNotIn('local_work', self.closable())


if __name__ == '__main__':
    unittest.main()
