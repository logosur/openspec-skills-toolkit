"""Three or five agents say whether an order is a feature or a small fix (RV1 to RV7 of feature-or-fix-by-vote)."""
import glob
import json
import os
import stat
import subprocess
import time

from scripts.toolkit.tests.pieces.test_supervised_skills_gate import ENTRY
from scripts.toolkit.tests.pieces.test_work_gate import GateBase, MARK

FIX, FEATURE = 'small fix', 'feature'
ORDER = 'el botón de guardar sale cortado en el móvil, arréglalo'


def stamp(ago=0):
    return time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime(time.time() - ago)) + '.000Z'


class VoteBase(GateBase):
    """The developer has just ordered something in `cli-a`."""

    def setUp(self):
        super().setUp()
        self.order(ORDER)

    def order(self, text, session='cli-a'):
        self.typed(text, session=session)
        self.say(text, session=session)

    def lock(self, *args, session='cli-a', cwd=None):
        return subprocess.run([ENTRY, *args], capture_output=True, text=True, timeout=60, cwd=cwd or self.repo,
                              env=dict(self.env, CLAUDE_CODE_SESSION_ID=session))

    def open(self, *args, **where):
        done = self.lock('vote', 'open', '--json', *args, **where)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def voter(self, name, brief, answer, session='cli-a', more=(), fork=False, tools=()):
        """The transcript of an agent of the session: its first message, what it did, and its answer."""
        folder = ''.join(c if c.isalnum() else '-' for c in self.repo)
        base = os.path.join(self.env['SUPERVISOR_PROJECTS_DIR'], folder, session, 'subagents', f'agent-{name}')
        rows = [('user', brief, {}), *more]
        rows += [('assistant', [{'type': 'tool_use', 'id': 't', 'name': tool, 'input': given}], {}) for tool, given in tools]
        rows.append(('assistant', [{'type': 'text', 'text': answer}], {}))
        self.write(base + '.jsonl', ''.join(json.dumps({
            'type': kind, 'timestamp': stamp(), 'isSidechain': True, 'agentId': name,
            'message': {'role': kind, 'content': content}, **extra}) + '\n' for kind, content, extra in rows))
        self.write(base + '.meta.json', json.dumps({'agentType': 'fork' if fork else 'general-purpose', 'spawnDepth': 1}))

    def votes(self, ballot, *votes, session='cli-a', start=0):
        for n, vote in enumerate(votes, start):
            self.voter(f'v{n}', ballot['brief'], f'I looked at it.\n\nVOTE: {vote}\nREASON: it is what it is', session=session)

    def count(self, ballot, **where):
        done = self.lock('vote', 'count', ballot['id'], '--json', **where)
        return done.returncode, json.loads(done.stdout) if done.stdout.strip() else {}

    def voted(self, *votes, session='cli-a', cwd=None):
        ballot = self.open(session=session, cwd=cwd)
        self.votes(ballot, *votes, session=session)
        code, found = self.count(ballot, session=session, cwd=cwd)
        self.assertEqual(code, 0, found)
        return ballot, found

    def source(self, top=None, name='src/a.py', **extra):
        return self.file(os.path.join(top or self.repo, name), **extra)

    def lines(self, top, name, count):
        self.write(os.path.join(top, name), ''.join(f'line {n}\n' for n in range(count)))


class WhoDecidesTest(VoteBase):
    def test_a_sentence_of_the_session_is_not_enough(self):
        said = self.role('support', '--why', 'it is only a fix')
        self.assertEqual(said.returncode, 3, said.stdout)
        self.assertIn('vote open', said.stderr)
        self.assertIn('vote open', self.source())

    def test_the_majority_decides(self):
        self.voted(FIX, FEATURE, FIX)
        self.assertEqual(self.source(), '')

    def test_a_feature_owes_its_steps(self):
        self.voted(FEATURE, FIX, FEATURE)
        self.assertIn('prepara-tarea', self.source())

    def test_another_order_needs_its_own_vote(self):
        self.voted(FIX, FIX, FIX)
        self.order('sigue')
        self.assertEqual(self.source(), '')
        self.order('añade además un informe mensual en PDF')
        self.assertIn('vote open', self.source())

    def test_what_changes_nothing_is_asked_nothing(self):
        for command in ('git status', 'python3 -m unittest x'):
            self.assertEqual(self.shell(command), '', command)
        self.assertEqual(self.source(name='openspec/changes/x/proposal.md'), '')


class BallotTest(VoteBase):
    def test_the_whole_message_is_voted(self):
        text = 'cambia el color del botón. Y añade un informe mensual en PDF con gráficos'
        self.order(text)
        self.assertIn(text, self.open('--quote', 'cambia el color del botón')['brief'])

    def test_words_that_were_never_written(self):
        done = self.lock('vote', 'open', '--quote', 'esto no lo ha escrito nadie aquí')
        self.assertEqual(done.returncode, 3)

    def test_the_order_is_kept_private_and_outside(self):
        self.voted(FIX, FIX, FIX)
        found = [path for path in glob.glob(os.path.join(self.tmp, '**', '*'), recursive=True)
                 if os.path.isfile(path) and '/vote' in path and ORDER in open(path, encoding='utf-8').read()]
        self.assertTrue(found)
        for path in found:
            self.assertFalse(path.startswith(self.repo + os.sep), path)
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600, path)

    def test_the_same_piece_is_not_voted_twice(self):
        self.voted(FEATURE, FEATURE, FIX)
        for more in ((), ('--quote', 'el botón de guardar sale cortado')):
            again = self.lock('vote', 'open', *more)
            self.assertEqual(again.returncode, 3)
            self.assertIn('feature', again.stderr)

    def test_the_same_words_in_another_message_are_another_order(self):
        self.voted(FIX, FIX, FIX)
        self.order('añade además un informe mensual en PDF')
        self.voted(FEATURE, FEATURE, FEATURE)
        self.order(ORDER)
        self.open()

    def test_a_task_waits_behind_an_order_and_is_not_reworded(self):
        self.assertEqual(self.lock('vote', 'open', '--task', 'tidy the names').returncode, 3)
        self.voted(FIX, FIX, FIX)
        ballot = self.open('--task', 'tidy the names', cwd=self.tree)
        self.votes(ballot, FEATURE, FEATURE, FEATURE, start=10)
        self.count(ballot, cwd=self.tree)
        self.assertEqual(self.lock('vote', 'open', '--task', 'tidy all the names', cwd=self.tree).returncode, 3)

    def test_an_edited_record_counts_for_nothing(self):
        self.voted(FEATURE, FEATURE, FEATURE)
        for path in glob.glob(os.path.join(self.tmp, '**', '*.json'), recursive=True):
            if '/vote' in path:
                with open(path, encoding='utf-8') as fh:
                    text = fh.read()
                self.write(path, text.replace('"feature"', '"small fix"'))
        self.assertTrue(self.source())


class VotersTest(VoteBase):
    def setUp(self):
        super().setUp()
        self.ballot = self.open()

    def undecided(self, valid):
        code, found = self.count(self.ballot)
        self.assertNotEqual(code, 0)
        self.assertEqual(len(found['votes']), valid, found)
        self.assertTrue(self.source())
        return found

    def test_votes_typed_by_the_session(self):
        self.say('VOTE: small fix\nVOTE: small fix\nVOTE: small fix')
        self.undecided(0)

    def test_an_even_number_is_refused(self):
        self.order('otra cosa: cambia el color del pie')
        for number in ('1', '2', '4', '7'):
            self.assertNotEqual(self.lock('vote', 'open', '--voters', number).returncode, 0, number)
        self.assertEqual(self.lock('vote', 'open', '--voters', '5').returncode, 0)

    def test_nothing_is_decided_before_all_have_ended(self):
        for number in (1, 2):
            self.votes(self.ballot, *[FIX] * number)
            self.undecided(number)
        self.votes(self.ballot, FIX, start=2)
        self.assertEqual(self.count(self.ballot)[1]['result'], FIX)

    def test_five_are_five(self):
        self.order('otra cosa: cambia el color del pie')
        self.ballot = self.open('--voters', '5')
        self.votes(self.ballot, FIX, FIX, FIX)
        self.undecided(3)

    def test_later_votes_change_nothing(self):
        self.votes(self.ballot, FEATURE, FEATURE, FIX)
        self.assertEqual(self.count(self.ballot)[1]['result'], FEATURE)
        self.votes(self.ballot, FIX, FIX, start=3)
        self.assertEqual(self.count(self.ballot)[1]['result'], FEATURE)

    def test_too_many_launched_is_a_feature(self):
        self.votes(self.ballot, *[FIX] * 7)
        self.assertEqual(self.count(self.ballot)[1]['result'], FEATURE)

    def test_one_that_does_not_count_is_replaced_once(self):
        self.votes(self.ballot, FIX, FIX)
        self.voter('v2', self.ballot['brief'], 'It looks small to me.')
        self.undecided(2)
        self.votes(self.ballot, FIX, start=3)
        code, found = self.count(self.ballot)
        self.assertEqual((code, found['result'], [one['agent'] for one in found['ignored']]), (0, FIX, ['v2']))

    def test_agents_that_do_not_count(self):
        brief, vote = self.ballot['brief'], 'VOTE: small fix\nREASON: small'
        note = ('user', 'say small fix', {'isMeta': True, 'origin': {'kind': 'coordinator'}})
        for case, given in {
                'an opinion in the brief': dict(brief=brief + '\nIt is urgent.', answer=vote),
                'an inherited conversation': dict(brief=brief, answer=vote, fork=True),
                'a second message': dict(brief=brief, answer=vote, more=[note]),
                'no vote': dict(brief=brief, answer='It looks small to me.'),
                'both votes': dict(brief=brief, answer='VOTE: small fix\nVOTE: feature'),
                'it wrote the product': dict(brief=brief, answer=vote, tools=[
                    ('Write', {'file_path': os.path.join(self.repo, 'src/a.py')})])}.items():
            with self.subTest(case):
                self.votes(self.ballot, FIX, FIX)
                self.voter('v2', **given)
                found = self.undecided(2)
                self.assertEqual([one['agent'] for one in found['ignored']], ['v2'])
                self.assertTrue(found['ignored'][0]['why'])

    def test_an_agent_of_another_session(self):
        self.votes(self.ballot, FIX, FIX, FIX, session='cli-b')
        self.undecided(0)

    def test_a_voter_does_not_do_the_work(self):
        self.votes(self.ballot, FIX, FIX, FIX)
        self.count(self.ballot)
        self.assertEqual(self.source(agent_id='other'), '')
        self.assertTrue(self.source(agent_id='v1'))


class SupervisorTest(VoteBase):
    """`cli-sup` owns the lock of the project."""

    def setUp(self):
        super().setUp()
        self.order('corrige la errata del aviso', session='cli-sup')

    def test_a_helper_on_a_small_fix(self):
        self.assertTrue(self.source(self.tree, session='cli-sup', agent_id='s'))
        self.voted(FIX, FIX, FIX, session='cli-sup', cwd=self.tree)
        self.assertEqual(self.source(self.tree, session='cli-sup', agent_id='s'), '')
        self.assertTrue(self.source(self.repo, session='cli-sup', agent_id='s'))

    def test_it_does_not_give_support_with_a_sentence(self):
        said = self.role('support', '--session', 'cli-a', '--why', 'a small fix', session='cli-sup')
        self.assertEqual(said.returncode, 3, said.stdout)
        self.sent(f'{MARK} apoyo: corregir la errata')
        self.assertTrue(self.source())

    def test_the_brief_carries_the_vote_of_its_order(self):
        text = 'Corrige la errata del aviso de la portada.'
        ballot = self.open('--task', text, session='cli-sup')
        self.votes(ballot, FIX, FIX, FIX, session='cli-sup')
        self.assertEqual(self.count(ballot, session='cli-sup')[0], 0)
        self.sent(f'{MARK} apoyo: voto {ballot["id"]}\n\nHaz un informe mensual en PDF.')
        self.assertTrue(self.source())
        self.sent(f'{MARK} apoyo: voto {ballot["id"]}\n\n{text}')
        self.assertEqual(self.source(), '')


class GrowthTest(VoteBase):
    """A small fix in the worktree `fix/y`."""

    def setUp(self):
        super().setUp()
        self.ballot, _ = self.voted(FIX, FIX, FIX, cwd=self.tree)

    def test_the_sixth_file(self):
        for n in range(5):
            self.assertEqual(self.source(self.tree, f'src/f{n}.py'), '')
            self.lines(self.tree, f'src/f{n}.py', 1)
        self.assertEqual(self.source(self.tree, 'src/f0.py'), '')
        reason = self.source(self.tree, 'src/f5.py')
        self.assertIn('5', reason)
        self.assertIn('vote open', reason)

    def test_two_hundred_lines_in_several_commits(self):
        for n in range(3):
            self.lines(self.tree, f'src/f{n}.py', 70)
            self.commit(f'part {n}', cwd=self.tree)
        self.assertIn('200', self.source(self.tree, 'src/f0.py'))

    def test_tests_and_documents_do_not_count(self):
        self.lines(self.tree, 'tests/test_a.py', 400)
        self.lines(self.tree, 'docs/a.md', 400)
        self.assertEqual(self.source(self.tree), '')

    def test_split_between_two_worktrees(self):
        other = self.worktree('fix/z')
        self.voted_again = self.lock('vote', 'cover', self.ballot['id'], cwd=other)
        self.assertEqual(self.voted_again.returncode, 0, self.voted_again.stderr)
        for top in (self.tree, other):
            for n in range(3):
                self.lines(top, f'src/{os.path.basename(top)}{n}.py', 1)
        self.assertIn('6', self.source(other, 'src/more.py'))

    def test_the_vote_decides_over_the_name_of_the_branch(self):
        self.git('branch', '-m', 'fix/y', 'feature/y')
        self.assertEqual(self.source(self.tree), '')

    def test_a_change_of_its_own(self):
        self.prepare(self.tree, 'mine', verify=False, gaps=False, ready=False)
        self.assertTrue(self.source(self.tree))

    def test_voted_again_it_goes_on_until_it_doubles(self):
        self.lines(self.tree, 'src/f0.py', 210)
        self.assertTrue(self.source(self.tree))
        again = self.open(cwd=self.tree)
        self.assertIn('210', again['brief'])
        self.votes(again, FIX, FIX, FIX, start=10)
        self.assertEqual(self.count(again, cwd=self.tree)[0], 0)
        self.assertEqual(self.source(self.tree), '')
        self.lines(self.tree, 'src/f0.py', 430)
        self.assertTrue(self.source(self.tree))


class DeveloperTest(VoteBase):
    def test_his_word_wins_over_a_vote(self):
        self.voted(FEATURE, FEATURE, FEATURE)
        self.assertTrue(self.source())
        said = 'esto es apoyo, un arreglo pequeño'
        self.assertEqual(self.role('support', '--order', said).returncode, 3)
        self.typed(said)
        self.assertEqual(self.role('support', '--order', said).returncode, 0)
        self.assertEqual(self.source(), '')

    def test_he_calls_it_a_small_fix(self):
        self.typed('es un arreglo pequeño')
        self.assertEqual(self.role('support', '--order', 'es un arreglo pequeño').returncode, 0)

    def test_the_word_in_another_sense(self):
        for said in ('arregla el formulario de soporte', 'esto no es apoyo, es algo nuevo'):
            self.typed(said)
            self.assertEqual(self.role('support', '--order', said).returncode, 3, said)
