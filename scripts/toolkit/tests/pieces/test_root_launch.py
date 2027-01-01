"""A root opens sessions only in its own project (H51 of supervision-hierarchy)."""
import json
import os
import time

from scripts.toolkit.tests.pieces.test_root_gate import GateBase, root_gate

OPENER = 'mcp__ccd_session__start_session'
SAID = 'Abre una sesión en other-app y arregla el pie'


class LaunchTest(GateBase):
    def setUp(self):
        super().setUp()
        self.other = self.project('other-app')
        self.before = []

    def project(self, *names):
        path = os.path.join(self.tmp, *names)
        os.makedirs(os.path.join(path, '.git'))
        self.write(os.path.join(path, '.git', 'HEAD'), 'ref: refs/heads/main\n')
        return path

    def says(self, *texts, ago_s=30, origin='human', more=(), session='cli-sup'):
        """What is written in the transcript of the root, in order; `more`: records after it."""
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() - ago_s))
        self.before += [{'type': 'user', 'timestamp': stamp, 'origin': {'kind': origin}, 'message': {'role': 'user', 'content': text}}
                        for text in texts] + list(more)
        self.write(os.path.join(self.env['SUPERVISOR_PROJECTS_DIR'], 'demo', session + '.jsonl'),
                   ''.join(json.dumps(one) + '\n' for one in self.before))

    def opens(self, cwd=None, prompt='Fix the footer', session='cli-sup', more=None, **extra):
        given = dict({'title': 'x', 'initiation': 'user_asked', 'prompt': prompt, 'background': 'b'}, **(more or {}))
        given.update({'cwd': cwd} if cwd else {})
        out = root_gate.gate(self.event(session, tool_name=OPENER, tool_input=given, tool_use_id='toolu_9', **extra))
        return out and json.loads(out)['hookSpecificOutput']['permissionDecisionReason']

    def refused(self, *args, **kw):
        text = self.opens(*args, **kw)
        self.assertIn('solo abre sesiones en su proyecto', text)
        return text

    def test_another_project(self):
        self.assertIn('«other-app» no tiene supervisora', self.refused(self.other))
        self.refused(os.path.join(self.other, 'src'))
        self.assertEqual(self.log(), [('deny', 'launch')] * 2)

    def test_it_names_the_root_of_that_project(self):
        with open(self.lock_file) as fh:
            lock = json.load(fh)
        lock.update(key='other-1', session_id='local_other', checkout=self.other, common_dir=os.path.join(self.other, '.git'))
        self.write(os.path.join(os.path.dirname(self.lock_file), 'other-1.json'), lock)
        self.assertIn('es la sesión local_other', self.refused(self.other))

    def test_its_own_project(self):
        link = os.path.join(self.tmp, 'link')
        os.symlink(self.tree, link)
        inner = os.path.join(self.repo, 'packages', 'inner')
        os.makedirs(os.path.join(inner, '.git'))
        for cwd in (None, self.repo, self.tree, os.path.join(self.repo, 'src'), link, inner, os.path.join(self.tree, 'new')):
            self.assertEqual(self.opens(cwd), '', cwd)
        self.assertEqual(self.log(), [])

    def test_through_a_link(self):
        out, into = os.path.join(self.tmp, 'out'), os.path.join(self.repo, 'into')
        os.symlink(self.other, out)
        os.symlink(self.other, into)
        self.refused(out)
        self.assertIn('«other-app»', self.refused(into))

    def test_a_folder_with_several_repositories(self):
        self.project('group', 'one')
        self.project('group', 'two')
        self.assertIn('«group»', self.refused(os.path.join(self.tmp, 'group')))
        self.project('deep', 'a', 'one')
        self.refused(os.path.join(self.tmp, 'deep'))

    def test_what_cannot_be_known_is_counted(self):
        plain = os.path.join(self.tmp, 'plain')
        os.makedirs(plain)
        for cwd, more in ((plain, {}), (None, {'preset': 'p'}), (None, {'target': 'ssh', 'host': 'h'}), ('/x', {'target': 'ssh', 'host': 'h'})):
            self.assertEqual(self.opens(cwd, more=more), '')
        self.assertEqual(self.log(), [('count', 'launch')] * 4)

    def test_another_repository_in_the_cloud(self):
        self.git('remote', 'add', 'home', 'git@example.test:team/demo.git')
        self.assertEqual(self.opens(more={'target': 'cloud', 'repository': 'team/demo'}), '')
        self.refused(more={'target': 'cloud', 'repository': 'team/other-app'})
        self.says(SAID)
        self.assertEqual(self.opens(prompt=f'Order: {SAID}', more={'target': 'cloud', 'repository': 'team/other-app'}), '')

    def test_he_ordered_it(self):
        self.says('hola', SAID, 'y luego sigue con lo tuyo')
        self.assertEqual(self.opens(self.other, prompt=f'Fix it\n\nOrder: «{SAID}»'), '')
        self.assertEqual(self.opens(self.other, prompt='Fix it\n**Orden:** abre una SESION en other app'), '')
        self.assertEqual(self.log(), [])
        self.assertIn('no lleva su orden', self.refused(self.other))
        self.assertIn('no nombra', self.refused(self.other, prompt='Order: y luego sigue con lo tuyo'))
        self.assertIn('no están', self.refused(self.other, prompt='Order: abre todas las sesiones de other-app'))
        self.assertIn('no están', self.refused(self.other, prompt='Order: other-app'))           # too short to be an order

    def test_he_ordered_it_in_a_dialog(self):
        asked = '¿Qué hago con el pie de other-app?'
        answers = lambda question, answer, *labels: {
            'type': 'user', 'timestamp': '2026-12-31T10:00:00.000Z',
            'message': {'role': 'user', 'content': [{'type': 'tool_result', 'tool_use_id': 't1', 'content': 'answered'}]},
            'toolUseResult': {'questions': [{'question': question, 'options': [{'label': one} for one in labels]}],
                              'answers': {question: answer}}}
        self.says('hola', more=[answers(asked, 'Abrir una sesión allí', 'Abrir una sesión allí', 'Dejarlo')])
        self.assertEqual(self.opens(self.other, prompt='Order: Abrir una sesión allí'), '')
        self.assertIn('no están', self.refused(self.other, prompt='Order: Dejarlo'))            # offered, not chosen
        self.assertIn('no están', self.refused(self.other, prompt=f'Order: {asked}'))            # the question is not his
        self.before = []
        self.says('hola', more=[answers('¿Algo más?', 'arregla también el pie de other-app', 'No')])
        self.assertEqual(self.opens(self.other, prompt='Order: arregla también el pie'), '')
        self.before = []
        self.says('hola', more=[answers('¿Algo más?', 'arregla también el pie', 'No')])
        self.assertIn('no nombra', self.refused(self.other, prompt='Order: arregla también el pie'))

    def test_an_order_older_than_the_last_compaction(self):
        old = {'type': 'user', 'isCompactSummary': True, 'message': {'role': 'user', 'content': 'He said: abre otra en other-app ya'},
               'timestamp': '2026-01-01T00:00:00.000Z', 'origin': {'kind': 'human'}}
        self.says(SAID, ago_s=5 * 86400, more=[old])
        self.says(*(f'sigue {n}' for n in range(200)))
        self.assertEqual(self.opens(self.other, prompt=f'Order: {SAID}'), '')
        self.assertIn('no están', self.refused(self.other, prompt='Order: abre otra en other-app ya'))

    def test_what_another_says_that_he_said(self):
        self.says(SAID, origin='peer')
        self.refused(self.other, prompt=f'Order: {SAID}')

    def test_who(self):
        """Decision of the coordinator: a subagent without a mission is not the root and passes (before: refused)."""
        self.assertEqual(self.opens(self.other, session='cli-a'), '')
        self.subagent('a1')
        self.assertEqual(self.opens(self.other, agent_id='a1'), '')
        self.carried(by='toolu_2')
        self.subagent('a2', 'toolu_2')
        self.refused(self.other, agent_id='a2')

    def test_the_mode(self):
        self.declare()
        self.assertEqual(self.opens(self.other), '')
        self.assertEqual(self.log(), [('would-deny', 'launch')])
