"""The revival of supervisors during a fallback episode, and the identity of an episode number (the audit of the
reserve mode): the gate lets the revival task's own turn through, lets the wake-ups its plan names through once per
supervisor and episode, and keeps holding everything no plan backs; the episode counter outlives the state file, and
two episodes that share a number but not a start share no admissions.

Run from the repository root:  python3 -m unittest scripts.toolkit.tests.pieces.test_fallback_gate_revival

Every test works in a temporary HOME. The state directory (FALLBACK_MODE_HOME), the config directory
(CLAUDE_TOOLKIT_CONFIG_DIR), the synthetic account-switch module (FALLBACK_MODE_ACCOUNT_SWITCH) and the revival plan
the gate reads (CROSS_PROJECT_GATE_REVIVE) all live inside it. All values are synthetic.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import unittest

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces import message_frames as MF
from scripts.toolkit.tests.pieces.test_fallback_mode import H, NOW, GateBase, slurp

LIB = str(REPO_ROOT / 'global/scripts/lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from fallback_mode import signals as SIG  # noqa: E402


class GateRevivalTests(GateBase):
    """What an episode lets through: the revival task's own turn with the hand-off budget, the wake-up sends its
    plan names, one wake-up turn per supervisor and episode, and the task's archiving of its own earlier runs;
    everything without a plan behind it stays held as today."""

    MESSAGE = '[reanimar supervisora] Tu proceso murió. Antes de seguir: haz el censo de F1.'

    def setUp(self):
        super().setUp()
        self.switch = os.path.join(self.tmp, 'synthetic-account-switch')
        self.write_switch()
        self.plan_file = os.path.join(self.tmp, 'supervisor', 'revive.json')
        os.makedirs(os.path.dirname(self.plan_file))
        # Every scheduled-task prompt is held by prefix, as the machine configures it: what passes below passes
        # because it is the revival, never because the app tasks are open.
        self.patch_config({'held_prompt_prefixes': ['<scheduled-task']})
        self.activate()

    def write_switch(self, due=None):
        with open(self.switch, 'w') as fh:
            fh.write("TASK_ID = 'resume-task'\nREVIVE_TASK_ID = 'reanimar-supervisoras'\n\n\n"
                     f"def rescue_due():\n    return {due!r}\n")

    EPISODE = 7
    SINCE = NOW - 3 * H   # what `activate()` stores as the start of the episode

    def write_plan(self, session='local_dead', cli='cli-target', planned=NOW - 60, message=None, episode=EPISODE,
                   since=SINCE, key='deadlock', merge=False, **extra):
        """The plan `supervisor-lock revive` leaves: one entry per target, with the episode it was made in (omitted
        when `episode` is None) and its target's ids."""
        message = self.MESSAGE if message is None else message
        entry = {'session': session, 'kind': 'dead', 'attempts': 1, 'planned_at': planned,
                 'message_sha': hashlib.sha256(message.strip().encode('utf-8')).hexdigest(), **extra}
        if cli:
            entry['cli'] = cli
        if episode is not None:
            entry.update(episode=episode, since=since)
        data = {}
        if merge:
            with open(self.plan_file) as fh:
                data = json.load(fh)
        data[key] = entry
        with open(self.plan_file, 'w') as fh:
            json.dump(data, fh)

    def revive_env(self):
        return {'FALLBACK_MODE_ACCOUNT_SWITCH': self.switch, 'CROSS_PROJECT_GATE_REVIVE': self.plan_file}

    def wake_prompt(self, message=None):
        """The prompt a target session receives once the app delivers a message another session sent it."""
        return 'Another Claude session sent a message: ' + (self.MESSAGE if message is None else message)

    def task(self, name, session='S'):
        return self.hook(prompt=f'<scheduled-task name="{name}" file="x">\nsynthetic brief', origin=None,
                         session=session, env=self.revive_env())

    def call(self, tool, tool_input, session='cli-task', **extra):
        return self.hook(event='PreToolUse', tool=tool, tool_input=tool_input, session=session,
                         env=self.revive_env(), **extra)

    def held_file(self):
        return os.path.exists(os.path.join(self.state_dir, 'held-7.jsonl'))

    # ---- the task's own turn

    def test_the_revival_task_prompt_passes_during_an_episode_and_carries_the_budget(self):
        self.patch_config({'handoff_max_calls': 2})
        self.assertIsNone(self.task('reanimar-supervisoras'))
        self.assertFalse(self.held_file())
        # Its turn is bounded by the hand-off budget, not free like the account-switch rescue.
        for _ in range(2):
            self.assertIsNone(self.call('Read', {'file_path': 'README.md'}, session='S'))
        denied = self.call('Read', {'file_path': 'README.md'}, session='S')
        self.assertIn('budget is spent', denied['hookSpecificOutput']['permissionDecisionReason'])
        # Its look-ups of the sessions it wakes still fit in that turn past the cap; archiving does not (it counts
        # inside the budget, see the test below).
        for tool, tool_input in (('mcp__ccd_session_mgmt__get_session', {'session_id': 'self'}),
                                 ('mcp__ccd_session_mgmt__list_sessions', {})):
            with self.subTest(tool=tool):
                self.assertIsNone(self.call(tool, tool_input, session='S'))

    def test_the_revival_tasks_archiving_counts_inside_its_budget(self):
        self.patch_config({'handoff_max_calls': 2})
        self.assertIsNone(self.task('reanimar-supervisoras'))
        for old in ('local_old1', 'local_old2'):
            self.assertIsNone(self.call('mcp__ccd_session_mgmt__archive_session', {'session_id': old}, session='S'))
        denied = self.call('mcp__ccd_session_mgmt__archive_session', {'session_id': 'local_old3'}, session='S')
        self.assertIn('budget is spent', denied['hookSpecificOutput']['permissionDecisionReason'])

    def test_each_run_of_the_revival_task_opens_its_own_turn(self):
        for _ in range(2):
            self.assertIsNone(self.task('reanimar-supervisoras'))
        self.assertFalse(self.held_file())

    def test_a_scheduled_task_that_is_not_the_revival_is_held_as_today(self):
        self.assertEqual(self.task('other-scheduled-task')['decision'], 'block')
        self.assertTrue(self.held_file())

    # ---- a revival whose target is the supervisor of a project on the plan

    def plan_repo(self, name='revival-plan'):
        repo = os.path.join(self.tmp, name)
        os.makedirs(repo)
        subprocess.run(['git', 'init', '-q', '-b', 'main', repo], check=True)
        subprocess.run(['git', '-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-q',
                        '--allow-empty', '-m', 'first'], cwd=repo, check=True, capture_output=True)
        self.patch_config({'plan_projects': [name]})
        self.activate()
        return repo

    def test_a_wake_of_a_plan_project_target_always_passes_with_no_plan_named(self):
        repo = self.plan_repo()
        prompt = self.wake_prompt()
        for _ in range(2):   # no once-per-episode count: the project is on the plan as if there were no episode
            self.assertIsNone(self.hook(prompt=prompt, origin='task-notification', cwd=repo, session='cli-target'))
        self.assertEqual(self.session_files(), [])   # the gate kept no record: it never judged the episode

    # ---- a revival whose target is the supervisor of a project subject to the mode

    def test_a_planned_wake_of_a_fallback_project_opens_one_turn_per_supervisor_and_episode(self):
        self.write_plan()
        self.write_plan(session='local_other', cli='cli-other', key='other', merge=True)
        prompt = self.wake_prompt()
        self.assertIsNone(self.hook(prompt=prompt, origin='task-notification', session='cli-target',
                                    env=self.revive_env()))
        record = json.loads(slurp(os.path.join(self.state_dir, 'sessions', 'cli-target.json')))
        self.assertEqual(record['markers'], ['REVIVE'])
        self.assertEqual(record['calls'], 0)   # the wake-up turn carries the usual hand-off budget
        second = self.hook(prompt=prompt, origin='task-notification', session='cli-target', env=self.revive_env())
        self.assertEqual(second['decision'], 'block')
        self.assertIn('held', second['reason'])
        # Another supervisor is another once: its own session, its own marker.
        self.assertIsNone(self.hook(prompt=prompt, origin='task-notification', session='cli-other',
                                    env=self.revive_env()))

    def test_a_wake_up_text_no_plan_behind_it_is_held_as_today(self):
        prompt = self.wake_prompt()
        # No plan file at all.
        out = self.hook(prompt=prompt, origin='task-notification', session='cli-target', env=self.revive_env())
        self.assertEqual(out['decision'], 'block')
        # A plan that names another text: a marker any session could type decides nothing.
        self.write_plan(message='[reanimar supervisora] otro texto que nadie planificó')
        out = self.hook(prompt=prompt, origin='task-notification', session='cli-target', env=self.revive_env())
        self.assertEqual(out['decision'], 'block')
        # A plan whose window has passed: the wake was for an earlier pass of the task.
        self.write_plan(planned=NOW - 2 * 60 * 60)
        out = self.hook(prompt=prompt, origin='task-notification', session='cli-target', env=self.revive_env())
        self.assertEqual(out['decision'], 'block')
        self.assertTrue(self.held_file())

    def test_the_send_of_a_wake_the_plan_does_not_name_is_refused_as_today(self):
        self.write_plan()
        self.call('Read', {'file_path': 'README.md'})   # the notice of the turn is consumed first
        self.assertIsNone(self.call('mcp__ccd_session_mgmt__send_message',
                                    {'session_id': 'local_dead', 'message': self.MESSAGE}))
        for tool_input in ({'session_id': 'local_dead', 'message': self.MESSAGE + ' texto añadido'},
                           {'session_id': 'local_other', 'message': self.MESSAGE},
                           {'session_id': 'local_dead', 'message': 'sin marca alguna'}):
            with self.subTest(tool_input=tool_input):
                out = self.call('mcp__ccd_session_mgmt__send_message', tool_input)
                self.assertEqual(out['hookSpecificOutput']['permissionDecision'], 'deny')
                self.assertIn('no message goes to a session outside plan_projects',
                              out['hookSpecificOutput']['permissionDecisionReason'])

    def test_a_planned_send_stays_allowed_to_the_revival_task_once_the_budget_is_spent(self):
        self.patch_config({'handoff_max_calls': 1})
        self.write_plan()
        self.assertIsNone(self.task('reanimar-supervisoras', session='cli-task'))
        self.call('Read', {'file_path': 'README.md'})
        denied = self.call('Read', {'file_path': 'README.md'})
        self.assertIn('budget is spent', denied['hookSpecificOutput']['permissionDecisionReason'])
        self.assertIsNone(self.call('mcp__ccd_session_mgmt__send_message',
                                    {'session_id': 'local_dead', 'message': self.MESSAGE}))

    def spend_budget(self, session, calls=1):
        """An ordinary session (the revival task never opened its turn) that has used its whole hand-off budget."""
        self.patch_config({'handoff_max_calls': calls})
        self.call('Read', {'file_path': 'README.md'}, session=session)   # the notice of the turn
        for _ in range(calls):
            self.assertIsNone(self.call('Read', {'file_path': 'README.md'}, session=session))
        denied = self.call('Read', {'file_path': 'README.md'}, session=session)
        self.assertIn('budget is spent', denied['hookSpecificOutput']['permissionDecisionReason'])

    def test_an_ordinary_session_with_its_budget_spent_gets_none_of_what_the_revival_task_keeps(self):
        self.write_plan()
        self.spend_budget('cli-ordinary')
        for tool, tool_input in (
                ('mcp__ccd_session_mgmt__archive_session', {'session_id': 'local_old'}),
                ('mcp__ccd_session_mgmt__list_sessions', {}),
                ('mcp__ccd_session_mgmt__get_session', {'session_id': 'self'}),
                ('mcp__ccd_session_mgmt__send_message', {'session_id': 'local_dead', 'message': self.MESSAGE})):
            with self.subTest(tool=tool):
                out = self.call(tool, tool_input, session='cli-ordinary')
                self.assertEqual(out['hookSpecificOutput']['permissionDecision'], 'deny')
                self.assertIn('budget is spent', out['hookSpecificOutput']['permissionDecisionReason'])
        # What the other kinds of session keep past the cap stays: the wrap-up and the stop of a session.
        self.assertIsNone(self.call('mcp__ccd_session_mgmt__stop_session', {'session_id': 'local_old'},
                                    session='cli-ordinary'))

    def test_the_revival_mark_belongs_to_one_episode_and_one_turn(self):
        self.patch_config({'handoff_max_calls': 1})
        self.assertIsNone(self.task('reanimar-supervisoras', session='cli-task'))
        self.call('Read', {'file_path': 'README.md'}, session='cli-task')
        self.assertIsNone(self.call('mcp__ccd_session_mgmt__list_sessions', {}, session='cli-task'))
        # The same session in the next episode, with no revival task prompt of its own, has no mark.
        self.activate(episode=8, since=NOW - 60)
        self.call('Read', {'file_path': 'README.md'}, session='cli-task')   # the notice of the new episode
        self.call('Read', {'file_path': 'README.md'}, session='cli-task')
        out = self.call('mcp__ccd_session_mgmt__list_sessions', {}, session='cli-task')
        self.assertEqual(out['hookSpecificOutput']['permissionDecision'], 'deny')
        # A human prompt in the revival task's session ends its revival turn.
        self.activate()
        self.assertIsNone(self.task('reanimar-supervisoras', session='cli-task'))
        typed = self.hook(prompt='hello', origin='human', session='cli-task', env=self.revive_env())
        self.assertNotIn('decision', typed)   # typed by him: it passes, with the notice
        self.call('Read', {'file_path': 'README.md'}, session='cli-task')
        out = self.call('mcp__ccd_session_mgmt__list_sessions', {}, session='cli-task')
        self.assertEqual(out['hookSpecificOutput']['permissionDecision'], 'deny')

    # ---- a plan belongs to its episode and goes out once

    def planned_send(self, session='cli-task'):
        return self.call('mcp__ccd_session_mgmt__send_message',
                         {'session_id': 'local_dead', 'message': self.MESSAGE}, session=session)

    def test_a_plan_of_another_episode_or_of_none_sends_and_wakes_nothing(self):
        for label, plan in (('another number', dict(episode=6)), ('another start', dict(since=NOW - 100)),
                            ('no episode', dict(episode=None))):
            with self.subTest(plan=label):
                self.write_plan(**plan)
                self.call('Read', {'file_path': 'README.md'}, session=f'cli-{label}')   # the notice of the turn
                out = self.planned_send(session=f'cli-{label}')
                self.assertEqual(out['hookSpecificOutput']['permissionDecision'], 'deny')
                self.assertIn('no message goes to a session outside plan_projects',
                              out['hookSpecificOutput']['permissionDecisionReason'])
                woken = self.hook(prompt=self.wake_prompt(), origin='task-notification', session='cli-target',
                                  env=self.revive_env())
                self.assertEqual(woken['decision'], 'block')

    def test_a_planned_send_goes_out_once_even_within_the_budget(self):
        self.write_plan()
        self.call('Read', {'file_path': 'README.md'}, session='cli-task')   # the notice of the turn
        self.assertIsNone(self.planned_send())
        again = self.planned_send()
        self.assertEqual(again['hookSpecificOutput']['permissionDecision'], 'deny')
        # Planned again (another pass of the task, so another `planned_at`), it goes out once more.
        self.write_plan(planned=NOW - 30)
        self.assertIsNone(self.planned_send())

    def test_a_planned_send_goes_out_once_past_the_budget_too(self):
        self.patch_config({'handoff_max_calls': 1})
        self.write_plan()
        self.assertIsNone(self.task('reanimar-supervisoras', session='cli-task'))
        self.call('Read', {'file_path': 'README.md'}, session='cli-task')
        self.assertIn('budget is spent', self.call('Read', {'file_path': 'README.md'}, session='cli-task')
                      ['hookSpecificOutput']['permissionDecisionReason'])
        self.assertIsNone(self.planned_send())
        again = self.planned_send()
        self.assertEqual(again['hookSpecificOutput']['permissionDecision'], 'deny')
        self.assertIn('no message goes to a session outside plan_projects',
                      again['hookSpecificOutput']['permissionDecisionReason'])

    def test_the_wake_of_a_session_the_plan_does_not_name_is_held(self):
        self.write_plan()
        out = self.hook(prompt=self.wake_prompt(), origin='task-notification', session='cli-stranger',
                        env=self.revive_env())
        self.assertEqual(out['decision'], 'block')
        self.assertIn('held', out['reason'])
        # Its target passes by its CLI id, and by any of the ids the plan lists.
        self.assertIsNone(self.hook(prompt=self.wake_prompt(), origin='task-notification', session='cli-target',
                                    env=self.revive_env()))
        self.write_plan(cli=None, clis=['cli-first', 'cli-second'])
        self.assertIsNone(self.hook(prompt=self.wake_prompt(), origin='task-notification', session='cli-second',
                                    env=self.revive_env()))


class GateRealFormTests(GateBase):
    """2026-12-21: the hook gets a message from another session as the bare `<cross-session-message>` tag (message_frames
    builds it, with the artifact block inside and the framed form too). The gate read the plain text only: the wake-ups
    of dead supervisors and the skill-reload notices were let out at the sender and held at the receiver. Every test
    here goes through the hook as a process with a prompt built by `message_frames`."""

    MESSAGE = GateRevivalTests.MESSAGE
    RELOAD = '[reanimar supervisora] La skill supervisa-sesiones cambió: vuelve a leerla y termina el turno.'
    REPORT = '[informe de supervisión] synthetic, informe de las 09:00. Responde solo con el texto.\n---\ncuerpo\n---'
    EPISODE = GateRevivalTests.EPISODE
    SINCE = GateRevivalTests.SINCE
    write_switch = GateRevivalTests.write_switch
    write_plan = GateRevivalTests.write_plan
    revive_env = GateRevivalTests.revive_env
    held_file = GateRevivalTests.held_file
    plan_repo = GateRevivalTests.plan_repo

    def setUp(self):
        super().setUp()
        self.switch = os.path.join(self.tmp, 'synthetic-account-switch')
        self.write_switch()
        self.plan_file = os.path.join(self.tmp, 'supervisor', 'revive.json')
        os.makedirs(os.path.dirname(self.plan_file))
        self.patch_config({'held_prompt_prefixes': ['<scheduled-task']})
        self.activate()

    def wake(self, prompt, session):
        return self.hook(prompt=prompt, origin='peer', session=session, env=self.revive_env())

    def test_a_planned_wake_opens_one_turn_in_every_real_form(self):
        for index, (label, prompt) in enumerate(MF.real_forms(self.MESSAGE).items()):
            session = f'cli-target-{index}'
            self.write_plan(session=f'local_{index}', cli=session, key=f'wake{index}', merge=index > 0)
            with self.subTest(label):
                self.assertIsNone(self.wake(prompt, session))
                record = json.loads(slurp(os.path.join(self.state_dir, 'sessions', session + '.json')))
                self.assertEqual(record['markers'], ['REVIVE'])
                self.assertEqual(self.wake(prompt, session)['decision'], 'block')   # once per supervisor and episode
        self.assertTrue(self.held_file())

    def test_a_planned_skill_reload_notice_opens_one_turn_in_every_real_form(self):
        for index, (label, prompt) in enumerate(MF.real_forms(self.RELOAD).items()):
            session = f'cli-reload-{index}'
            self.write_plan(session=f'local_r{index}', cli=session, key=f'reload{index}', message=self.RELOAD,
                            kind='skill', merge=index > 0)
            with self.subTest(label):
                self.assertIsNone(self.wake(prompt, session))

    def test_forged_or_unplanned_wakes_stay_held_in_the_real_form(self):
        self.write_plan(cli='cli-ok', key='ok')
        self.write_plan(session='local_forge', cli='cli-forge', key='forge', merge=True)
        self.assertIsNone(self.wake(MF.bare(self.MESSAGE), 'cli-ok'))   # the control: the same text, exactly
        for label, prompt in MF.forgeries(self.MESSAGE).items():
            with self.subTest(label):
                self.assertEqual(self.wake(prompt, 'cli-forge')['decision'], 'block')
        self.assertEqual(self.wake(MF.bare(self.MESSAGE), 'cli-stranger')['decision'], 'block')   # not its target
        self.assertEqual(self.wake(MF.bare('[reanimar supervisora] otro texto'), 'cli-forge')['decision'], 'block')
        self.write_plan(cli='cli-late', key='late', planned=NOW - 2 * 60 * 60, merge=True)
        self.assertEqual(self.wake(MF.bare(self.MESSAGE), 'cli-late')['decision'], 'block')   # a stale plan

    def test_a_report_wake_stays_held_in_every_real_form_for_a_project_the_mode_holds(self):
        # the plan never names a report wake in an episode (the sender's gate holds it), so no form passes
        self.write_plan(cli='cli-ok', key='ok')
        self.assertIsNone(self.wake(MF.bare(self.MESSAGE), 'cli-ok'))   # the control: a wake does pass in this form
        for label, prompt in MF.real_forms(self.REPORT).items():
            with self.subTest(label):
                self.assertEqual(self.wake(prompt, 'cli-report')['decision'], 'block')

    def test_without_the_shared_reader_the_gate_fails_closed_and_stays_fast(self):
        # a copy of the hook whose lib folder lacks session_message.py: a message of another session is read as
        # nothing it knows (held), while a plain prompt that carries the marker still passes
        tree = os.path.join(self.tmp, 'tree')
        os.makedirs(os.path.join(tree, 'hooks'))
        os.makedirs(os.path.join(tree, 'scripts', 'lib'))
        shutil.copy(self.gate, os.path.join(tree, 'hooks', 'fallback-gate'))
        for name in os.listdir(LIB):
            if name not in ('session_message.py', '__pycache__'):
                os.symlink(os.path.join(LIB, name), os.path.join(tree, 'scripts', 'lib', name))
        self.gate = os.path.join(tree, 'hooks', 'fallback-gate')
        self.write_plan(cli='cli-ok', key='ok')
        for prompt in (MF.bare('[cambio de cuenta] synthetic resume'), MF.bare(self.MESSAGE), MF.framed(self.MESSAGE)):
            self.assertEqual(self.wake(prompt, 'cli-ok')['decision'], 'block')
        self.assertIsNone(self.wake('[cambio de cuenta] synthetic resume', 'cli-ok'))


class EpisodeIdentityTests(GateBase):
    """An episode is its number and its start: the marks of a session never read an old episode with a repeated
    number as the one that runs now, and the watcher asks the gate with both."""

    def test_two_episodes_with_the_same_number_and_a_different_start_share_no_admissions(self):
        os.makedirs(os.path.join(self.state_dir, 'sessions'), exist_ok=True)
        with open(SIG.record_path('S'), 'w') as fh:
            json.dump({'episode': 7, 'since': NOW - 3 * 60 * 60, 'noticed': True, 'calls': 0,
                       'markers': ['FALLBACK']}, fh)
        self.assertTrue(SIG.admitted('S', 7, 'FALLBACK', NOW - 3 * 60 * 60))
        self.assertFalse(SIG.admitted('S', 7, 'FALLBACK', NOW - 100))
        self.assertTrue(SIG.would_be_held(['S'], 7, 'FALLBACK 7', NOW - 3 * 60 * 60))    # already admitted there
        self.assertFalse(SIG.would_be_held(['S'], 7, 'FALLBACK 7', NOW - 100))   # another episode, same number

    def test_the_same_episode_number_with_a_new_start_begins_the_marks_again(self):
        self.activate(episode=7)
        prompt = '<task-notification>FALLBACK 7</task-notification>'
        self.assertIsNone(self.hook(prompt=prompt, origin='task-notification', session='S'))
        self.assertEqual(self.hook(prompt=prompt, origin='task-notification', session='S')['decision'], 'block')
        # The state was lost and rebuilt: the same number, another start — the signal is of a new episode.
        self.activate(episode=7, since=NOW - 60)
        self.assertIsNone(self.hook(prompt=prompt, origin='task-notification', session='S'))
        self.assertEqual(self.hook(prompt=prompt, origin='task-notification', session='S')['decision'], 'block')


if __name__ == '__main__':
    unittest.main()
