"""What each session of a project is (`kinds`): its role, whether it is gone, and that the control of a call
(`carriers.who`) says the same about who is the root and which mission a session carries (H3, H18, I16)."""
import json
import os
import unittest

from scripts.toolkit.tests.pieces import test_supervisor_lock as sl

# one probe for many sessions: a process per question would make this file slow
PROBE = sl.LOADER + '''
import json, os
entry = load('supervisor_lock')
kinds, projects = entry._module('kinds'), entry._module('projects')
asked = json.loads(os.environ['PROBE_ASK'])
key = projects.resolve(asked['repo'])['key']
out = {'roles': {}, 'gone': {}, 'who': {}}
for one in asked.get('roles', []):
    row = {'id': one[0], 'cli': one[1], 'cwd': asked['repo'], 'title': one[2]}
    out['roles'][one[0]] = kinds.role(row, key)._asdict()
for one in asked.get('gone', []):
    out['gone'][one] = kinds.gone(one, key)
if asked.get('who'):
    carriers, missions = entry._module('carriers'), entry._module('missions')
    for cli in asked['who']:
        found = carriers.who({'session_id': cli, 'cwd': asked['repo']}, key)
        out['who'][cli] = found['id'] if isinstance(found, dict) else found
print(json.dumps(out))
'''


class Machine(sl.Base):
    """A synthetic project with a root, its helpers, the ones they replaced, two missions and the rest."""

    def setUp(self):
        super().setUp()
        self.repo_path = self.repo('demo-repo')
        self.cli = self.mkdir('cli-sessions')
        self.app = self.mkdir('app-sessions/acct/org')
        self.env.update(SUPERVISOR_SESSIONS_DIR=self.cli,
                        SUPERVISOR_APP_SESSIONS_GLOB=os.path.join(self.tmp, 'app-sessions', '*', '*', 'local_*.json'),
                        TOOLKIT_MACHINE_RAM_GIB='64', TOOLKIT_MACHINE_THREADS='32')
        r = self.run_cli('acquire', '--dir', self.repo_path, '--session', 'local_sup')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.home_dir = os.path.join(self.home, '.claude', 'supervisor')
        self.key = self.read(os.path.join('locks', os.listdir(os.path.join(self.home_dir, 'locks'))[0]))['key']

    # -------------------------------------------------------------------------------------------------- the machine

    def read(self, name):
        with open(os.path.join(self.home_dir, name)) as fh:
            return json.load(fh)

    def store(self, name, data):
        path = os.path.join(self.home_dir, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as fh:
            json.dump(data, fh)

    def lock(self, **fields):
        name = os.path.join('locks', self.key + '.json')
        self.store(name, dict(self.read(name), **fields))

    def scope_lock(self, scope, session):
        main = self.read(os.path.join('locks', self.key + '.json'))
        self.store(os.path.join('locks', f'{self.key}--{scope}.json'),
                   dict(main, key=f'{self.key}--{scope}', subproject=scope, session_id=session, mailbox=None))

    def session(self, local, title='Some work', created=1000, **fields):
        cli = 'cli-' + local[len('local_'):]
        with open(os.path.join(self.app, local + '.json'), 'w') as fh:
            json.dump({'sessionId': local, 'cliSessionId': cli, 'cwd': self.repo_path, 'title': title,
                       'createdAt': created, 'lastActivityAt': created, 'isArchived': False, **fields}, fh)
        return local, cli, title

    def process(self, cli_id, **fields):
        with open(os.path.join(self.cli, cli_id + '.json'), 'w') as fh:
            json.dump({'pid': os.getpid(), 'sessionId': cli_id, 'cwd': self.repo_path, 'entrypoint': 'cli',
                       'status': 'idle', **fields}, fh)

    def mission(self, carrier, kind='feature', goal='export of invoices'):
        out = self.python(sl.LOADER + f'''
entry = load('supervisor_lock')
missions = entry._module('missions')
rec = missions.open_({self.key!r}, goal={goal!r}, source={{'kind': 'order', 'ref': 'r'}}, finish=['commit'],
                     kind={kind!r}, owner='root')
missions.update({self.key!r}, rec['id'], lambda m: missions.set_carrier(m, 'session', {carrier!r}))
print(rec['id'])
''')
        return out.strip()

    def ask(self, **asked):
        return json.loads(self.python(PROBE, env={'PROBE_ASK': json.dumps(dict(asked, repo=self.repo_path))}))

    def project(self):
        """Every kind of session there is, by name."""
        s = {}
        questions = 'Preguntas de la supervisión de demo-repo'
        for name, title, created in (
                ('sup', 'Supervisión de demo-repo', 900), ('former', 'Supervisión de demo-repo', 100),
                ('q', questions, 500), ('q_old', questions, 100), ('q_new', questions, 800),
                ('closer', 'Cierre de sesiones de demo-repo', 500), ('rep', 'Informes', 500),
                ('rep_old', 'Informes (anterior)', 100), ('worker', 'Invoices', 600), ('helper', 'A fix', 600),
                ('plain', 'Something', 600), ('usage', 'Consumption', 600)):
            s[name] = self.session('local_' + name, title, created)
        self.lock(mailbox='local_q', closer='local_closer', reports='local_rep', reports_previous=['local_rep_old'],
                  reclaimed_from={'session_id': 'local_former'})
        self.store('usage-role.json', {'session_id': 'local_usage', 'cli_session_id': 'cli-usage'})
        s['feature'] = self.mission('local_worker')
        s['support'] = self.mission('local_helper', 'support', 'a fix')
        return s


class RoleTest(Machine):
    def roles(self, s, *names):
        got = self.ask(roles=[s[n] for n in names])['roles']
        return {n: got[s[n][0]] for n in names}

    def test_a_role_that_a_lock_states_is_read_from_the_lock(self):
        s = self.project()
        got = self.roles(s, 'sup', 'q', 'closer', 'rep', 'usage')
        self.assertEqual({n: (r['name'], r['owner']) for n, r in got.items()},
                         {'sup': ('root', None), 'q': ('questions', 'local_sup'), 'closer': ('closing', 'local_sup'),
                          'rep': ('reports', 'local_sup'), 'usage': ('usage', None)})

    def test_the_one_replaced_written_as_its_identifier(self):
        s = self.project()
        self.lock(reclaimed_from='local_former')
        self.assertEqual(self.roles(s, 'former')['former']['name'], 'replaced')

    def test_a_replaced_one_names_who_took_its_place(self):
        s = self.project()
        got = self.roles(s, 'former', 'q_old', 'rep_old')
        self.assertEqual({n: (r['name'], r['owner']) for n, r in got.items()},
                         {n: ('replaced', 'local_sup') for n in ('former', 'q_old', 'rep_old')})

    def test_a_questions_session_newer_than_the_registered_one_is_not_replaced(self):
        s = self.project()
        self.assertEqual(self.roles(s, 'q_new')['q_new']['name'], 'questions')

    def test_the_supervisor_of_a_released_lock_that_another_took_is_replaced(self):
        s = self.project()
        self.store(os.path.join('closed', self.key + '.json'), {'session': 'local_plain', 'key': self.key})
        self.assertEqual(self.roles(s, 'plain')['plain']['name'], 'replaced')

    def test_a_mission_gives_role_owner_finish_and_deadline(self):
        s = self.project()
        got = self.roles(s, 'worker', 'helper', 'plain')
        self.assertEqual((got['worker']['name'], got['worker']['owner'], got['worker']['mission'],
                          got['worker']['finish']), ('feature', 'root', s['feature'], ['commit']))
        self.assertTrue(got['worker']['deadline'])
        self.assertEqual((got['helper']['name'], got['helper']['mission']), ('support', s['support']))
        self.assertEqual((got['plain']['name'], got['plain']['owner'], got['plain']['mission']), ('none', None, None))

    def test_the_owner_of_the_lock_of_a_scope_is_not_the_root(self):
        s = self.project()
        s['scope'] = self.session('local_scope')
        self.scope_lock('app', 'local_scope')
        got = self.roles(s, 'scope', 'sup')
        self.assertEqual((got['scope']['name'], got['scope']['owner'], got['sup']['name']), ('feature', 'root', 'root'))

    def test_a_session_is_found_by_its_cli_id_too(self):
        s = self.project()
        asked = [(s[n][1], s[n][1], s[n][2]) for n in ('sup', 'q', 'former')]
        got = self.ask(roles=asked)['roles']
        self.assertEqual([got[a[0]]['name'] for a in asked], ['root', 'questions', 'replaced'])

    def test_what_cannot_be_read_is_not_none(self):
        s = self.project()
        with open(os.path.join(self.home_dir, 'missions', self.key, s['feature'] + '.json'), 'w') as fh:
            fh.write('{')
        got = self.roles(s, 'plain', 'sup')
        self.assertEqual((got['plain']['name'], got['sup']['name']), ('unknown', 'root'))


class GoneTest(Machine):
    def gone(self, *ids, **env):
        self.env.update(env)
        got = self.ask(gone=list(ids))['gone']
        return [got[i] for i in ids]

    def test_by_the_app_id_and_by_the_cli_id(self):
        self.project()
        self.session('local_shut', isArchived=True)
        self.assertEqual(self.gone('local_plain', 'cli-plain', 'local_shut', 'cli-shut', 'local_never', 'cli-never'),
                         [False, False, True, True, True, True])

    def test_only_a_replaced_questions_session_is_gone_while_open(self):
        """I16: a replaced supervisor is still there to be answered in, until it is archived."""
        self.project()
        self.assertEqual(self.gone('local_q_old', 'cli-q_old', 'local_q', 'local_q_new', 'local_former'),
                         [True, True, False, False, False])

    def test_a_copy_that_is_not_archived_keeps_it(self):
        self.project()
        other = self.mkdir('app-sessions/other/org')
        with open(os.path.join(other, 'local_plain.json'), 'w') as fh:
            json.dump({'sessionId': 'local_plain', 'cliSessionId': 'cli-plain', 'isArchived': True}, fh)
        self.assertEqual(self.gone('local_plain', 'cli-plain'), [False, False])

    def test_a_terminal_session_with_a_process_is_there(self):
        self.project()
        self.process('cli-terminal')
        self.assertEqual(self.gone('cli-terminal'), [False])

    def test_what_cannot_be_read_is_not_known(self):
        self.project()
        with open(os.path.join(self.app, 'local_half.json'), 'w') as fh:
            fh.write('{"sessionId": "local_ha')
        # an unread record may be the one of a CLI id nothing else names
        self.assertEqual(self.gone('local_half', 'cli-never', 'local_plain', ''), [None, None, False, None])

    def test_without_the_app_store_an_app_id_is_not_known(self):
        self.assertEqual(self.gone('local_plain', SUPERVISOR_APP_SESSIONS_GLOB=os.path.join(
            self.tmp, 'nowhere', '*', '*', 'local_*.json')), [None])


class AgreementWithTheControlTest(Machine):
    """`carriers.who` judges a call and `kinds.role` describes a session. They are the same answer when:
    `who` says ROOT for the sessions whose role is `root`, names the mission that `Role.mission` names, and says
    OTHER for a session with neither."""

    def agree(self, s, *names):
        got = self.ask(roles=[s[n] for n in names], who=[s[n][1] for n in names])
        said = {n: got['who'][s[n][1]] for n in names}
        expected = {}
        for name in names:
            role = got['roles'][s[name][0]]
            expected[name] = 'root' if role['name'] == 'root' else role['mission'] or 'other'
        self.assertEqual(said, expected)

    def test_every_kind_of_session(self):
        self.agree(self.project(), 'sup', 'former', 'q', 'q_old', 'q_new', 'closer', 'rep', 'rep_old', 'worker',
                   'helper', 'plain', 'usage')

    def test_a_replaced_session_keeps_the_mission_it_still_carries(self):
        s = self.project()
        s['mine'] = self.mission('local_former', goal='the old one')
        self.agree(s, 'former')

    def test_a_record_that_cannot_be_read(self):
        s = self.project()
        with open(os.path.join(self.home_dir, 'missions', self.key, s['feature'] + '.json'), 'w') as fh:
            fh.write('{')
        self.agree(s, 'plain', 'sup')

    def test_the_owner_of_the_lock_of_a_scope(self):
        s = self.project()
        s['scope'] = self.session('local_scope')
        self.scope_lock('app', 'local_scope')
        self.agree(s, 'scope')


if __name__ == '__main__':
    unittest.main()
