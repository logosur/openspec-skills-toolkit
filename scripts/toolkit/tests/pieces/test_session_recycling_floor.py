"""Session recycling, the floor: after a recycle the saving is measured against what the session held once it had
reloaded, so one that is back at that level is not recycled again."""
import json
import time

from scripts.toolkit.tests.pieces import test_session_recycling_apply as at
from scripts.toolkit.tests.pieces.test_session_recycling_detector import STAMP


class FloorTest(at.ApplyBase):
    def setUp(self):
        super().setUp()
        self.write_config(max_context_tokens=0)

    def turn(self, ctx, stop='tool_use'):
        rec = self.call(ctx)
        rec['message']['stop_reason'] = stop
        return rec

    @staticmethod
    def prompt(text, **extra):
        return {'type': 'user', 'timestamp': STAMP, 'message': {'content': text}, **extra}

    def reloaded_box(self, *records):
        """The questions session after its clear: a new conversation behind the same app session."""
        self.record('local_box', 'Sesión de preguntas de demo', titleSource='tool', cliSessionId='cli-box2')
        self.transcript('cli-box2', *records, idle_min=61)
        # a cleared helper is not due before it has its role text back: deliver it, as the supervisor does
        r = self.recycle('--wake-text', 'local_box')
        self.assertEqual(r.returncode, 0, r.stderr)

    def box(self):
        return self.rows()['local_box']

    def first_turn_of_the_reload(self):
        """128k on the first call; a skill and a reference later the turn ends at 155k, hook feedback included."""
        return [self.prompt('[role]', isMeta=True, origin={'kind': 'peer'}), self.turn(128000),
                self.prompt('skill text', isMeta=True), self.turn(150000, 'end_turn'),
                self.prompt('Stop hook feedback: more', isMeta=True), self.turn(155000, 'end_turn')]

    def apply_on_the_box(self):
        # idle longer than the reloaded conversation: an idle episode is named by the second of the last activity, so two
        # transcripts written in the same second with the same idle time would be one episode, already served
        self.set_context(182000, who='box', idle_min=90)
        r = self.apply('local_box')
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_a_session_back_at_its_reloaded_context_is_not_due(self):
        self.apply_on_the_box()
        self.reloaded_box(*self.first_turn_of_the_reload())
        row = self.box()
        self.assertEqual((row['due'], row['saving']), (False, 0))
        self.assertEqual(self.marker('local_box')['ctx_after'], 155000)

    def test_one_that_grew_well_past_it_is_due_again(self):
        self.apply_on_the_box()
        later = [self.prompt('next', isMeta=True, origin={'kind': 'peer'}), self.turn(190000, 'end_turn')]
        self.reloaded_box(*self.first_turn_of_the_reload(), *later)
        row = self.box()
        self.assertEqual((row['due'], row['saving']), (True, 35000))

    def test_an_unfinished_first_turn_measures_nothing(self):
        self.apply_on_the_box()
        self.reloaded_box(self.prompt('[role]'), self.turn(140000))
        self.assertEqual(self.box()['saving'], 40000)   # the estimate: 140000 - 100000
        self.assertNotIn('ctx_after', self.marker('local_box'))

    def test_the_floor_outlives_the_next_recycle_until_it_is_measured(self):
        self.apply_on_the_box()
        self.reloaded_box(*self.first_turn_of_the_reload(), self.prompt('next'), self.turn(190000, 'end_turn'))
        r = self.apply('local_box')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.marker('local_box')['ctx_floor'], 155000)
        r = self.recycle('--done', 'local_box', '--result', 'declined')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.box()['saving'], 35000)

    def cleared_then_declined(self):
        """The recycle happens (cleared, role text delivered) before anything measures it, and the supervisor then turns
        down the next signal with `--done … declined`, which is written on the same marker."""
        self.apply_on_the_box()
        self.assertEqual(self.recycle('--done', 'local_box', '--result', 'queued').returncode, 0)
        self.reloaded_box(*self.first_turn_of_the_reload())
        r = self.recycle('--done', 'local_box', '--result', 'declined')
        self.assertEqual(r.returncode, 0, r.stderr)
        marker = self.marker('local_box')
        for stamp in ('applied_at', 'queued_at', 'cleared_at', 'picked_up_at', 'declined_at'):
            self.assertIsNotNone(marker.get(stamp), stamp)
        self.assertEqual((marker['cli_before'], marker.get('ctx_after'), marker.get('ctx_floor')), ('cli-box', None, None))

    def test_a_recycle_that_happened_counts_after_a_later_decline(self):
        self.cleared_then_declined()
        self.assertEqual(self.box()['saving'], 0)
        self.assertEqual(self.marker('local_box')['ctx_after'], 155000)

    def test_the_floor_outlives_repeated_declines_and_the_next_recycle(self):
        self.cleared_then_declined()
        for _ in range(2):
            self.assertEqual(self.recycle('--done', 'local_box', '--result', 'declined').returncode, 0)
        # two hours later the decline no longer holds, and the session has grown: recycled again
        self.put_marker('local_box', **dict(self.marker('local_box'), declined_at=time.time() - 3 * 3600))
        self.transcript('cli-box2', *self.first_turn_of_the_reload(), self.prompt('next'), self.turn(190000, 'end_turn'),
                        idle_min=65)
        r = self.apply('local_box')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(self.marker('local_box')['ctx_floor'], 155000)

    def test_a_declined_recycle_that_never_cleared_measures_nothing(self):
        self.apply_on_the_box()
        self.assertEqual(self.recycle('--done', 'local_box', '--result', 'declined').returncode, 0)
        # a new conversation later on is not the reload of that recycle
        self.record('local_box', 'Sesión de preguntas de demo', titleSource='tool', cliSessionId='cli-box2')
        self.transcript('cli-box2', *self.first_turn_of_the_reload(), idle_min=61)
        self.assertEqual(self.box()['saving'], 55000)   # the estimate: 155000 - 100000
        self.assertNotIn('ctx_after', self.marker('local_box'))

    def test_a_supervisor_is_measured_by_what_it_held_at_its_pick_up(self):
        self.put_marker(applied_at=1, picked_up_at=2, ctx_after=170000, cli_before='cli-old')
        self.set_context(175000)
        self.assertEqual(json.loads(self.recycle('--json').stdout)['sessions'][0]['saving'], 5000)
