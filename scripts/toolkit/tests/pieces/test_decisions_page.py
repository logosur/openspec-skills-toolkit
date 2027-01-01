"""`ask-queue decide` and `ask-queue page`: what was decided is told, not asked (change supervision-hierarchy, I6, I7)."""
import json
import os
import re
import subprocess
import sys
import unittest
from html.parser import HTMLParser

from scripts.toolkit.tests.pieces import test_ask_queue
from scripts.toolkit.tests.pieces.test_question_queue import SESSION, QuestionBase


class Balanced(HTMLParser):
    """Fails on a tag that does not close: what a text with markup would leave."""
    def __init__(self):
        super().__init__()
        self.open = []

    def handle_starttag(self, tag, attrs):
        if tag != 'meta':
            self.open.append(tag)

    def handle_endtag(self, tag):
        assert self.open.pop() == tag, tag


class PageTest(QuestionBase):
    def decide(self, decision='The list goes by date', cost='low', undo='Change the order in the settings', *flags, ok=True):
        done = self.run_cli('decide', '--project', self.project, '--decision', decision, '--reason', 'Every other list does',
                            '--undo', undo, '--undo-cost', cost, *flags)
        self.assertEqual(done.returncode, 0 if ok else 2, done.stderr)
        return done.stdout.strip() if ok else done.stderr

    def page(self, *flags):
        done = self.run_cli('page', '--project', self.project, *flags)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.path = done.stdout.strip()
        if self.path == 'nothing new to show':
            return ''
        with open(self.path, encoding='utf-8') as fh:
            text = fh.read()
        parser = Balanced()
        parser.feed(text)
        self.assertEqual(parser.open, [])
        return text

    def shown(self):
        done = self.run_cli('page', '--project', self.project, '--shown')
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def register(self):
        return json.loads(self.run_cli('page', '--project', self.project, '--json').stdout)

    def test_the_dear_one_goes_first_with_what_undoing_it_costs(self):
        for n in range(9):
            self.decide(f'Text number {n}', 'none' if n % 2 else 'low')
        self.decide('The data of the server moved to the new table', 'high', 'Restore the copy of that day, two hours')
        text = self.page()
        titles = re.findall(r'<li.*?<h[23]>(.*?)</h[23]>', text)
        self.assertEqual(len(titles), 10)
        self.assertEqual(titles[0], 'The data of the server moved to the new table')
        first = text.split('<li>')[1]
        self.assertIn('Restore the copy of that day, two hours', first)
        self.assertIn('Deshacerla cuesta mucho', first)
        self.assertEqual(re.findall(r'class="n">(\d+)<', text), [str(n) for n in range(1, 11)])
        self.assertEqual(titles[1:], [f'Text number {n}' for n in (0, 2, 4, 6, 8, 1, 3, 5, 7)])

    def test_it_asks_nothing(self):
        self.decide()
        text = self.page()
        self.assertNotIn('?', re.sub(r'<style>.*?</style>', '', text))
        self.assertNotIn('<button', text)
        self.assertIn('no hay que confirmar nada', text)
        self.assertNotRegex(text, r'(src|href)="http')     # nothing is loaded from outside

    def test_shown_once_and_then_only_the_new_ones(self):
        first = self.decide('The first')
        self.assertIn('The first', self.page())
        self.assertIn('The first', self.page(), 'a page that was not put in front of him is made again')
        late = self.decide('Decided after the page was made')
        self.assertIn('shown: 1 decisions', self.shown())
        text = self.page()
        self.assertIn('Decided after', text)
        self.assertNotIn('The first', text)
        self.shown()
        self.assertEqual(self.page(), '')
        rows = {d['id']: d for d in self.register()}
        self.assertEqual((rows[first]['n'], rows[late]['n']), (1, 1))
        self.assertTrue(rows[first]['shown_ts'])
        self.assertEqual(rows[first]['session'], SESSION)

    def test_he_changes_one_and_the_register_keeps_both(self):
        old = self.decide('By date')
        self.page()
        self.shown()
        new = self.decide('By name, as he said', 'low', 'Order it by date again', '--replaces', old)
        text = self.page()
        self.assertIn('By name, as he said', text)
        self.assertNotIn('By date', re.findall(r'<li.*?<h[23]>(.*?)</h[23]>', text))
        self.assertEqual([(d['id'], d.get('replaces')) for d in self.register()], [(old, None), (new, old)])

    def test_one_changed_before_he_saw_it_is_not_on_the_page(self):
        old = self.decide('By date')
        self.decide('By name', 'low', 'x', '--replaces', old)
        self.assertEqual(re.findall(r'<li.*?<h[23]>(.*?)</h[23]>', self.page()), ['By name'])
        self.assertIn('no such decision', self.decide('By size', 'low', 'x', '--replaces', 'd1-x', ok=False))
        self.assertEqual(len(self.register()), 2)

    def test_the_choice_of_a_worker_has_the_same_fields(self):
        self.decide('The button goes below', 'none', 'Move it back', '--by', 'The carrier of the page mission', '--where',
                    'https://example.test/page')
        text = self.page()
        self.assertIn('The carrier of the page mission', text)
        self.assertIn('<a href="https://example.test/page">', text)

    def test_what_it_needs(self):
        for field in ('--decision', '--reason', '--undo'):
            values = {'--decision': 'd', '--reason': 'r', '--undo': 'u', field: ' '}
            done = self.run_cli('decide', '--project', self.project, '--undo-cost', 'low', *(x for kv in values.items() for x in kv))
            self.assertEqual(done.returncode, 2)
            self.assertIn(field, done.stderr)
        self.assertEqual(self.run_cli('decide', '--project', self.project, '--decision', 'd', '--reason', 'r', '--undo', 'u').returncode, 2)
        self.assertEqual(self.page(), '')
        self.assertEqual(self.run_cli('page', '--project', self.project, '--shown').returncode, 2)

    def test_admitted_questions_that_are_not_due_are_there_with_their_default(self):
        harmless = self.admitted('--default-kind', 'provisional', question='Which colour do you like?', default='The blue one', blocks='nada')
        self.edit(ts='2026-01-01T00:00:00+00:00')
        due = self.admitted('--order', 'do it', question='Which phone goes there?')
        self.put(question='Shall I go on?', blocks='nada')      # no reason: the session decides it
        text = self.page()
        self.assertEqual(re.findall(r'<li.*?<h[23]>(.*?)</h[23]>', text), ['Which colour do you like?'])
        self.assertIn('The blue one', text)
        self.assertIn('nobody here can determine it', text)     # who signed it, and why (I19)
        self.assertIn(due, self.run_cli('list', '--due', '--project', self.project).stdout)
        self.shown()
        self.assertEqual(self.page(), '', 'nothing new')
        self.decide()
        self.assertIn('Which colour', self.page(), 'it still waits')
        self.run_cli('answer', harmless, '--text', 'red')
        self.assertNotIn('Which colour', self.page())

    def test_texts_are_escaped_and_the_queue_does_not_take_a_decision_for_a_question(self):
        self.decide('<script>alert(1)</script> & "more"', 'low', '</li></ol><h1>x', '--where', 'javascript:alert(1)')
        text = self.page()
        self.assertNotIn('<script', text)
        self.assertNotIn('<a href', text)
        self.assertEqual(text.count('<h1>'), 1)
        self.assertEqual(self.listing(), [])
        self.assertEqual(self.run_cli('list').stdout.strip(), '(no items)')

    def test_out_and_two_at_once(self):
        out = os.path.join(self.tmp, 'docs', 'decisions.html')
        argv = [sys.executable, test_ask_queue.SCRIPT, 'decide', '--project', self.project, '--reason', 'r', '--undo', 'u', '--undo-cost', 'low']
        running = [subprocess.Popen([*argv, '--decision', f'Number {n}'], env=self.env, stdout=subprocess.DEVNULL) for n in range(8)]
        self.assertEqual({p.wait(30) for p in running}, {0})
        self.assertEqual(self.page('--out', out).count('<h2>'), 8)
        self.assertEqual(self.path, out)


if __name__ == '__main__':
    unittest.main()
