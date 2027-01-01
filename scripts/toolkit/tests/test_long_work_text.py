"""The shipped rule on long-running work: its section and three questions exist, and the file stays within the size the
subagent-orchestration spec allows for a text loaded in every session. Only files are read."""
import unittest

from scripts.toolkit.paths import REPO_ROOT

RULE = REPO_ROOT / 'global/rules/orquestacion-de-subagentes.md'


class LongWorkRule(unittest.TestCase):
    def test_the_section_asks_its_three_questions(self):
        section = RULE.read_text(encoding='utf-8').partition('\n## Lo que tarda se justifica o se corta\n')[2]
        for question in ('1. qué ha producido', '2. en qué se le va el tiempo', '3. a qué hora termina'):
            with self.subTest(question=question):
                self.assertIn(f'\n  {question}', section)

    def test_the_rule_stays_short(self):
        self.assertLessEqual(len(RULE.read_text(encoding='utf-8').splitlines()), 20)


if __name__ == '__main__':
    unittest.main()
