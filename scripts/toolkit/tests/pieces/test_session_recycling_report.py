"""Session recycling, measuring (`recycle --report`): what each recycle of the last days did to the context."""
import json
import os
import time

from scripts.toolkit.tests.pieces import test_session_recycling_apply as ap
from scripts.toolkit.tests.pieces import test_session_recycling_baton as bt


class ReportTest(ap.ApplyBase):
    def report(self, *extra):
        r = self.recycle('--report', '--json', *extra)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)['recycles']

    def picked_up(self, applied_ago=1800, cleared_ago=1700, picked_ago=1500, calls=(100000,) + (110000,) * 19, **extra):
        self.put_marker(applied_at=time.time() - applied_ago, cleared_at=time.time() - cleared_ago,
                        picked_up_at=time.time() - picked_ago, role='supervisor', trigger='T7', ctx_before=250000,
                        cli_before='cli-sup', transcript_before=None, **extra)
        self.record('local_sup', 'Supervisora de demo', titleSource='tool', cliSessionId='cli-new')
        self.transcript('cli-new', *[self.call(ctx, bt.iso(time.time() - 1600 + n)) for n, ctx in enumerate(calls)])

    def test_one_recycle_shows_the_context_before_and_after_and_the_pickup_delay(self):
        self.picked_up(calls=(110000,) * 20)
        entry = self.report()[0]
        self.assertEqual((entry['role'], entry['trigger'], entry['ctx_before']), ('supervisor', 'T7', 250000))
        self.assertEqual((entry['ctx_first_after'], entry['ctx_mean_after'], entry['calls_after']), (110000, 110000, 20))
        self.assertEqual(entry['pickup_delay_s'], 200)
        self.assertTrue(entry['cleared'] and entry['picked_up'])

    def test_only_the_first_twenty_calls_count(self):
        self.picked_up(calls=(100000,) * 20 + (400000,) * 5)
        entry = self.report()[0]
        self.assertEqual((entry['ctx_mean_after'], entry['calls_after']), (100000, 20))

    def test_a_recycle_older_than_the_days_is_left_out(self):
        self.picked_up(applied_ago=9 * 86400, cleared_ago=9 * 86400 - 60, picked_ago=9 * 86400 - 120)
        self.assertEqual(self.report(), [])
        self.assertEqual(len(self.report('--days', '10')), 1)

    def test_a_recycle_not_cleared_yet_has_no_after_numbers(self):
        self.put_marker(applied_at=time.time() - 120, role='supervisor', trigger='T7', ctx_before=250000, cli_before='cli-sup')
        entry = self.report()[0]
        self.assertEqual((entry['cleared'], entry['ctx_mean_after'], entry['pickup_delay_s']), (False, None, None))

    def test_an_older_recycle_survives_in_the_history_log(self):
        self.picked_up()
        folder = os.path.join(self.supervisor, 'history')
        os.makedirs(folder, exist_ok=True)
        old = time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime(time.time() - 86400))
        with open(os.path.join(folder, self.key + '.log'), 'w') as handle:
            handle.write(f'{old} recycle applied local_box role=questions trigger=T1 ctx=140000\n')
        entries = self.report()
        self.assertEqual(sorted(e['session'] for e in entries), ['local_box', 'local_sup'])
        old_entry = next(e for e in entries if e['session'] == 'local_box')
        self.assertEqual((old_entry['ctx_before'], old_entry['source'], old_entry['ctx_mean_after']), (140000, 'log', None))

    def test_it_reads_only_and_works_with_the_option_off(self):
        self.picked_up()
        self.write_config(enabled=False)
        before = self.read(os.path.join(self.supervisor, 'recycle', 'local_sup.json'))
        self.assertEqual(len(self.report()), 1)
        self.assertEqual(self.read(os.path.join(self.supervisor, 'recycle', 'local_sup.json')), before)

    def test_the_plain_output_has_one_line_per_recycle(self):
        self.picked_up()
        out = self.recycle('--report').stdout.strip().splitlines()
        self.assertEqual(len(out), 1)
        self.assertIn('ctx_before=250000', out[0])
