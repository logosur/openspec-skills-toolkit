"""Two things that the rules of R16e promise, found by who attacked them."""
from scripts.toolkit.tests.pieces import test_background_share as share

SHELL = ("source /home/user/.claude/shell-snapshots/snapshot-bash-abc.sh 2>/dev/null || true && "
         "eval 'python3 serve_the_covers.py' < /dev/null && pwd -P >| /tmp/claude-abc-cwd")
# what the CLI puts before the command today, shortened: an `eval` of its own is in it
NEWER = SHELL.replace("eval 'python3", "{ \\builtin unset -f -- 'which'; } >/dev/null 2>&1 || true && { 'eval' 'case \"${LD_LIBRARY_PATH:-/}\" in "
                      "*) unset -v __lib;; esac' 2>/dev/null || :; } && eval 'cd /srv/demo && python3")


class RefutedSigningTest(share.ShareBase):
    WHY = share.OwnerTest.WHY
    signed = share.OwnerTest.signed

    def test_whoever_launched_the_work_does_not_sign_for_it(self):
        """R16e: the signer neither launched the work nor is the work. Nor is a helper of that work, nor who launched its launcher."""
        def scenario(w):
            w.unsupervised()
            boss = w.helper('boss', 'orquestar la pantalla')
            w.call(boss, 'Agent', {'description': 'implementar la pantalla', 'prompt': 'implementar la pantalla'}, result=None)
            work, said = w.helper('worker', 'implementar la pantalla', by='boss'), {}
            below, aside = w.helper('below', 'mirar una parte', by='worker'), w.helper('aside', 'revisar lo que tarda', by='boss')

            def script(minute):
                share.writes(w, work, minute)
                if minute == 125:
                    for name, thread in (('boss', boss), ('below', below), ('aside', aside)):
                        said[name] = self.signed(w, thread, '--until', w.case_time(200), task='worker')[0]
            w.run(0, script, range(5, 130, 5))
            return said
        self.assertEqual(self.replay(scenario), {'boss': 2, 'below': 2, 'aside': 0})

    def test_the_notice_to_the_owner_names_the_program_and_not_the_shell_around_it(self):
        for shell in (SHELL, NEWER):
            def scenario(w):
                w.unsupervised()
                w.timer = True
                w.loose(['/usr/bin/bash', '-c', shell])
                w.run(0, None, range(0, 6 * 60 + 1, 10))
                return [text for _, who, text in w.log if who == 'owner']
            with self.subTest(shell=shell):
                told = self.replay(scenario)
                self.assertTrue(told)
                self.assertIn('serve_the_covers.py', told[0])
                self.assertNotIn('shell-snapshots', told[0])

    def test_nor_do_the_lines_of_the_session_and_its_supervisor(self):
        def scenario(w):
            w.loose(['/usr/bin/bash', '-c', NEWER])
            w.say('cli-a', 'espero')
            w.run(0, None, range(0, 6 * 60 + 1, 5))
            return [(who, text) for _, who, text in w.log]
        told = self.replay(scenario)
        self.assertEqual({who for who, text in told if 'serve_the_covers.py' in text}, {'session', 'supervisor'})
        self.assertFalse([text for _, text in told if 'shell-snapshots' in text or '__lib' in text])
