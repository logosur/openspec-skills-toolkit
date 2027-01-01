"""Third attack on the gate of the root: the command that «names it», and what the line of the round leaves out (H53).

Written by the refuter and not by the author. Each test says what should happen; the ones that fail are the findings."""
import unittest

from scripts.toolkit.tests.pieces.test_root_gate_refuted import HIDDEN, PUBLISH
from scripts.toolkit.tests.pieces.test_root_gate_refuted_again import PUSH, Base2, root_effects


class NamedTest(Base2):
    """A carrier integrates while the root runs something that has the word in it and merges, pushes or tags nothing of the project."""
    WORDS = ('ask-queue add "after the merge, which one?" --default "No"', 'echo "waiting for the merge" && make lint', 'docker tag app:1 app:2',
             'python3 -m unittest tests.test_a; echo "before the merge: $?"', './tools/notes add "the push is done"', 'python3 tools/report.py --about tag',
             "session-nudge cli-a 'the merge is in'", 'openspec-list --grep merge', './tools/do push')

    def test_the_word_in_a_text(self):
        self.carried()
        self.subagent('a1', ago_s=0)
        for command in self.WORDS:
            with self.subTest(command=command):
                before = root_effects.report_text(self.key, 0).count('ROOT executed')
                event = self.begin(command)
                other = self.begin('npm run ship', agent_id='a1', cwd=self.tree)
                self.run_it(PUBLISH)
                self.end(dict(other, agent_id='a1', cwd=self.tree))
                self.assertEqual((self.end(event), self.told()), ('', []))
                self.assertEqual(root_effects.report_text(self.key, 0).count('ROOT executed'), before)

    def test_the_word_in_a_text_when_it_only_counts(self):
        """The mode that is installed: the round says «hechas por ella»."""
        self.carried()
        self.subagent('a1', ago_s=0)
        self.count()
        event = self.begin(self.WORDS[1])
        other = self.begin('npm run ship', agent_id='a1', cwd=self.tree)
        self.run_it(PUBLISH)
        self.end(dict(other, agent_id='a1', cwd=self.tree))
        self.end(event)
        self.assertNotIn('hechas por ella', root_effects.round_text(self.key, 0))

    def test_a_script_that_says_it(self):
        """The other side: when it really names it, it counts although the carrier is there. Ruling of the coordinator: an argument of
        another program never says it, so `./tools/do push` is a fact."""
        self.ready()
        for command in ("bash -c 'git merge -q --no-ff -m join fix/y && git push -q origin main'", 'npm run merge', 'make release', 'composer deploy'):
            with self.subTest(command=command):
                self.work(f'w{len(command)}')
                event = self.tool('Bash', session='cli-sup', tool_use_id='toolu_q', tool_input={'command': command})
                if not self.reason(event):
                    self.assertTrue(self.does(f'git merge -q --no-ff -m join fix/y && {PUSH}', hidden=command))


class RoundTest(Base2):
    def beside(self, does):
        event = self.begin(HIDDEN)
        self.run_it(does)
        self.end(event)
        self.told()

    def test_more_than_five_facts(self):
        """Seven moves: the round gives them all, or says how many it leaves out."""
        self.ready()
        for _ in range(7):
            self.beside(PUBLISH)
        text = root_effects.round_text(self.key, 0)
        self.assertIn('Faltan aquí 2: están en `supervisor-lock root-gate --report`', text)
        self.assertTrue(text.count('moved to') >= 7 or '7' in text.split('culpar a nadie')[1].split(':')[0] or ' more' in text, text)

    def test_a_file_and_a_publication(self):
        """A file of the product written by a route that is not read is said also when something was published."""
        self.ready()
        self.beside('date +%N > src/a.py')
        self.git('checkout', '-q', 'src/a.py')
        self.beside(PUBLISH)
        self.assertIn('src/a.py', root_effects.round_text(self.key, 0))


class AloneTest(Base2):
    def test_it_brings_what_was_published(self):
        """Alone, with the work of a mission already in the remote: to bring it here is not to merge it."""
        self.carried()
        self.work()
        self.git('push', '-q', 'origin', 'fix/y:main', cwd=self.tree)
        self.told()
        self.assertEqual(self.does('git merge -q --ff-only origin/main'), '')
        self.assertEqual([line for line in self.told() if line.startswith('ROOT')], [])

    def test_a_commit_without_a_mission_after_one_of_a_mission(self):
        """Pushed by somebody between two looks, on top of an integration: it has no mission and its line is not lost."""
        self.ready()
        self.run_it(f'git merge -q --no-ff -m join fix/y && {PUSH}')
        self.run_it('date +%N > src/new && git add -A && git commit -qm "nobody knows" && ' + PUSH)
        said = self.told()
        self.assertIn('nobody knows', ' '.join(said) + root_effects.round_text(self.key, 0))


if __name__ == '__main__':
    unittest.main()
