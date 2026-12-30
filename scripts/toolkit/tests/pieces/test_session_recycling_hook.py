"""Session recycling in the hooks (tasks 4.1b and 4.2): the exempt Stop of the applying turn, the skill proof after a
clear and the SessionStart pick-up text."""
import json
import os
import time

from scripts.toolkit.tests.pieces import test_session_recycling_apply as ap
from scripts.toolkit.tests.pieces import test_session_recycling_baton as bt

WATCHER = '~/.claude/scripts/supervisor-lock wait --owner local_sup --timeout 600'


class HookBase(ap.ApplyBase):
    def hook(self, event, session='cli-sup', **extra):
        payload = {'hook_event_name': event, 'session_id': session, 'cwd': self.repo_dir, 'stop_hook_active': False,
                   'last_assistant_message': 'Sigo con la supervisión.', **extra}
        r = self.run_cli('hook', stdin=json.dumps(payload))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('Traceback', r.stderr)
        return json.loads(r.stdout) if r.stdout.strip() else {}

    def stop(self, armed=False, **extra):
        tasks = [{'status': 'running', 'command': WATCHER}] if armed else []
        return self.hook('Stop', background_tasks=tasks, **extra).get('reason', '')

    def start(self, source, session='cli-sup'):
        out = self.hook('SessionStart', session=session, source=source)
        return out.get('hookSpecificOutput', {}).get('additionalContext', '')

    def hook_log(self):
        path = os.path.join(self.supervisor, 'hook.log')
        if not os.path.exists(path):
            return ''
        with open(path) as handle:
            return handle.read()

    def skill_file(self):
        folder = os.path.join(self.home, '.claude', 'skills', 'supervisa-sesiones')
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, 'SKILL.md')
        with open(path, 'w') as handle:
            handle.write('# skill\n')
        return path


class ExemptStopTest(HookBase):
    def test_the_applying_turn_ends_without_a_block_and_only_once(self):
        self.assertEqual(self.apply().returncode, 0)
        self.assertEqual(self.recycle('--done', 'self', '--result', 'queued').returncode, 0)   # the clear is queued
        self.assertEqual(self.stop(), '')                                    # no watcher armed and still no block
        self.assertEqual(self.hook_log().count('recycle-exempt'), 1)
        self.assertIn('sin vigilante', self.stop())                          # the second Stop gets the normal gates

    def test_a_developer_message_after_apply_ends_the_exemption(self):
        self.assertEqual(self.apply().returncode, 0)
        path = self.transcript('cli-sup', self.call(260000, bt.iso(time.time() - 600)))
        with open(path, 'a') as handle:
            handle.write(json.dumps({'type': 'user', 'timestamp': bt.iso(time.time() + 1), 'message': {
                'role': 'user', 'content': 'oye, una cosa'}}) + '\n')
        reason = self.stop(transcript_path=path)
        self.assertNotEqual(reason, '')
        self.assertNotIn('recycle-exempt', self.hook_log())
        self.assertIn('not_cleared_at', self.marker())

    def test_a_declined_recycle_is_not_exempt(self):
        self.assertEqual(self.apply().returncode, 0)
        self.assertEqual(self.recycle('--done', 'self', '--result', 'declined', '--why', 'no').returncode, 0)
        self.assertIn('sin vigilante', self.stop())

    def test_without_a_marker_or_with_the_option_off_nothing_is_exempt(self):
        self.assertIn('sin vigilante', self.stop())
        self.assertEqual(self.apply().returncode, 0)
        self.write_config(enabled=False)
        self.assertIn('sin vigilante', self.stop())
        self.assertNotIn('recycle-exempt', self.hook_log())

    def test_a_recycled_helper_has_one_exempt_stop(self):
        self.write_config(max_context_tokens=0)
        self.set_context(140000, who='closer', idle_min=61)
        self.assertEqual(self.apply('local_closer').returncode, 0)
        self.assertEqual(self.recycle('--done', 'local_closer', '--result', 'queued').returncode, 0)
        before = self.hook_log().count('recycle-exempt')
        self.assertEqual(self.hook('Stop', session='cli-closer', last_assistant_message='Listo.'), {})
        self.assertEqual(self.hook_log().count('recycle-exempt'), before + 1)
        self.assertEqual(self.hook_log().count('recycle-exempt local_closer'), 0)


class SkillProofTest(HookBase):
    def lock_set(self, **fields):
        path = os.path.join(self.supervisor, 'locks', self.key + '.json')
        with open(path) as handle:
            lock = json.load(handle)
        lock.update(fields)
        with open(path, 'w') as handle:
            json.dump(lock, handle)

    def test_the_fresh_context_must_prove_the_skill_again(self):
        self.write_config(max_context_tokens=0)   # no recycle block of its own: this test is about the proof alone
        skill = self.skill_file()
        self.lock_set(skill_seen=os.path.getmtime(skill), skill_seen_at=time.time() - 3600)
        self.assertEqual(self.stop(armed=True), '')                          # no clear yet: the proof stands
        self.put_marker(applied_at=time.time() - 300, cleared_at=time.time() - 120, role='supervisor', cli_before='x',
                        exempt_at=time.time() - 200)
        reason = self.stop(armed=True)
        self.assertIn('no consta que hayas cargado la skill', reason)
        self.lock_set(skill_seen_at=time.time())                              # `beat --skill-seen` after the clear
        self.assertEqual(self.stop(armed=True), '')

    def test_with_the_option_off_the_proof_is_not_asked(self):
        skill = self.skill_file()
        self.lock_set(skill_seen=os.path.getmtime(skill), skill_seen_at=time.time() - 3600)
        self.put_marker(applied_at=time.time() - 300, cleared_at=time.time() - 120, role='supervisor')
        self.write_config(enabled=False)
        self.assertEqual(self.stop(armed=True), '')


class AppRecordLagsTest(HookBase):
    """What the app does at a clear (task 0.3): the next process runs under a new CLI session id and its SessionStart says
    `startup`; the CLI's own session file names that id at once, the app record only after the hook."""

    def started(self, cli, sid):
        with open(os.path.join(self.env['SUPERVISOR_SESSIONS_DIR'], f'{sid}-new.json'), 'w') as handle:
            json.dump({'sessionId': cli, 'hostSessionId': sid, 'pid': os.getpid(), 'cwd': self.repo_dir,
                       'status': 'busy', 'updatedAt': int(time.time() * 1000)}, handle)

    def closer_recycled(self, record_cli):
        self.put_marker('local_closer', applied_at=time.time() - 600, queued_at=time.time() - 590, role='closer',
                        lock=self.key, cli_before='cli-closer')
        self.record('local_closer', 'Cierre de sesiones de demo', titleSource='tool', cliSessionId=record_cli)
        self.started('cli-closer-2', 'local_closer')

    def test_a_helper_whose_record_has_no_cli_id_yet_gets_its_role_text(self):
        self.closer_recycled(None)
        self.assertIn('wait-closer', self.start('startup', session='cli-closer-2'))
        self.assertNotIn('rol tras reciclar', self.start('startup', session='cli-closer-2'))   # once

    def test_a_helper_whose_record_still_has_the_old_cli_id_gets_its_role_text(self):
        self.closer_recycled('cli-closer')
        self.assertIn('wait-closer', self.start('startup', session='cli-closer-2'))
        self.assertIn('cleared_at', self.marker('local_closer'))

    def test_a_process_under_the_old_cli_id_is_not_a_clear(self):
        self.put_marker('local_closer', applied_at=time.time() - 60, role='closer', lock=self.key, cli_before='cli-closer')
        self.started('cli-closer', 'local_closer')
        for source in ('startup', 'resume', 'compact'):
            self.assertNotIn('rol tras reciclar', self.start(source, session='cli-closer'), source)
        self.assertNotIn('picked_up_at', self.marker('local_closer'))

    def test_a_subagent_of_the_new_process_takes_nothing(self):
        self.closer_recycled(None)
        self.assertEqual(self.hook('SessionStart', session='cli-closer-2', source='startup', agent_id='a01'), {})
        self.assertNotIn('picked_up_at', self.marker('local_closer'))

    def test_the_owner_gets_the_pickup_order_while_its_record_still_has_the_old_cli_id(self):
        self.put_marker(applied_at=time.time() - 120, role='supervisor', trigger='T7', cli_before='cli-sup',
                        baton_path=os.path.join(self.folder, 'BATON-supervisor.md'))
        self.started('cli-sup-2', 'local_sup')
        self.assertIn('BATON-supervisor.md', self.start('startup', session='cli-sup-2'))


class SessionStartTest(HookBase):
    def fresh_marker(self, **extra):
        self.put_marker(applied_at=time.time() - 120, role='supervisor', trigger='T7', cli_before='cli-sup',
                        baton_path=os.path.join(self.folder, 'BATON-supervisor.md'), **extra)

    def test_a_subagent_of_the_supervisor_gets_no_instructions(self):
        # what the CLI sends when it compacts a subagent: the parent's session id plus agent_id and agent_type
        subagent = {'agent_id': 'a0123456789abcdef', 'agent_type': 'general-purpose'}
        for source in ('compact', 'resume', 'startup', 'clear'):
            self.assertEqual(self.hook('SessionStart', source=source, **subagent), {}, source)
        self.fresh_marker()
        self.assertEqual(self.hook('SessionStart', source='clear', **subagent), {})
        self.assertIn('BATON-supervisor.md', self.start('clear'))             # the main session still gets it
        # a main session started with `--agent` carries agent_type alone
        self.assertIn('BATON-supervisor.md',
                      json.dumps(self.hook('SessionStart', source='clear', agent_type='general-purpose')))

    def test_a_clear_with_a_fresh_marker_gets_the_pickup_order(self):
        self.fresh_marker()
        text = self.start('clear')
        self.assertIn('BATON-supervisor.md', text)
        order = [text.index(f' {n}) ') for n in range(1, 9)]
        self.assertEqual(order, sorted(order))
        self.assertIn('--skill-seen', text)
        self.assertIn('recycle --picked-up', text)

    def test_the_developers_own_clear_keeps_todays_text(self):
        plain = self.start('clear')
        self.assertIn('Si el proceso es nuevo', plain)
        self.assertNotIn('BATON', plain)

    def test_other_sources_are_unchanged_byte_for_byte(self):
        before = {s: self.start(s) for s in ('compact', 'startup', 'resume')}
        self.fresh_marker()
        self.assertEqual({s: self.start(s) for s in before}, before)

    def test_with_the_option_off_a_marker_changes_nothing(self):
        plain = self.start('clear')
        self.fresh_marker()
        self.write_config(enabled=False)
        self.assertEqual(self.start('clear'), plain)

    def test_a_stale_or_picked_up_marker_is_ignored(self):
        plain = self.start('clear')
        self.put_marker(applied_at=time.time() - 3600, role='supervisor')
        self.assertEqual(self.start('clear'), plain)
        self.fresh_marker(picked_up_at=time.time())
        self.assertEqual(self.start('clear'), plain)

    def test_a_recycled_helper_gets_its_role_text_once(self):
        self.put_marker('local_closer', applied_at=time.time() - 60, role='closer', lock=self.key, cli_before='cli-closer')
        text = self.start('clear', session='cli-closer')
        self.assertIn('wait-closer', text)
        self.assertEqual(self.start('clear', session='cli-closer'), '')
