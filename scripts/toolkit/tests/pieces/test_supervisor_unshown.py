"""Deliverables the developer was never shown hold the closing of the project's sessions (`supervisor-lock unshown`).

The detector lists the videos, audios, review pages and posters written in the last `unshown.window_h` hours of a project
and its worktrees that no transcript on the machine shows as sent (`SendUserFile`) or opened in his Chrome after the file
was written. Three places enforce it: `closable` and the CLOSABLE signal are empty while something is unshown (the
HOLD-UNSHOWN signal and line say what), the supervisor's Stop hook asks to show it, and the app's archive_session and
clear_session are denied by the PreToolUse hook. A deliverable that is not for him is waived with `--waive --why`.

Everything runs in a throwaway HOME with synthetic transcripts and app records; the machine's own state is never read.
The helpers come from test_supervisor_lock (imported as a module, so its test classes are not collected twice).
"""
import json
import os
import re
import time
import unittest

from scripts.toolkit.tests.pieces import test_supervisor_lock as sl


def slug(path):
    return re.sub(r'[^A-Za-z0-9-]', '-', path)


class UnshownBase(sl.TitlesBase):
    def setUp(self):
        super().setUp()
        self.projects = self.mkdir('claude-projects')
        self.env.update(SUPERVISOR_PROJECTS_DIR=self.projects, SUPERVISOR_SESSIONS_DIR=self.mkdir('cli-sessions'),
                        SUPERVISOR_SELFTEST_NO_REPORT='1', SUPERVISOR_UNSHOWN_TTL='0', SUPERVISOR_UNSHOWN_SETTLE_S='0')
        self.final = os.path.join(self.repo_dir, 'videos', 'demo-a', 'final')
        os.makedirs(self.final)

    def write(self, path, text='x', age_s=60):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as fh:
            fh.write(text)
        stamp = time.time() - age_s
        os.utime(path, (stamp, stamp))
        return path

    def transcript(self, name, tool_calls, cwd=None, folder=None, result='ok'):
        """A transcript with one assistant record per (tool name, input, age in seconds) of `tool_calls`, each followed
        by the result record of its call: `ok`, `error` (is_error) or None (no result yet)."""
        folder = os.path.join(self.projects, folder or slug(cwd or self.repo_dir))
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, name + '.jsonl')
        with open(path, 'a') as fh:
            for tool, tool_input, age_s in tool_calls:
                self.calls = getattr(self, 'calls', 0) + 1
                call_id = f'toolu_{self.calls}'
                stamp = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() - age_s))
                fh.write(json.dumps({'type': 'assistant', 'timestamp': stamp, 'cwd': cwd or self.repo_dir,
                                     'message': {'role': 'assistant', 'content': [
                                         {'type': 'tool_use', 'id': call_id, 'name': tool, 'input': tool_input}]}}) + '\n')
                if result is None:
                    continue
                body = ({'content': 'Error: the app denied the file', 'is_error': True} if result == 'error'
                        else {'content': f'{len(tool_input.get("files") or [1])} files delivered to user.'})
                fh.write(json.dumps({'type': 'user', 'timestamp': stamp, 'message': {'role': 'user', 'content': [
                    dict(body, type='tool_result', tool_use_id=call_id)]}}) + '\n')
        return path

    def send(self, files, age_s=5, name='shower', result='ok'):
        return self.transcript(name, [('SendUserFile', {'files': files, 'caption': 'c'}, age_s)], result=result)

    def unshown(self, *args):
        r = self.run_cli('unshown', '--dir', self.repo_dir, *args)
        self.assertNotIn('Traceback', r.stderr)
        return r

    def unshown_json(self):
        r = self.unshown('--json')
        return r.returncode, json.loads(r.stdout)

    def closable_text(self):
        r = self.run_cli('closable', '--dir', self.repo_dir)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def hook(self, tool, tool_input, cwd=None):
        r = self.run_cli('hook', stdin=json.dumps({'hook_event_name': 'PreToolUse', 'tool_name': tool, 'session_id': 'cli-x',
                                                   'cwd': cwd or self.repo_dir, 'tool_input': tool_input}))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('Traceback', r.stderr)
        return json.loads(r.stdout) if r.stdout.strip() else None


class DetectorTest(UnshownBase):
    def test_a_project_without_deliverables_is_clean(self):
        self.write(os.path.join(self.repo_dir, 'src', 'main.py'))
        code, data = self.unshown_json()
        self.assertEqual((code, data['entries']), (0, []))
        self.assertEqual(self.unshown().returncode, 0)
        self.assertIn('nada por ver', self.unshown().stdout)

    def test_one_entry_per_delivery_folder_and_exit_1(self):
        for name in ('a.mp4', 'b.mp4', 'a-poster.jpg', 'review.html'):
            self.write(os.path.join(self.final, name))
        self.write(os.path.join(self.repo_dir, 'notes', 'informe-semana.html'))
        self.write(os.path.join(self.repo_dir, 'notes', 'index.html'))   # not a deliverable by name
        r = self.unshown()
        self.assertEqual(r.returncode, 1, r.stdout)
        code, data = self.unshown_json()
        self.assertEqual(code, 1)
        found = {e['dir']: sorted(os.path.basename(f['path']) for f in e['files']) for e in data['entries']}
        self.assertEqual(found, {self.final: ['a-poster.jpg', 'a.mp4', 'b.mp4', 'review.html'],
                                 os.path.join(self.repo_dir, 'notes'): ['informe-semana.html']})
        self.assertIn('POR VER', r.stdout)

    def test_images_count_only_inside_final_or_review_and_noise_folders_are_skipped(self):
        self.write(os.path.join(self.final, 'frame.png'))
        self.write(os.path.join(self.repo_dir, 'assets', 'logo.png'))
        self.write(os.path.join(self.repo_dir, 'node_modules', 'pkg', 'demo.mp4'))
        self.write(os.path.join(self.repo_dir, '.claude', 'worktrees', 'w1', 'demo.mp4'))
        self.write(os.path.join(self.repo_dir, 'tools', 'revision.template.html'))
        _, data = self.unshown_json()
        self.assertEqual([e['dir'] for e in data['entries']], [self.final])

    def test_working_and_input_folders_are_not_deliveries_but_final_and_a_loose_review_page_are(self):
        self.write(os.path.join(self.repo_dir, 'videos', 'demo-a', 'out', 'render.mp4'))
        self.write(os.path.join(self.repo_dir, 'videos', 'demo-a', 'out', 'review.html'))
        self.write(os.path.join(self.repo_dir, 'videos', 'sources', '2026-12-17-ref', 'reference.mp4'))
        self.write(os.path.join(self.repo_dir, 'videos', 'demo-a', 'assets', 'shots', 'take-1.mp4'))
        self.write(os.path.join(self.repo_dir, 'work', 'final', 'x.mp4'))          # a final/ inside a working folder
        self.write(os.path.join(self.repo_dir, 'loose', 'clip.mp4'))               # a video outside final/ and review/
        self.write(os.path.join(self.final, 'delivered.mp4'))
        self.write(os.path.join(self.repo_dir, 'audits', 'REVISION.html'))
        self.write(os.path.join(self.repo_dir, 'audits', 'INFORME.html'))
        _, data = self.unshown_json()
        found = {e['dir']: sorted(os.path.basename(f['path']) for f in e['files']) for e in data['entries']}
        self.assertEqual(found, {self.final: ['delivered.mp4'],
                                 os.path.join(self.repo_dir, 'audits'): ['INFORME.html', 'REVISION.html']})

    def test_the_skipped_folders_are_configurable_and_a_wrong_list_keeps_the_default(self):
        self.write(os.path.join(self.repo_dir, 'videos', 'demo-a', 'out', 'review.html'))
        self.write(os.path.join(self.repo_dir, 'drafts', 'review.html'))
        cfg = os.path.join(self.config, 'supervision.json')
        with open(cfg, 'w') as fh:
            json.dump({'unshown': {'skip_dirs': ['drafts']}}, fh)
        found = sorted(os.path.relpath(e['dir'], self.repo_dir) for e in self.unshown_json()[1]['entries'])
        self.assertEqual(found, ['videos/demo-a/out'])   # `out` is no longer skipped, `drafts` is
        for wrong in ('out', ['a/b'], [3], ['']):
            with open(cfg, 'w') as fh:
                json.dump({'unshown': {'skip_dirs': wrong}}, fh)
            found = sorted(os.path.relpath(e['dir'], self.repo_dir) for e in self.unshown_json()[1]['entries'])
            self.assertEqual(found, ['drafts'], wrong)    # the default list again: `out` skipped, `drafts` not

    def test_a_file_older_than_the_window_is_not_listed(self):
        self.write(os.path.join(self.final, 'old.mp4'), age_s=80 * 3600)
        code, data = self.unshown_json()
        self.assertEqual((code, data['entries'], data['window_h']), (0, [], 72))

    def test_the_window_comes_from_the_supervision_piece(self):
        self.write(os.path.join(self.final, 'old.mp4'), age_s=80 * 3600)
        with open(os.path.join(self.config, 'supervision.json'), 'w') as fh:
            json.dump({'unshown': {'window_h': 100}}, fh)
        code, data = self.unshown_json()
        self.assertEqual((code, data['window_h'], len(data['entries'])), (1, 100, 1))

    def test_the_option_off_lists_nothing(self):
        self.write(os.path.join(self.final, 'a.mp4'))
        with open(os.path.join(self.config, 'supervision.json'), 'w') as fh:
            json.dump({'unshown': {'enabled': False}}, fh)
        self.assertEqual(self.unshown().returncode, 0)
        self.assertEqual(self.hook('mcp__ccd_session_mgmt__archive_session', {'session_id': 'self'}), None)

    def test_a_wrong_option_value_keeps_the_gate_on_with_the_default_window(self):
        self.write(os.path.join(self.final, 'a.mp4'))
        with open(os.path.join(self.config, 'supervision.json'), 'w') as fh:
            json.dump({'unshown': {'window_h': 'many'}}, fh)
        code, data = self.unshown_json()
        self.assertEqual((code, data['window_h']), (1, 72))


class ShownTest(UnshownBase):
    def setUp(self):
        super().setUp()
        self.video = self.write(os.path.join(self.final, 'a.mp4'), age_s=600)
        self.page = self.write(os.path.join(self.final, 'review.html'), '<video src="a.mp4" poster="a-poster.jpg"></video>',
                               age_s=600)

    def test_send_user_file_of_the_exact_files_frees_them(self):
        self.send([self.video, self.page])
        self.assertEqual(self.unshown_json()[0], 0)

    def test_a_showing_before_the_file_was_rewritten_does_not_count(self):
        self.send([self.video, self.page], age_s=300)
        self.assertEqual(self.unshown_json()[0], 0)
        self.write(self.video, 'new cut', age_s=10)   # rewritten after it was shown
        code, data = self.unshown_json()
        self.assertEqual(code, 1)
        self.assertEqual([os.path.basename(f['path']) for e in data['entries'] for f in e['files']], ['a.mp4'])

    def test_a_shown_review_page_covers_what_it_links_to(self):
        self.send([self.page])
        self.assertEqual(self.unshown_json()[0], 0)

    def test_a_review_page_in_another_folder_covers_the_videos_it_links_by_relative_path(self):
        os.remove(self.page)
        index = self.write(os.path.join(self.repo_dir, 'videos', 'demo', 'final', 'revision.html'),
                           '<a href="../../demo-a/final/a.mp4">a</a>', age_s=500)
        self.assertEqual(self.unshown_json()[0], 1)
        self.send([index])
        self.assertEqual(self.unshown_json()[0], 0)

    def test_a_page_shown_before_it_was_rewritten_covers_nothing(self):
        self.send([self.page], age_s=3600)
        self.write(self.page, '<video src="a.mp4"></video>', age_s=30)
        self.assertEqual(self.unshown_json()[0], 1)

    def test_opening_the_page_in_chrome_counts(self):
        self.transcript('chrome', [('Bash', {'command': f'google-chrome --profile-directory=Default {self.page}'}, 5)])
        self.assertEqual(self.unshown_json()[0], 0)

    def test_a_command_that_only_mentions_chrome_does_not_count(self):
        self.transcript('nochrome', [('Bash', {'command': f'ls {self.final} # google-chrome later'}, 5),
                                     ('Bash', {'command': f'cat {self.page}'}, 5)])
        self.assertEqual(self.unshown_json()[0], 1)

    def test_the_evidence_may_come_from_any_session_of_the_machine_archived_ones_included(self):
        other = self.transcript('archived', [('SendUserFile', {'files': [self.video, self.page]}, 5)], cwd='/somewhere/else',
                                folder='-somewhere-else')
        self.assertTrue(os.path.exists(other))
        self.assertEqual(self.unshown_json()[0], 0)

    def test_a_subagent_transcript_does_not_count(self):
        folder = os.path.join(self.projects, slug(self.repo_dir), 'cli-1', 'subagents')
        os.makedirs(folder)
        stamp = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() - 5))
        with open(os.path.join(folder, 'agent-1.jsonl'), 'w') as fh:
            fh.write(json.dumps({'type': 'assistant', 'timestamp': stamp, 'message': {'content': [
                {'type': 'tool_use', 'id': 'toolu_sub', 'name': 'SendUserFile',
                 'input': {'files': [self.video, self.page]}}]}}) + '\n')
            fh.write(json.dumps({'type': 'user', 'timestamp': stamp, 'message': {'content': [
                {'type': 'tool_result', 'tool_use_id': 'toolu_sub', 'content': '2 files delivered to user.'}]}}) + '\n')
        self.assertEqual(self.unshown_json()[0], 1)

    def test_a_send_whose_result_is_an_error_does_not_count(self):
        self.send([self.video, self.page], result='error')
        self.assertEqual(self.unshown_json()[0], 1)

    def test_a_send_with_no_result_yet_counts_once_the_result_arrives(self):
        path = self.send([self.video, self.page], result=None)
        self.assertEqual(self.unshown_json()[0], 1)
        with open(path, 'a') as fh:   # the result is appended to the same transcript later
            fh.write(json.dumps({'type': 'user', 'message': {'content': [
                {'type': 'tool_result', 'tool_use_id': 'toolu_%d' % self.calls, 'content': '2 files delivered to user.'}]}}) + '\n')
        self.assertEqual(self.unshown_json()[0], 0)

    def test_the_transcript_cache_picks_up_what_a_transcript_grew(self):
        self.send([self.page], age_s=3600, name='long')
        self.write(self.page, '<video src="a.mp4"></video>', age_s=300)
        self.assertEqual(self.unshown_json()[0], 1)
        self.transcript('long', [('SendUserFile', {'files': [self.page]}, 2)])   # appended to the same transcript
        self.assertEqual(self.unshown_json()[0], 0)


class WaiverTest(UnshownBase):
    def setUp(self):
        super().setUp()
        self.video = self.write(os.path.join(self.final, 'a.mp4'), age_s=600)

    def test_a_waiver_needs_a_real_reason(self):
        r = self.unshown('--waive', self.video, '--why', 'no')
        self.assertEqual(r.returncode, 2)
        self.assertIn('at least', r.stderr)
        r = self.unshown('--waive', self.video)
        self.assertEqual(r.returncode, 2)
        self.assertEqual(self.unshown_json()[0], 1)

    def test_a_waived_file_is_listed_apart_and_no_longer_holds(self):
        r = self.unshown('--waive', self.video, '--why', 'intermediate render, not for him')
        self.assertEqual(r.returncode, 0, r.stderr)
        code, data = self.unshown_json()
        self.assertEqual((code, data['entries']), (0, []))
        self.assertEqual([(w['path'], w['why']) for w in data['waived']], [(self.video, 'intermediate render, not for him')])
        text = self.unshown().stdout
        self.assertIn('EXENTA', text)
        self.assertIn('intermediate render', text)

    def test_a_folder_waiver_covers_what_is_there_but_not_a_later_rewrite(self):
        self.write(os.path.join(self.final, 'b.mp4'), age_s=500)
        self.assertEqual(self.unshown('--waive', self.final, '--why', 'draft folder of an internal test').returncode, 0)
        self.assertEqual(self.unshown_json()[0], 0)
        self.write(os.path.join(self.final, 'c.mp4'), age_s=-30)
        code, data = self.unshown_json()
        self.assertEqual(code, 1)
        self.assertEqual([os.path.basename(f['path']) for e in data['entries'] for f in e['files']], ['c.mp4'])

    def test_waiving_a_missing_path_is_refused(self):
        r = self.unshown('--waive', os.path.join(self.final, 'nothing.mp4'), '--why', 'it does not exist at all')
        self.assertEqual(r.returncode, 2)


class WorktreeTest(UnshownBase):
    def test_a_deliverable_in_a_worktree_is_found_and_a_stale_tracked_copy_is_not(self):
        tracked = self.write(os.path.join(self.repo_dir, 'demo', 'review.html'))
        env = dict(self.env)
        import subprocess
        subprocess.run(['git', 'add', '-A'], cwd=self.repo_dir, check=True, env=env)
        subprocess.run(['git', '-c', 'user.name=t', '-c', 'user.email=t@t', 'commit', '-q', '-m', 'add'], cwd=self.repo_dir,
                       check=True, env=env, capture_output=True)
        wt = os.path.join(self.tmp, 'wt-feature')
        subprocess.run(['git', 'worktree', 'add', '-q', '-b', 'feature', wt], cwd=self.repo_dir, check=True, env=env)
        self.write(os.path.join(wt, 'videos', 'new', 'final', 'x.mp4'))
        code, data = self.unshown_json()
        dirs = sorted(e['dir'] for e in data['entries'])
        self.assertEqual(code, 1)
        self.assertIn(os.path.dirname(tracked), dirs)                                   # the checkout's own file
        self.assertIn(os.path.join(wt, 'videos', 'new', 'final'), dirs)                  # the worktree's new file
        self.assertNotIn(os.path.join(wt, 'demo'), dirs)                                 # a tracked copy made by the checkout


class ClosableGateTest(UnshownBase):
    def setUp(self):
        super().setUp()
        self.take_lock()
        self.record('local_old', 'Tarea terminada', lastActivityAt=1)
        self.video = self.write(os.path.join(self.final, 'a.mp4'), age_s=600)
        self.page = self.write(os.path.join(self.final, 'review.html'), '<video src="a.mp4"></video>', age_s=600)

    def test_without_deliverables_the_finished_session_is_closable_as_before(self):
        os.remove(self.video)
        os.remove(self.page)
        out = self.closable_text()
        self.assertIn('CLOSABLE local_old', out)
        self.assertNotIn('HOLD-UNSHOWN', out)

    def test_with_an_unshown_delivery_nothing_is_offered_and_hold_unshown_says_why(self):
        out = self.closable_text()
        self.assertNotIn('CLOSABLE local_old', out)
        self.assertIn(f'HOLD-UNSHOWN {self.final}', out)
        self.assertIn('0 to close now', out)
        data = json.loads(self.run_cli('closable', '--dir', self.repo_dir, '--json').stdout)
        self.assertEqual((data['closable'], len(data['unshown'])), ([], 1))

    def test_after_the_showing_the_session_is_closable_again(self):
        self.send([self.video, self.page])
        out = self.closable_text()
        self.assertIn('CLOSABLE local_old', out)
        self.assertNotIn('HOLD-UNSHOWN', out)

    def test_wait_closer_offers_nothing_while_something_is_unshown(self):
        r = self.run_cli('wait-closer', '--dir', self.repo_dir, '--session', 'local_closer', '--timeout', '3',
                         '--interval', '1')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('CLOSABLE', r.stdout)
        self.assertIn('TIMEOUT', r.stdout)
        self.send([self.video, self.page])
        r = self.run_cli('wait-closer', '--dir', self.repo_dir, '--session', 'local_closer', '--timeout', '30',
                         '--interval', '1')
        self.assertIn('CLOSABLE local_old', r.stdout)

    def test_the_watcher_announces_hold_unshown_once_per_delivery(self):
        def wait():
            return self.run_cli('wait', '--dir', self.repo_dir, '--owner', 'local_sup', '--guard', '--timeout', '8', '--all-idle-after', '0', '--exclude', 'local_box',
                                '--interval', '1')
        first = wait()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn('HOLD-UNSHOWN', first.stdout)
        self.assertNotIn('CLOSABLE local_old', first.stdout)
        second = wait()
        self.assertNotIn('HOLD-UNSHOWN', second.stdout)   # once per delivery
        self.write(os.path.join(self.final, 'b.mp4'), age_s=1)   # another write: a delivery to announce again
        self.assertIn('HOLD-UNSHOWN', wait().stdout)

    def test_a_folder_still_being_written_is_held_but_not_announced_until_it_settles(self):
        env = {'SUPERVISOR_UNSHOWN_SETTLE_S': '1800'}   # the files are 10 min old: still settling
        r = self.run_cli('wait', '--dir', self.repo_dir, '--owner', 'local_sup', '--guard', '--timeout', '4',
                         '--interval', '1', '--all-idle-after', '0', '--exclude', 'local_box', env=env)
        self.assertNotIn('HOLD-UNSHOWN', r.stdout)
        self.assertNotIn('CLOSABLE local_old', self.closable_text())   # the closing is held at once all the same

    def test_status_says_it_in_one_line_after_the_watcher_looked(self):
        self.run_cli('unshown', '--dir', self.repo_dir)   # the detector run leaves nothing for status: only the gates do
        self.run_cli('closable', '--dir', self.repo_dir)  # the gates keep the result status reads
        out = self.run_cli('status', '--dir', self.repo_dir).stdout
        self.assertRegex(out, r'UNSHOWN 1 entrega\(s\)')
        self.assertEqual(json.loads(self.run_cli('status', '--dir', self.repo_dir, '--json').stdout)['unshown'], 1)
        self.send([self.video, self.page])
        self.run_cli('closable', '--dir', self.repo_dir)
        time.sleep(0.1)
        self.assertNotIn('UNSHOWN', self.run_cli('status', '--dir', self.repo_dir).stdout)


class ArchiveGateTest(UnshownBase):
    def setUp(self):
        super().setUp()
        self.take_lock()
        self.record('local_old', 'Tarea terminada', lastActivityAt=1)
        self.video = self.write(os.path.join(self.final, 'a.mp4'), age_s=600)
        self.archive = 'mcp__ccd_session_mgmt__archive_session'
        self.clear = 'mcp__ccd_session_mgmt__clear_session'

    def reason(self, answer):
        self.assertEqual(answer['hookSpecificOutput']['permissionDecision'], 'deny')
        return answer['hookSpecificOutput']['permissionDecisionReason']

    def test_archiving_a_session_of_the_project_is_denied_and_says_what_to_show(self):
        reason = self.reason(self.hook(self.archive, {'session_id': 'local_old'}))
        self.assertIn('No se puede archivar', reason)
        self.assertIn(self.final, reason)
        self.assertIn('SendUserFile', reason)
        self.assertIn('--waive', reason)

    def test_the_target_is_the_session_archived_not_the_caller(self):
        elsewhere = self.mkdir('elsewhere')
        self.assertIsNone(self.hook(self.archive, {'session_id': 'local_unknown'}, cwd=elsewhere))
        self.reason(self.hook(self.archive, {'session_id': 'local_old'}, cwd=elsewhere))

    def test_self_resolves_to_the_caller_folder(self):
        self.reason(self.hook(self.archive, {'session_id': 'self'}))
        self.assertIsNone(self.hook(self.archive, {'session_id': 'self'}, cwd=self.mkdir('elsewhere')))

    def test_clearing_another_session_is_denied_but_a_session_clearing_itself_is_not(self):
        self.assertIn('vaciar', self.reason(self.hook(self.clear, {'session_id': 'local_old'})))
        self.assertIsNone(self.hook(self.clear, {'session_id': 'self'}))

    def test_after_the_showing_the_archive_passes(self):
        self.send([self.video])
        self.assertIsNone(self.hook(self.archive, {'session_id': 'local_old'}))

    def test_a_project_with_no_deliveries_archives_as_before(self):
        os.remove(self.video)
        self.assertIsNone(self.hook(self.archive, {'session_id': 'local_old'}))

    def test_a_waiver_lets_the_archive_pass(self):
        self.assertEqual(self.unshown('--waive', self.video, '--why', 'an internal render nobody judges').returncode, 0)
        self.assertIsNone(self.hook(self.archive, {'session_id': 'local_old'}))

    def test_a_broken_payload_or_an_unknown_folder_fails_open(self):
        self.assertIsNone(self.hook(self.archive, {}, cwd='/nonexistent-folder'))
        self.assertIsNone(self.hook(self.archive, {'session_id': 5}, cwd=self.mkdir('elsewhere')))

    def test_other_tools_are_untouched(self):
        self.assertIsNone(self.hook('Bash', {'command': 'ls'}))
        self.assertIsNone(self.hook('mcp__ccd_session_mgmt__stop_session', {'session_id': 'local_old'}))


class StopBlockTest(UnshownBase):
    def setUp(self):
        super().setUp()
        self.take_lock()
        self.video = self.write(os.path.join(self.final, 'a.mp4'), age_s=600)

    def stop(self):
        r = self.run_cli('hook', stdin=json.dumps({'hook_event_name': 'Stop', 'session_id': 'cli-sup', 'cwd': self.repo_dir,
                                                   'stop_hook_active': False}))
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout

    def test_the_supervisor_function_asks_to_show_it_once_per_window(self):
        code = ('import sys; sys.path.insert(0, sys.argv[1].rsplit("/", 1)[0] + "/lib"); '
                'from supervisor import unshown, projects, lock; '
                f'p = projects.resolve({self.repo_dir!r}); owner = dict(lock.Store().read(p["key"]), key=p["key"]); '
                'print(unshown.stop_block(owner, "local_sup")); print("--"); print(unshown.stop_block(owner, "local_sup"))')
        out = self.python(code)
        first, second = out.split('\n--\n')
        self.assertIn('Antes de terminar el turno', first)
        self.assertIn('SendUserFile', first)
        self.assertEqual(second.strip(), '')


class ReportTest(UnshownBase):
    def render(self, snap_extra):
        code = ('import sys; sys.path.insert(0, sys.argv[1].rsplit("/", 1)[0] + "/lib"); import json; '
                'from supervisor import report_render; '
                f'snap = {{"asks": {{"presented": [], "unpresented": 0}}, **json.loads({snap_extra!r})}}; '
                'print("\\n".join(report_render._section_asks(snap, 10)))')
        return self.python(code, env={'SUPERVISOR_PROJECTS_DIR': self.projects})

    def test_the_section_for_what_waits_on_him_counts_the_deliveries_only_when_there_are_some(self):
        self.assertNotIn('enseñado', self.render('{}'))
        self.assertIn('2 entregas hechas', self.render('{"unshown": 2}'))
        self.assertIn('1 entrega hecha', self.render('{"unshown": 1}'))
        self.assertNotIn('Nada', self.render('{"unshown": 1}').split('\n')[0])


if __name__ == '__main__':
    unittest.main()
