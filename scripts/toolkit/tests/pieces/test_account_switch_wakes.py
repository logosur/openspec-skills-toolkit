"""After an account switch every stopped supervisor wakes up, or is in a question its owner sees (change
account-switch-wakes).

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_account_switch_wakes -v   (from the repository root)

The event is shaped like a real one: sixteen stopped sessions, a plan with little quota, and an account that had been at
its limit for seventeen hours, so the supervisors' heartbeats are that old. Every home, lock, transcript and record is
synthetic: no real session is read or written to.
"""
import argparse
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import tempfile
import time
import unittest
from datetime import datetime, timezone
from unittest import mock

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces._fake_approval import FakeApproval
from scripts.toolkit.tests.pieces._no_units import no_units

SCRIPT = str(REPO_ROOT / 'global' / 'scripts' / 'account-switch')
HOUR = 3600
LOW_CAP = ({'uuid': 'o2', 'organization_type': 'claude_pro'}, 'someone')
LARGE = ({'uuid': 'o2', 'organization_type': 'claude_max'}, 'someone')


def iso(epoch):
    return datetime.fromtimestamp(epoch, timezone.utc).isoformat()


class SwitchWorld(unittest.TestCase):
    SUPERVISORS = 10
    QUESTIONS = 2
    WORKERS = 4

    def notice(self, sid):
        """The exact text printed for that row: the gate passes no other as the switch's."""
        return self.mod.row_text(next(s for s in self.event['sessions'] if s['sessionId'] == sid))

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='switch-wakes-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state = os.path.join(self.tmp, 'state')
        self.home = os.path.join(self.tmp, 'home')
        self.locks = os.path.join(self.tmp, 'supervisor')
        self.config = os.path.join(self.tmp, 'config')
        for path in (self.state, self.home, self.config, os.path.join(self.locks, 'locks')):
            os.makedirs(path)
        no_units(self)
        self.fake = FakeApproval(self.tmp)
        self.pct = 0
        self.plan = LOW_CAP
        env = mock.patch.dict(os.environ, {
            'HOME': self.home, 'ACCOUNT_SWITCH_STATE': self.state, 'SUPERVISOR_LOCK_HOME': self.locks,
            'CLAUDE_TOOLKIT_CONFIG_DIR': self.config, 'SUPERVISOR_RESUME_APPROVAL': self.fake.path,
            'ACCOUNT_SWITCH_APP_SESSIONS': os.path.join(self.tmp, 'app'),
            'ACCOUNT_SWITCH_PROJECTS': os.path.join(self.tmp, 'projects'), 'SUPERVISOR_NOTIFY': '',
            'RESUME_APPROVAL_STATE': os.path.join(self.tmp, 'approval')})
        env.start()
        self.addCleanup(env.stop)
        self.mod = self.module()
        self.settled = set()
        self.real_settled = self.mod.settled
        for name, value in (('cli_profile', lambda *a, **k: self.plan),
                            ('usage', lambda *a, **k: {'five_hour': {'utilization': self.pct}}),
                            ('settled', self.is_settled)):
            patch = mock.patch.object(self.mod, name, side_effect=value)
            patch.start()
            self.addCleanup(patch.stop)
        self.event = self.write_event()

    def he_decides(self):
        """The approval that still asks him: only under `decided_by: "him"`, never by default."""
        with open(os.path.join(self.config, 'resume-approval.json'), 'w') as fh:
            json.dump({'decided_by': 'him'}, fh)

    def is_settled(self, s, since):
        return s['sessionId'] in self.settled

    def module(self):
        loader = importlib.machinery.SourceFileLoader('account_switch_wakes', SCRIPT)
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader('account_switch_wakes', loader))
        loader.exec_module(mod)
        return mod

    def lock(self, key, beat, **fields):
        with open(os.path.join(self.locks, 'locks', key + '.json'), 'w') as fh:
            json.dump(dict({'key': key, 'project': key, 'heartbeat': iso(beat)}, **fields), fh)

    def row(self, name, kind, title, **more):
        return dict({'sessionId': 'local_' + name, 'cliSessionId': 'cli_' + name, 'title': title, 'kind': kind,
                     'cwd': self.tmp}, **more)

    def write_event(self):
        """The titles sort the questions sessions and the workers before every supervisor."""
        at = time.time() - 60
        rows = [self.row(f'q{i}', 'questions', f'Ask {i}', asked=[f'item{i}']) for i in range(self.QUESTIONS)]
        rows += [self.row(f'w{i}', 'hard', f'Build {i}') for i in range(self.WORKERS)]
        for i in range(self.SUPERVISORS):
            rows.append(self.row(f'sup{i}', 'hard', f'Supervision {i}'))
            self.lock(f'project{i}', at - 17 * HOUR, session_id=f'local_sup{i}',
                      mailbox=f'local_q{i}' if i < self.QUESTIONS else None)
        event = {'id': 'switch-1', 'at': at, 'from': ['a', 'o1'], 'to': ['b', 'o2'], 'claimed_by': 'caller',
                 'claimed_at': at, 'done': False, 'sessions': rows, 'admission': {}}
        self.save(event)
        return event

    def save(self, event):
        with open(os.path.join(self.state, 'event.json'), 'w') as fh:
            json.dump(event, fh)

    def admit(self):
        self.mod.admit_resume(self.event)
        return self.sendable()

    def sendable(self):
        return [s['sessionId'] for s in self.event['sessions']
                if not s.get('resume_deferred') and not self.mod.settled(s, self.event['at'])]

    def why(self):
        return {s['sessionId']: s.get('resume_why') for s in self.event['sessions']}

    def next_wave(self):
        self.event['admission']['wave_at'] -= 11 * 60

    def load(self, name):
        path = str(REPO_ROOT / 'global' / name)
        loader = importlib.machinery.SourceFileLoader(name.replace('/', '_').replace('-', '_'), path)
        mod = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(mod)
        return mod

    def command(self, name, **args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = getattr(self.mod, name)(argparse.Namespace(**dict({'session': 'caller', 'force': False}, **args)))
        return code, out.getvalue()

    def stored(self):
        with open(os.path.join(self.state, 'event.json')) as fh:
            return json.load(fh)

    def supervisors(self):
        return [f'local_sup{i}' for i in range(self.SUPERVISORS)]


class OrderTests(SwitchWorld):
    """A. Supervisors first, then the questions sessions that owe a dialog, then the rest."""

    def test_a_supervisor_whose_heartbeat_is_as_old_as_the_limit_goes_first(self):
        self.assertEqual(['local_sup0', 'local_sup1'], self.admit())

    def test_every_supervisor_goes_before_any_questions_session_and_those_before_the_rest(self):
        order = []
        for _ in range(8):
            now = self.admit()
            order += now
            self.settled |= set(now)
            self.next_wave()
        self.assertEqual(set(self.supervisors()), set(order[:10]))
        self.assertEqual({'local_q0', 'local_q1'}, set(order[10:12]))
        self.assertEqual(4, len(order[12:]))

    def test_a_lock_that_names_nobody_in_the_list_changes_nothing(self):
        for i in range(self.SUPERVISORS):
            self.lock(f'project{i}', time.time(), session_id='local_other')
        self.assertEqual(['local_q0', 'local_q1'], self.admit())


class SlotTests(SwitchWorld):
    """B. A row he has not approved, or refused, never takes a place in a wave."""

    def hold(self, names, verdict='WAIT'):
        self.fake.verdicts({'local_' + n: [verdict, 'tokens'] for n in names})

    def test_the_next_candidates_take_the_places_of_the_rows_that_wait_for_approval(self):
        self.hold(['sup0', 'sup1', 'sup2'])
        self.assertEqual(['local_sup3', 'local_sup4'], self.admit())
        self.assertEqual({'aprobación'}, {self.why()[f'local_sup{i}'] for i in range(3)})
        self.assertEqual(['local_sup3', 'local_sup4'], self.event['admission']['admitted'])

    def test_a_refused_row_takes_no_place_either(self):
        self.hold(['sup0'], 'DENIED')
        self.assertEqual(['local_sup1', 'local_sup2'], self.admit())
        self.assertEqual('denegada', self.why()['local_sup0'])

    def test_when_everything_waits_for_approval_the_wave_stays_open_and_the_first_yes_uses_it(self):
        everyone = [s['sessionId'][len('local_'):] for s in self.event['sessions']]
        self.hold(everyone)
        self.assertEqual([], self.admit())
        self.assertEqual({'aprobación'}, set(self.why().values()))
        self.hold([n for n in everyone if n != 'sup7'])
        self.assertEqual(['local_sup7'], self.admit())

    def test_a_place_given_before_the_approval_was_asked_is_given_back(self):
        self.assertEqual(['local_sup0', 'local_sup1'], self.admit())
        self.hold(['sup0'])
        self.assertEqual(['local_sup1', 'local_sup2'], self.admit())

    def test_a_wave_never_grows_beyond_its_size(self):
        self.hold(['sup0', 'sup1', 'sup2'])
        self.admit()
        self.fake.verdicts({})   # he said yes to the three: they wait for the next wave
        self.assertEqual(['local_sup3', 'local_sup4'], self.admit())
        self.assertEqual('cupo', self.why()['local_sup0'])
        self.settled |= {'local_sup3', 'local_sup4'}
        self.next_wave()
        self.assertEqual(['local_sup0', 'local_sup1'], self.admit())

    def test_no_new_wave_at_the_stop_percentage(self):
        self.admit()
        self.settled |= {'local_sup0', 'local_sup1'}
        self.next_wave()
        self.pct = 60
        self.assertEqual([], self.admit())


class SupervisorPassTests(SwitchWorld):
    """F. The optional pass of the supervisors after a switch: two per wave and the stop, on every plan."""

    def turn_on(self):
        with open(os.path.join(self.config, 'resume-approval.json'), 'w') as fh:
            json.dump({'enabled': True, 'decided_by': 'him', 'after_switch_supervisors': True}, fh)

    def test_a_large_plan_wakes_the_supervisors_in_waves_and_the_rest_at_once(self):
        self.plan = LARGE
        self.turn_on()
        now = self.admit()
        self.assertEqual({'local_sup0', 'local_sup1'}, set(now) & set(self.supervisors()))
        self.assertEqual(6, len(set(now) - set(self.supervisors())))
        self.settled |= set(now)
        self.assertEqual([], self.admit())
        self.next_wave()
        self.pct = 60
        self.assertEqual([], self.admit())
        self.pct = 59
        self.assertEqual(['local_sup2', 'local_sup3'], self.admit())

    def test_the_question_names_the_switch_only_with_the_key_on(self):
        self.admit()
        self.assertFalse([c for c in self.fake.admits() if '--switch' in c['args']])
        self.turn_on()
        self.next_wave()
        self.admit()
        self.assertIn('switch-1', self.fake.admits()[-1]['args'])

    def test_the_gate_names_the_switch_only_for_a_send_it_allows_as_one(self):
        self.turn_on()
        self.event['claimed_at'] = time.time()
        self.save(self.event)
        gate = self.load('hooks/cross-project-message-gate')
        for text, named in ((self.notice('local_sup0'), True), ('[cambio de cuenta] sigue', False), ('hola', False)):
            with self.subTest(text=text), mock.patch.object(gate, 'enabled', return_value=True):
                gate._RUN.update(switch=None)
                gate.note_switch(gate.account_switch_resume('local_sup0', {'message': text}, 'caller'))
                from supervisor import resume_admit
                with mock.patch.object(resume_admit, 'ask', return_value=None) as ask:
                    gate.ask_resume_ledger(resume_admit, 'caller', 'local_sup0', text, ['local_sup0'], 'x', False)
                self.assertEqual('switch-1' if named else None, ask.call_args.kwargs.get('switch'))


class AskHereTests(SwitchWorld):
    """The session that has the switch asks him, when he is in it; otherwise it says where the question will come."""

    def mine(self):
        stored = self.stored()
        stored.update(claimed_by='claimer', claimed_at=time.time())
        self.mod.save(self.mod.EVENT, stored)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.mod.cmd_mine(argparse.Namespace(session='claimer', wait=0))
        return out.getvalue()

    def test_the_claimer_gets_the_question_only_when_the_approval_gives_it(self):
        self.he_decides()
        self.fake.verdicts({s['sessionId']: ['WAIT', 'tokens'] for s in self.event['sessions']})
        self.assertIn('primera sesión de ese proyecto en la que escriba', self.mine())
        self.fake.config(desk='ASK HIM HERE')
        self.assertIn('ASK HIM HERE', self.mine())


class StoppedSupervisorsTests(SwitchWorld):
    """Some minutes after a switch, a supervisor that is still stopped is said to be, with its reason (item E)."""

    def setUp(self):
        super().setUp()
        self.notes = []
        patch = mock.patch.object(self.mod, 'notify', side_effect=lambda *a, **k: self.notes.append(a))
        patch.start()
        self.addCleanup(patch.stop)
        self.he_decides()
        self.fake.verdicts({'local_sup0': ['WAIT', 'tokens'], 'local_sup1': ['DENIED', 'denied']})
        with contextlib.redirect_stdout(io.StringIO()):
            self.mod.admit_resume(self.event)
        self.mod.save(self.mod.EVENT, self.event)

    def later(self, minutes):
        event = self.stored()
        event['at'] = time.time() - minutes * 60
        self.mod.save(self.mod.EVENT, event)

    def test_each_stopped_supervisor_has_its_reason(self):
        rows = {r['sessionId']: r['why'] for r in self.mod.supervisors_stopped(self.stored())}
        self.assertEqual(self.SUPERVISORS, len(rows), 'every one of them, and no other session')
        self.assertIn('visto bueno', rows['local_sup0'])
        self.assertIn('rechazó', rows['local_sup1'])
        self.assertIn('ola', rows['local_sup9'])

    def test_he_is_told_once_with_the_names_and_not_in_the_first_minutes(self):
        self.later(5)
        self.assertEqual([], self.mod.supervisors_notice())
        self.assertEqual([], self.notes)
        self.later(35)
        lines = self.mod.supervisors_notice()
        self.assertTrue(any('local_sup0' in line for line in lines), lines)
        self.mod.supervisors_notice()
        self.assertEqual(1, len(self.notes), self.notes)
        self.assertIn('local_sup0', self.notes[0][1])

    def test_nothing_is_said_when_they_work_or_he_refused_them(self):
        self.later(35)
        self.settled = {f'local_sup{n}' for n in range(self.SUPERVISORS) if n != 1}
        self.mod.supervisors_notice()
        self.assertEqual([], self.notes)

    def test_status_says_it_and_a_closed_switch_does_not_hide_it(self):
        self.later(35)
        event = self.stored()
        event['done'] = True
        self.mod.save(self.mod.EVENT, event)
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.mod.cmd_status(argparse.Namespace())
        self.assertIn('Supervisoras paradas', out.getvalue())
        self.assertIn('local_sup0', out.getvalue())

    def test_the_watchdog_carries_it(self):
        from scripts.toolkit.tests.pieces.test_resume_approval_batch import cost
        watchdog, providers = cost.supervisor_module('watchdog'), cost.supervisor_module('providers')
        self.later(35)
        with mock.patch.object(providers, 'account_switch_module', return_value=self.mod):
            self.assertTrue(any('local_sup0' in line for line in watchdog.switch_lines()))
        with mock.patch.object(providers, 'account_switch_module', side_effect=OSError):
            self.assertEqual([], watchdog.switch_lines())


class RealUnitsTests(unittest.TestCase):
    def test_no_test_can_reach_the_user_manager_of_this_machine(self):
        for name in ('systemd-run', 'systemctl'):
            self.assertIn('no-real-units-', shutil.which(name) or '')


class LifetimeTests(SwitchWorld):
    """D. The switch does not expire while a listed session waits for quota, memory or approval, in none of its readers."""

    def age(self, hours, **row):
        self.event['at'] = time.time() - hours * HOUR
        for s in self.event['sessions']:
            s.pop('resume_deferred', None)
            s.pop('resume_why', None)
        if row:
            self.event['sessions'][-1].update(row)
        self.save(self.event)
        return self.event

    def test_a_waiting_row_keeps_the_switch_alive_past_its_lifetime(self):
        for why in ('cupo', 'memoria', 'aprobación'):
            with self.subTest(why=why):
                self.assertFalse(self.mod.event_expired(self.age(20, resume_deferred=True, resume_why=why)))

    def test_with_nothing_waiting_it_ends_as_before(self):
        self.assertTrue(self.mod.event_expired(self.age(7)))
        self.assertTrue(self.mod.event_expired(self.age(20, resume_deferred=True, resume_why='denegada')))

    def test_a_wait_has_an_end(self):
        self.assertTrue(self.mod.event_expired(self.age(8 * 24, resume_deferred=True, resume_why='cupo')))

    def test_the_last_wave_has_time_to_be_sent(self):
        event = self.age(20, resume_deferred=True, resume_why='cupo')
        self.pct = 90
        self.mod.admit_resume(event)
        self.pct = 0
        self.settled = {s['sessionId'] for s in event['sessions'][:-1]}
        self.mod.admit_resume(event)
        self.assertEqual(['local_sup9'], self.sendable())
        self.assertFalse(self.mod.event_expired(event))

    def test_the_sender_gate_the_pause_and_the_fallback_hold_read_the_same_lifetime(self):
        event = self.age(20, resume_deferred=True, resume_why='cupo')
        event['claimed_at'] = time.time()
        self.save(event)
        gate = self.load('hooks/cross-project-message-gate')
        text = {'message': self.notice('local_sup9')}
        self.assertEqual(('allow', ''), gate.account_switch_resume('local_sup9', text, 'caller'))
        self.assertTrue(self.load('hooks/fallback-gate').memory_hold_open(event, time.time()))
        self.age(20)
        self.assertEqual('stale', gate.account_switch_resume('local_sup9', text, 'caller')[0])
        self.assertFalse(self.load('hooks/fallback-gate').memory_hold_open(self.event, time.time()))

    def test_the_pause_lets_a_late_wave_through(self):
        event = self.age(20, resume_deferred=True, resume_why='cupo')
        pause = self.load('scripts/project-pause')
        payload = {'prompt': pause.CONFIG['account_switch_marker'] + ' sigue'}
        with mock.patch.object(pause, 'switch_text_ok', return_value=True):
            self.assertTrue(pause.switch_notice(payload, ['local_sup9']))
            self.age(20)
            self.assertFalse(pause.switch_notice(payload, ['local_sup9']))

    def test_the_rescue_waits_while_no_row_could_go_and_comes_as_soon_as_one_can(self):
        self.pct = 90
        self.mod.admit_resume(self.event)
        self.event.update(claimed_by=None, claimed_at=None, at=time.time() - 9 * HOUR)
        self.save(self.event)
        self.assertIsNone(self.mod.rescue_due())
        self.pct = 0
        self.assertEqual(0, self.mod.rescue_due()['due_in'])
        self.assertEqual({'cupo'}, {s.get('resume_why') for s in self.stored()['sessions']})

    def test_a_row_waiting_for_quota_is_not_woken_by_its_stopped_tasks_either(self):
        self.pct = 90
        self.event['at'] = time.time() - 3 * HOUR
        self.mod.admit_resume(self.event)
        self.save(self.event)
        gate = self.load('hooks/fallback-gate')
        note = '<task-notification><status>stopped</status></task-notification>'
        with mock.patch.object(gate, 'journal'), mock.patch.object(gate, 'block'):
            held = lambda: gate.cold_start_stopped_task_decision({'prompt': note, 'session_id': 'cli_sup9'}, time.time())
            self.assertTrue(held())
            self.pct = 0
            self.settled = {s['sessionId'] for s in self.event['sessions'][:-1]}
            self.mod.admit_resume(self.event)
            self.save(self.event)
            self.assertFalse(held())

    def test_done_does_not_close_it_over_a_waiting_row(self):
        for why in ('cupo', 'memoria', 'aprobación'):
            with self.subTest(why=why):
                self.age(1, resume_deferred=True, resume_why=why)
                code, said = self.command('cmd_done')
                self.assertEqual(1, code)
                self.assertIn('Supervision 9', said)
                self.assertFalse(self.stored()['done'])

    def test_done_closes_it_when_nothing_waits_or_the_owner_forces_it(self):
        self.age(1, resume_deferred=True, resume_why='denegada')
        self.assertEqual(1, self.command('cmd_done')[0], 'the supervisors before it were never sent their wake')
        self.settled = {s['sessionId'] for s in self.stored()['sessions'] if s.get('resume_why') != 'denegada'}
        self.assertEqual(0, self.command('cmd_done')[0])
        self.assertTrue(self.stored()['done'])
        self.settled = set()
        self.age(1, resume_deferred=True, resume_why='cupo')
        self.assertEqual(0, self.command('cmd_done', force=True)[0])
        self.assertTrue(self.stored()['done'])


class CutAgainTests(SwitchWorld):
    """D. Sessions a wave woke are cut again when the 5-hour window fills: they go on in the next waves."""

    def is_settled(self, s, since):
        return self.real_settled(s, since)

    def setUp(self):
        super().setUp()
        self.projects = os.path.join(self.tmp, 'projects', 'p')
        os.makedirs(self.projects)
        for s in self.event['sessions']:
            self.say(s['cliSessionId'], self.event['at'] - 60, limit=True)

    def say(self, cli, at, limit=False, prompt=None):
        if prompt:
            entry = {'type': 'user', 'isMeta': True, 'origin': {'kind': 'peer', 'body': prompt}}
        else:
            text = "You've hit your session limit" if limit else 'Done.'
            entry = {'type': 'assistant', 'message': {'content': [{'type': 'text', 'text': text}]}}
            if limit:
                entry.update(isApiErrorMessage=True, error='rate_limit')
        entry['timestamp'] = iso(at).replace('+00:00', 'Z')
        with open(os.path.join(self.projects, cli + '.jsonl'), 'a') as fh:
            fh.write(json.dumps(entry, separators=(',', ':'), ensure_ascii=False) + '\n')
        self.mod._TAILS.clear()

    def wake_and_cut(self, names):
        for name in names:
            cli = name.replace('local_', 'cli_')
            self.say(cli, time.time() - 30, prompt='[cambio de cuenta] sigue')
            self.say(cli, time.time() - 20)
            self.assertIn(name, [s['sessionId'] for s in self.event['sessions'] if self.mod.settled(s, self.event['at'])])
            self.say(cli, time.time() - 10, limit=True)

    def test_the_cut_supervisors_go_on_in_waves_of_two_after_the_reset(self):
        first = self.admit()
        self.assertEqual(['local_sup0', 'local_sup1'], first)
        self.wake_and_cut(first)
        self.pct = 100
        self.next_wave()
        self.assertEqual([], self.admit())
        self.event['at'] -= 5 * HOUR
        self.next_wave()
        self.pct, woken = 0, []
        for _ in range(8):
            now = self.admit()
            self.assertLessEqual(len(now), 2)
            woken += now
            for name in now:
                self.say(name.replace('local_', 'cli_'), time.time(), prompt='[cambio de cuenta] sigue')
            self.next_wave()
        self.assertEqual(self.supervisors(), sorted(woken[:10]))
        self.assertEqual(16, len(set(woken)))

    def test_a_cut_session_keeps_the_place_it_used(self):
        first = self.admit()
        self.wake_and_cut(first)
        self.assertEqual([], self.admit())

    def test_a_large_plan_goes_in_waves_once_the_window_filled(self):
        self.plan = LARGE
        self.assertEqual(16, len(self.admit()))
        self.wake_and_cut([s['sessionId'] for s in self.event['sessions']])
        self.pct = 100
        self.assertEqual([], self.admit())
        self.pct = 0
        self.next_wave()
        self.assertEqual(2, len(self.admit()))

    def test_a_later_claim_brings_back_a_row_an_earlier_one_dropped(self):
        first = self.admit()
        for name in first:
            self.say(name.replace('local_', 'cli_'), time.time() - 30, prompt='[cambio de cuenta] sigue')
            self.say(name.replace('local_', 'cli_'), time.time() - 25)
        self.event.update(claimed_by=None, claimed_at=None)
        self.save(self.event)
        event = self.mod.claim('other', mode='bypassPermissions')
        self.assertEqual(14, len(event['sessions']))
        self.wake_and_cut(first)
        event = self.stored()
        event.update(claimed_by=None, claimed_at=None)
        self.save(event)
        event = self.mod.claim('third', mode='bypassPermissions')
        self.assertEqual(16, len(event['sessions']))

    def test_the_sender_gate_counts_from_the_second_cut(self):
        gate = self.load('hooks/cross-project-message-gate')
        text = {'message': self.notice('local_sup0')}
        self.say('cli_sup0', time.time() - 30, prompt='[cambio de cuenta] sigue')
        self.assertEqual('duplicate', gate.account_switch_resume('local_sup0', text, 'caller')[0])
        self.wake_and_cut(['local_sup0'])
        self.assertEqual(('allow', ''), gate.account_switch_resume('local_sup0', text, 'caller'))
        self.say('cli_sup0', time.time(), prompt='[cambio de cuenta] sigue')
        self.assertEqual('duplicate', gate.account_switch_resume('local_sup0', text, 'caller')[0])

    def test_done_does_not_close_it_over_a_session_cut_again(self):
        self.wake_and_cut(self.admit())
        for s in self.event['sessions']:
            s.pop('resume_deferred', None)
            if s['sessionId'] not in ('local_sup0', 'local_sup1'):
                self.say(s['cliSessionId'], time.time(), prompt='[cambio de cuenta] sigue')
        self.save(self.event)
        self.assertEqual(1, self.command('cmd_done')[0])


if __name__ == '__main__':
    unittest.main()
