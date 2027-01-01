"""R9 of proportionate-effort: a process the developer decided in his own words counts instead of the vote."""
import json
import os
import time
import unittest

from scripts.toolkit.tests.pieces.test_mission_cmd import CommandBase, missions

WORDS = 'Take the whole workflow for this one'


class ProcessTest(CommandBase):
    def said(self, text, cli='cli-sup'):
        row = {'type': 'user', 'timestamp': time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime()),
               'origin': {'kind': 'human'}, 'message': {'role': 'user', 'content': text}}
        self.write(os.path.join(self.home, 'projects', 'demo'), f'{cli}.jsonl', json.dumps(row) + '\n')

    def feature(self, *extra, code=0):
        return self.run_('open', '--goal', 'export the invoices', '--source', 'order:message 1', '--slug', 'export-invoices',
                         '--dir', self.repo, *extra, code=code)

    def test_his_words_open_it_without_votes(self):
        self.said(f'{WORDS}, please.')
        self.feature('--process', 'steps', '--his-words', WORDS)
        vote = missions.all(self.key)[0]['vote']
        self.assertEqual((vote['result'], vote['by'], vote['votes']), ('steps', 'developer', []))
        self.assertIn('whole workflow', vote['words'].lower())

    def test_in_the_session_named(self):
        self.said(f'{WORDS}.', cli='cli-other')
        self.feature('--process', 'direct', '--his-words', WORDS, '--session', 'cli-other')

    def test_words_he_did_not_write_are_refused_and_the_vote_is_named(self):
        text = self.feature('--process', 'steps', '--his-words', WORDS, code=3)
        self.assertIn('--votes', text)
        self.assertIn('--votes', self.feature('--process', 'steps', code=3))
        self.assertEqual(missions.all(self.key), [])


if __name__ == '__main__':
    unittest.main()
