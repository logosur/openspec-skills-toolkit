"""Two things the rules of R16e promise and the program does not do yet."""
from scripts.toolkit.tests.pieces import test_background_share as share

SHELL = ("source /home/user/.claude/shell-snapshots/snapshot-bash-abc.sh 2>/dev/null || true && "
         "eval 'python3 serve_the_covers.py' < /dev/null && pwd -P >| /tmp/claude-abc-cwd")


class RefutedSigningTest(share.ShareBase):
    WHY = share.OwnerTest.WHY
    signed = share.OwnerTest.signed

    def test_whoever_launched_the_work_does_not_sign_for_it(self):
        """R16e: the signer neither launched the work nor is the work. A helper that launched a helper does, today."""
        def scenario(w):
            w.unsupervised()
            boss = w.helper('boss', 'orquestar la pantalla')
            w.call(boss, 'Agent', {'description': 'implementar la pantalla', 'prompt': 'implementar la pantalla'}, result=None)
            work, said = w.helper('worker', 'implementar la pantalla'), {}

            def script(minute):
                share.writes(w, work, minute)
                if minute == 125:
                    said['boss'] = self.signed(w, boss, '--until', w.case_time(200), task='worker')[0]
            w.run(0, script, range(5, 130, 5))
            return said['boss']
        self.assertEqual(self.replay(scenario), 2)

    def test_the_notice_to_the_owner_names_the_program_and_not_the_shell_around_it(self):
        def scenario(w):
            w.unsupervised()
            w.timer = True
            w.loose(['/usr/bin/bash', '-c', SHELL])
            w.run(0, None, range(0, 6 * 60 + 1, 10))
            return [text for _, who, text in w.log if who == 'owner']
        told = self.replay(scenario)
        self.assertTrue(told)
        self.assertIn('serve_the_covers.py', told[0])
        self.assertNotIn('shell-snapshots', told[0])
