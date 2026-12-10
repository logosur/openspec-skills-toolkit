"""Session recycling, signals and the Stop gate (tasks 5.1 and 5.2): the `RECYCLE` line of `beat` and `wait`, and the Stop
block of the lock owner."""
import json
import os

from scripts.toolkit.tests.pieces import test_session_recycling_hook as hk


class SignalBase(hk.HookBase):
    def beat(self):
        r = self.run_cli('beat', '--dir', self.repo_dir, '--session', 'local_sup', '--state', 'running')
        self.assertEqual(r.returncode, 0, r.stderr)
        return r

    def wait(self, *extra, timeout='3'):
        r = self.run_cli('wait', '--dir', self.repo_dir, '--owner', 'local_sup', '--timeout', timeout, '--interval', '0.2',
                         *extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def lines(self, text):
        return [line for line in text.splitlines() if line.startswith('RECYCLE ')]


class BeatTest(SignalBase):
    def test_a_runnable_recycle_is_printed_on_stderr(self):
        r = self.beat()
        self.assertEqual(self.lines(r.stderr), ['RECYCLE local_sup supervisor T7 ctx=260000 saving=143000 runnable'])
        self.assertEqual(self.lines(r.stdout), [])

    def test_a_held_recycle_prints_nothing(self):
        self.merge_in_progress()
        self.assertEqual(self.lines(self.beat().stderr), [])

    def test_with_the_option_off_beat_is_unchanged(self):
        self.write_config(enabled=False)
        path = os.path.join(self.supervisor, 'recycle-state.json')
        if os.path.exists(path):
            os.unlink(path)
        self.assertEqual(self.lines(self.beat().stderr), [])
        self.assertFalse(os.path.exists(path))

    def test_nothing_is_printed_when_nothing_is_due(self):
        self.set_context(100000)
        self.assertEqual(self.lines(self.beat().stderr), [])


class WaitTest(SignalBase):
    def test_a_cycle_watcher_exits_with_the_line_once(self):
        out = self.wait()
        self.assertEqual(len(self.lines(out)), 1, out)
        self.assertIn('T7', out)
        self.assertEqual(self.lines(self.wait()), [])

    def test_a_guard_watcher_announces_a_helper_once_per_idle_stretch(self):
        self.write_config(max_context_tokens=0)
        self.set_context(100000)
        self.set_context(140000, who='closer', idle_min=61)
        first = self.wait('--guard')
        self.assertTrue(any(l.startswith('RECYCLE local_closer closer T1') for l in self.lines(first)), first)
        self.assertEqual(self.lines(self.wait('--guard')), [])
        self.set_context(140000, who='closer', idle_min=5)        # it worked: the stretch ended
        self.assertEqual(self.lines(self.wait('--guard')), [])
        self.set_context(140000, who='closer', idle_min=70)       # a new idle stretch is a new episode
        self.assertTrue(any(l.startswith('RECYCLE local_closer') for l in self.lines(self.wait('--guard'))))

    def test_a_held_recycle_is_not_signalled_until_it_can_run(self):
        self.merge_in_progress()
        self.assertEqual(self.lines(self.wait()), [])
        os.unlink(os.path.join(self.repo_dir, '.git', 'MERGE_HEAD'))
        self.assertEqual(len(self.lines(self.wait())), 1)

    def test_the_second_crossing_is_signalled_again(self):
        self.assertEqual(len(self.lines(self.wait())), 1)
        self.set_context(120000)
        self.assertEqual(self.lines(self.wait()), [])
        self.set_context(215000)
        self.assertEqual(len(self.lines(self.wait())), 1)

    def test_with_the_option_off_wait_does_not_signal(self):
        self.write_config(enabled=False)
        self.assertEqual(self.lines(self.wait()), [])


class StopGateTest(SignalBase):
    def test_a_runnable_recycle_blocks_the_owner_up_to_the_limit(self):
        first = self.stop(armed=True)
        self.assertIn('recycle --apply --session local_sup --target self', first)
        self.assertIn('baton --lint', first)
        self.assertIn('RECYCLE local_sup supervisor T7', first)
        self.assertIn('recycle --apply', self.stop(armed=True))
        self.assertEqual(self.stop(armed=True), '')            # stop_blocks_max is 2
        self.assertIn('recycle block limit reached', self.hook_log())

    def test_a_helper_block_names_the_target_and_the_message(self):
        self.write_config(max_context_tokens=0)
        self.set_context(100000)
        self.set_context(140000, who='closer', idle_min=61)
        self.recycle('--json')   # the full evaluation (`wait`, `recycle`): the Stop hook reads no helper transcript (D15.22)
        reason = self.stop(armed=True)
        self.assertIn('--target local_closer', reason)
        self.assertIn('send_message', reason)

    def test_a_held_recycle_never_blocks(self):
        self.merge_in_progress()
        self.assertNotIn('recycle --apply', self.stop(armed=True))

    def test_a_new_episode_blocks_again(self):
        self.stop(armed=True)
        self.stop(armed=True)
        self.assertEqual(self.stop(armed=True), '')
        self.set_context(120000)
        self.stop(armed=True)
        self.set_context(220000)
        self.assertIn('recycle --apply', self.stop(armed=True))

    def test_the_option_off_never_blocks(self):
        self.write_config(enabled=False)
        self.assertNotIn('recycle', self.stop(armed=True))

    def test_a_recycle_and_a_reports_notice_in_the_same_stop_come_in_one_block_recycle_first(self):
        # reports on: the demo registry has no objectives table, so the reports lint link has something to say in this Stop
        self.config_values['reports'] = {'enabled': True}
        self.write_config()
        reason = self.stop(armed=True)
        recycle = reason.find('recycle --apply --session local_sup --target self')
        reports = reason.find('no hay tabla de objetivos')
        self.assertGreaterEqual(recycle, 0, reason)
        self.assertGreater(reports, recycle, reason)                       # the recycle text first, the reports one after
        self.assertIn('\n\n', reason[recycle:reports])                    # joined as paragraphs of one reason
        self.assertEqual(reason.count('no hay tabla de objetivos'), 1)

    def test_the_developers_message_comes_first(self):
        # a developer block, when there is one, takes the turn before the recycle one (the order of the chain)
        with open(os.path.join(os.path.dirname(__file__), '../../../../global/scripts/lib/supervisor/hook.py')) as handle:
            text = handle.read()
        chain = text[text.index('reason = first_block(('):]
        self.assertLess(chain.index('developer.developer_block'), chain.index('recycle.stop_block'))
        self.assertLess(chain.index('interrupted.cut_block'), chain.index('recycle.stop_block'))
        self.assertLess(chain.index('titles.stop_block'), chain.index('recycle.stop_block'))
