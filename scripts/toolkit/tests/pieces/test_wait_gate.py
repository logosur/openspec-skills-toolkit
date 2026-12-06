"""Tests for global/hooks/wait-gate (PreToolUse gate for background waits).

The hook runs as a subprocess with the JSON on stdin, a temporary HOME, its own state dir and a temporary config
folder, so nothing of the machine is read or written.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import textwrap

from scripts.toolkit.paths import REPO_ROOT

HOOK = str(REPO_ROOT / 'global/hooks/wait-gate')
LIB = str(REPO_ROOT / 'global/scripts/lib')
JOB = '20990101-000000-abcdef'
RUN = '20990101-000000-abcd'
UNTIL = 'until grep -q "Ready" dev.log; do sleep 1; done'


class GateBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='wait-gate-test-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.state = os.path.join(self.tmp, 'state')
        self.config = os.path.join(self.tmp, 'config')
        self.downloads = os.path.join(self.tmp, 'downloads')
        os.makedirs(self.config)
        os.makedirs(self.downloads)
        self.extra = {}

    def set_config(self, **values):
        with open(os.path.join(self.config, 'supervision.json'), 'w') as handle:
            json.dump(values, handle)

    def run_hook(self, stdin, **env):
        full = dict(os.environ, HOME=self.tmp, WAIT_GATE_STATE=self.state, CLAUDE_TOOLKIT_CONFIG_DIR=self.config,
                    XDG_DOWNLOAD_DIR=self.downloads, XDG_DESKTOP_DIR=os.path.join(self.tmp, 'desktop'))
        full.update(self.extra)
        full.update(env)
        if not isinstance(stdin, str):
            stdin = json.dumps(stdin)
        r = subprocess.run([sys.executable, HOOK], input=stdin, capture_output=True, text=True, env=full, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertNotIn('Traceback', r.stderr)
        return r

    def background(self, command, **extra):
        payload = {'tool_name': 'Bash', 'tool_input': {'command': command, 'run_in_background': True},
                   'session_id': 'sess-1', 'cwd': self.tmp}
        payload.update(extra)
        return self.run_hook(payload)

    def check(self, commands, **env):
        """`waits.gate_check` of each command (as a background call), run in one interpreter with the same temporary
        HOME and configuration as the hook: [{rule, reason, proposal} or None]."""
        full = dict(os.environ, HOME=self.tmp, CLAUDE_TOOLKIT_CONFIG_DIR=self.config, XDG_DOWNLOAD_DIR=self.downloads,
                    XDG_DESKTOP_DIR=os.path.join(self.tmp, 'desktop'))
        full.update(env)
        prog = textwrap.dedent('''\
            import json, sys
            sys.path.insert(0, %r)
            from supervisor import waits
            print(json.dumps([waits.gate_check(c, True, False, %r) for c in json.loads(sys.argv[1])]))
            ''') % (LIB, self.tmp)
        r = subprocess.run([sys.executable, '-c', prog, json.dumps(commands)], capture_output=True, text=True,
                           env=full, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def log(self, name):
        try:
            with open(os.path.join(self.state, name)) as handle:
                return handle.read()
        except OSError:
            return ''

    def assert_allowed(self, result):
        self.assertEqual(result.stdout, '')

    def assert_denied(self, result):
        data = json.loads(result.stdout)['hookSpecificOutput']
        self.assertEqual(data['hookEventName'], 'PreToolUse')
        self.assertEqual(data['permissionDecision'], 'deny')
        return data['permissionDecisionReason']


class BoundTest(GateBase):
    def test_the_harness_usual_until_loop(self):
        reason = self.assert_denied(self.background(UNTIL))
        self.assertIn('timeout', reason)
        self.assertIn('dev.log', reason)

    def test_the_same_loop_with_a_bound(self):
        self.assert_allowed(self.background("timeout 1800 bash -c 'until grep -q \"Ready\" dev.log; do sleep 1; done'"))

    def test_foreground(self):
        self.assert_allowed(self.run_hook({'tool_name': 'Bash', 'tool_input': {'command': UNTIL}, 'cwd': self.tmp}))
        self.assert_allowed(self.run_hook({'tool_name': 'Bash', 'tool_input': {'command': UNTIL,
                                                                               'run_in_background': False}}))

    def test_the_monitor_tool_is_not_judged(self):
        self.assert_allowed(self.run_hook({'tool_name': 'Monitor', 'tool_input': {'command': UNTIL}}))

    def test_the_terminal_tool_is_judged_without_the_flag(self):
        reason = self.assert_denied(self.run_hook(
            {'tool_name': 'mcp__terminal__run_in_terminal', 'tool_input': {'command': UNTIL}, 'cwd': self.tmp}))
        self.assertIn('timeout', reason)

    def test_a_canonical_wait_without_a_timeout(self):
        reason = self.assert_denied(self.background(f'heavy-job wait {JOB}'))
        self.assertIn('--timeout', reason)

    def test_a_canonical_wait_with_a_timeout(self):
        self.assert_allowed(self.background(f'heavy-job wait {JOB} --timeout 3600'))

    def test_a_ten_hour_bound(self):
        self.set_config(wait_max_bound_min=120)
        reason = self.assert_denied(self.background(f'cloud-tests wait {RUN} --timeout 36000'))
        self.assertIn('--timeout', reason)
        self.assert_allowed(self.background(f'cloud-tests wait {RUN} --timeout 7200'))

    def test_the_watcher_is_exempt(self):
        self.assert_allowed(self.background('~/.claude/scripts/supervisor-lock wait --owner local_x --timeout 21600'))

    def test_a_command_that_is_not_a_wait_passes(self):
        self.assert_allowed(self.background('npm run dev'))
        self.assert_allowed(self.background('sleep 5 && echo done'))

    def test_a_loop_next_to_a_dev_server_is_still_bounded(self):
        # B1: the dev server in the background is fine, the loop after it is a wait like any other
        reason = self.assert_denied(self.background('npm run dev & until curl -s localhost:1 >/dev/null; do sleep 1; done'))
        self.assertIn('timeout', reason)
        self.assert_allowed(self.background('npm run dev &'))


class StagesTest(GateBase):
    """B1 of the review: each stage that waits is judged by itself, whatever surrounds it."""

    def test_the_command_name_is_normalised(self):
        for cmd in (f'~/.claude/scripts/heavy-job wait {JOB}', f'/usr/local/bin/heavy-job wait {JOB}',
                    f'env FOO=1 heavy-job wait {JOB}', f'nice -n 10 heavy-job wait {JOB}', f'exec heavy-job wait {JOB}',
                    f'command heavy-job wait {JOB}'):
            with self.subTest(cmd=cmd):
                self.assertIn('--timeout', self.assert_denied(self.background(cmd)))

    def test_filters_and_reports_are_not_other_work(self):
        for cmd in (f'heavy-job wait {JOB} 2>&1 | tail -40', UNTIL + '; tail -5 dev.log', 'tail -f x.log | grep ERR',
                    f'cloud-tests wait {RUN} --timeout 36000 | tee out.txt | tail -5 ; echo fin', 'cd /w && ' + UNTIL + ' && date'):
            with self.subTest(cmd=cmd):
                self.assert_denied(self.background(cmd))

    def test_work_before_a_wait_does_not_hide_it(self):
        self.assert_denied(self.background('make build; ' + UNTIL))
        self.assert_denied(self.background('make build && ' + UNTIL))

    def test_a_loop_that_works_is_denied_too(self):
        self.assert_denied(self.background('while true; do ./snap.sh >> log; sleep 300; done'))

    def test_bounded_forms_still_pass(self):
        for cmd in (f'~/.claude/scripts/heavy-job wait {JOB} --timeout 600 2>&1 | tail -40',
                    f'heavy-job run --detach --kind test -- make test', 'npm run dev > dev.log 2>&1 &',
                    "timeout 600 bash -c 'tail -f x.log' | grep ERR", 'make build; sleep 30; tail -5 dev.log'):
            with self.subTest(cmd=cmd):
                self.assert_allowed(self.background(cmd))


class ShellWaitTest(GateBase):
    """Review C-d: the shell's own `wait` ends when its children end; each child is judged for what it is."""

    def test_parallel_work_and_wait_pass(self):
        for command in ('npm run build & npm run lint & wait', 'make a & PID=$!; wait $PID', 'make a & make b & wait; echo done',
                        '(make a &) ; wait', 'make a & P1=$!; make b & P2=$!; wait $P1 $P2'):
            with self.subTest(command=command):
                self.assert_allowed(self.background(command))

    def test_a_child_that_is_an_unbounded_wait_is_denied_for_what_it_is(self):
        reason = self.assert_denied(self.background('tail -f x.log & wait'))
        self.assertIn('timeout 3600 tail -f x.log & wait', reason)
        reason = self.assert_denied(self.background(f'heavy-job wait {JOB} & wait'))
        self.assertIn(f'heavy-job wait --timeout 3600 {JOB} & wait', reason)
        self.assertIn('--timeout', self.assert_denied(self.background(f'make a & heavy-job wait {JOB}; wait')))

    def test_a_bounded_child_passes(self):
        self.assert_allowed(self.background('timeout 600 tail -f x.log & wait'))

    def test_no_proposal_wraps_the_build(self):
        reason = self.assert_denied(self.background('make build & until ! kill -0 $! 2>/dev/null; do sleep 1; done'))
        self.assertNotIn('timeout 3600 bash -c', reason)
        self.assertIn('No hay una orden lista', reason)


class HeredocTest(GateBase):
    """Review C-e: the body of a here-document is data. It is never judged, never edited by a proposal; the command that
    runs the script afterwards is judged as written."""
    BODY = 'until [ -f x ]; do sleep 1; done'

    def test_a_loop_in_a_heredoc_body_is_data(self):
        for label, command in (
                ('quoted', f"cat > x.sh <<'EOS'\n{self.BODY}\nEOS\ntimeout 60 bash x.sh"),
                ('plain', f"cat > x.sh <<EOS\n{self.BODY}\nEOS\ntimeout 60 bash x.sh"),
                ('tabs', f"cat > x.sh <<-EOS\n\t{self.BODY}\n\tEOS\ntimeout 60 bash x.sh"),
                ('double quoted', f'cat > x.sh <<"EOS"\n{self.BODY}\nEOS\ntimeout 60 bash x.sh'),
                ('two of them', f"cat > a.sh <<'A'\n{self.BODY}\nA\ncat > b.sh <<'B'\ntail -f y.log\nB\nbash a.sh && bash b.sh"),
                ('two on one line', f"cat <<A <<B\n{self.BODY}\nA\ntail -f y\nB\nls"),
                ('a body that names the delimiter inside', f"cat > x.sh <<'EOS'\n{self.BODY}\n  EOS\nEOS\nbash x.sh"),
                ('a canonical wait in the body', f"cat > x.sh <<'EOS'\nheavy-job wait {JOB}\nEOS\nbash x.sh")):
            with self.subTest(label=label):
                self.assertEqual(self.check([command])[0], None)
                self.assert_allowed(self.background(command))

    def test_the_command_after_the_heredoc_is_judged_as_written(self):
        command = f"cat > x.sh <<'EOS'\n{self.BODY}\nEOS\n{self.BODY.replace('-f x', '-f y')}"
        got = self.check([command])[0]
        self.assertEqual(got['rule'], 'unbounded')
        # the proposal bounds the loop after the heredoc and leaves the body of the heredoc byte for byte
        self.assertTrue(got['proposal'].startswith(f"cat > x.sh <<'EOS'\n{self.BODY}\nEOS\n"), got['proposal'])
        self.assertIn('timeout 3600', got['proposal'].split('\nEOS\n', 1)[1])
        self.assertIsNone(self.check([got['proposal']])[0])

    def test_a_canonical_wait_after_the_heredoc_is_bounded_in_place(self):
        command = f"cat > x.sh <<'EOS'\nheavy-job wait {JOB}\nEOS\nheavy-job wait {JOB}"
        got = self.check([command])[0]
        self.assertEqual(got['proposal'], f"cat > x.sh <<'EOS'\nheavy-job wait {JOB}\nEOS\nheavy-job wait --timeout 3600 {JOB}")

    def test_a_here_string_is_not_a_heredoc(self):
        self.assert_denied(self.background(f"cat <<< 'x'; {self.BODY}"))

    def test_a_heredoc_inside_a_loop_body(self):
        command = f"until [ -f x ]; do cat <<EOF >> log\nline\nEOF\nsleep 1; done"
        got = self.check([command])[0]
        self.assertEqual(got['rule'], 'unbounded')
        self.assertIsNone(self.check([got['proposal']])[0])


class ShellHeredocTest(GateBase):
    """Second-review regression: the body of a here-document that a shell reads as its program is code, so a wait in it is
    judged and never repaired by a proposal; a body that goes to a file or to another program stays data (C-e)."""
    BODY = HeredocTest.BODY

    FEEDS_A_SHELL = [
        ('bash', 'bash <<EOF\n{B}\nEOF'),
        ('bash quoted', "bash <<'EOF'\n{B}\nEOF"),
        ('bash -s', 'bash -s <<EOF\n{B}\nEOF'),
        ('sh', 'sh <<EOF\n{B}\nEOF'),
        ('sh -s with arguments', 'sh -s -- a b <<EOF\n{B}\nEOF'),
        ('zsh', 'zsh <<EOF\n{B}\nEOF'),
        ('dash', 'dash <<EOF\n{B}\nEOF'),
        ('tabs', 'bash <<-EOF\n\t{B}\n\tEOF'),
        ('cat into bash', 'cat <<EOF | bash\n{B}\nEOF'),
        ('cat quoted into sh -s', "cat <<'EOF' | sh -s\n{B}\nEOF"),
        ('cat into zsh', 'cat <<EOF | zsh\n{B}\nEOF'),
        ('source of stdin', 'source /dev/stdin <<EOF\n{B}\nEOF'),
        ('a command after it', 'bash <<EOF\n{B}\nEOF\necho done'),
        ('in a loop body', 'for i in 1 2; do bash <<EOF\n{B}\nEOF\ndone'),
    ]
    PLAIN_DATA = [
        ('a file', 'cat > x.sh <<EOF\n{B}\nEOF'),
        ('tee', 'tee x.sh <<EOF\n{B}\nEOF'),
        ('python', 'python3 - <<EOF\n{B}\nEOF'),
        ('git commit', 'git commit -F- <<EOF\n{B}\nEOF'),
        ('gh body file', 'gh pr create --body-file - <<EOF\n{B}\nEOF'),
        ('a shell that runs a string', "bash -c 'read x' <<EOF\n{B}\nEOF"),
        ('a shell that runs a file', 'bash run.sh <<EOF\n{B}\nEOF'),
        ('a shell that runs a file, with -s of the script', 'sh run.sh -s <<EOF\n{B}\nEOF'),
        ('cat into python', 'cat <<EOF | python3 -\n{B}\nEOF'),
        ('cat into a file', 'cat <<EOF | tee x.sh >/dev/null\n{B}\nEOF'),
        ('another descriptor', 'bash 3<<EOF\n{B}\nEOF'),
        ('two to one cat', 'cat <<A <<B\n{B}\nA\n{B}\nB'),
    ]

    def test_a_wait_in_a_heredoc_that_feeds_a_shell_is_denied_with_no_proposal(self):
        for label, template in self.FEEDS_A_SHELL:
            command = template.format(B=self.BODY)
            with self.subTest(label=label):
                got = self.check([command])[0]
                self.assertEqual(got['rule'], 'unbounded')
                self.assertIsNone(got['proposal'])
                self.assertIn('heredoc', got['reason'])
                self.assertNotIn('Orden propuesta', got['reason'])
                self.assertIn('heredoc', self.assert_denied(self.background(command)))

    def test_a_heredoc_that_goes_to_a_file_or_another_program_is_data(self):
        for label, template in self.PLAIN_DATA:
            command = template.format(B=self.BODY)
            with self.subTest(label=label):
                self.assertIsNone(self.check([command])[0])
                self.assert_allowed(self.background(command))

    def test_a_canonical_wait_in_the_body_is_judged_and_a_bounded_one_passes(self):
        got = self.check([f'bash <<EOF\nheavy-job wait {JOB}\nEOF'])[0]
        self.assertEqual(got['rule'], 'unbounded')
        self.assertIsNone(got['proposal'])
        self.assertIsNone(self.check([f'bash <<EOF\nheavy-job wait {JOB} --timeout 600\nEOF'])[0])

    def test_the_bound_of_the_shell_reaches_its_body(self):
        self.assertIsNone(self.check([f'timeout 600 bash <<EOF\n{self.BODY}\nEOF'])[0])
        self.assertIsNone(self.check([f'timeout 600 cat <<EOF | timeout 600 bash\n{self.BODY}\nEOF'])[0])
        self.assertEqual(self.check([f'timeout 99999 bash <<EOF\n{self.BODY}\nEOF'])[0]['rule'], 'too-long')

    def test_a_wait_after_such_a_heredoc_gets_no_proposal_either(self):
        # the body is code, so the whole command gets no automatic proposal: it would have to edit the heredoc
        command = f'bash <<EOF\n{self.BODY}\nEOF\n{self.BODY.replace("-f x", "-f y")}'
        got = self.check([command])[0]
        self.assertIsNone(got['proposal'])
        # the same loop after a heredoc that is data keeps its proposal (C-e)
        data = f"cat > x.sh <<'EOS'\n{self.BODY}\nEOS\n{self.BODY.replace('-f x', '-f y')}"
        self.assertIsNotNone(self.check([data])[0]['proposal'])

    def test_a_heredoc_inside_the_body_follows_the_same_rule(self):
        inner_data = f"bash <<EOF\ncat > y.sh <<IN\n{self.BODY}\nIN\ntrue\nEOF"
        self.assertIsNone(self.check([inner_data])[0])
        inner_code = f"bash <<EOF\nbash <<IN\n{self.BODY}\nIN\nEOF"
        self.assertEqual(self.check([inner_code])[0]['rule'], 'unbounded')


class CanonicalBoundTest(GateBase):
    """Review point 4: a canonical wait ends by itself at its bound, so it has a longer cap than a hand-made loop."""

    def test_a_long_canonical_wait_passes_and_a_long_loop_does_not(self):
        self.assert_allowed(self.background(f'cloud-tests wait {RUN} --timeout 21600'))
        self.assert_allowed(self.background(f'heavy-job wait {JOB} --timeout 28800 2>&1 | tail -5'))
        reason = self.assert_denied(self.background("timeout 21600 bash -c '%s'" % UNTIL))
        self.assertIn('timeout 3600', reason)

    def test_past_the_canonical_cap_the_proposal_uses_the_canonical_option(self):
        reason = self.assert_denied(self.background(f'cloud-tests wait {RUN} --timeout 36000 | tail -5'))
        self.assertIn(f'cloud-tests wait {RUN} --timeout 3600 | tail -5', reason)
        self.assertIn('8 h', reason)

    def test_the_canonical_cap_is_a_setting_and_follows_the_loop_cap_upwards(self):
        self.set_config(wait_max_canonical_bound_min=200)
        self.assert_allowed(self.background(f'cloud-tests wait {RUN} --timeout 12000'))
        self.assert_denied(self.background(f'cloud-tests wait {RUN} --timeout 13000'))
        # a value below the hand-made cap never shortens it: 120 min stays allowed
        self.set_config(wait_max_canonical_bound_min=60)
        self.assert_allowed(self.background(f'cloud-tests wait {RUN} --timeout 7200'))
        self.assert_denied(self.background(f'cloud-tests wait {RUN} --timeout 10800'))
        self.set_config(wait_max_canonical_bound_min=60, wait_max_bound_min=240)
        self.assert_allowed(self.background(f'cloud-tests wait {RUN} --timeout 14400'))

    def test_a_wait_on_an_id_in_a_variable_is_still_denied_at_launch(self):
        # the detector does not call a running one dead (its id is read from the process), but a new one has no limit
        got = self.check(['heavy-job wait "$ID"'])[0]
        self.assertEqual(got['rule'], 'unbounded')
        self.assertIn('--timeout', got['proposal'])

    def test_a_build_wait_counts_minutes_like_its_cli(self):
        # `--timeout 10800` is an abbreviation of `--timeout-min 10800`: seven and a half days
        reason = self.assert_denied(self.background(f'cloud-tests build-wait {RUN} --timeout 10800'))
        self.assertIn(f'cloud-tests build-wait {RUN} --timeout 60', reason)
        self.assert_allowed(self.background(f'cloud-tests build-wait {RUN} --timeout 120'))
        self.assert_allowed(self.background(f'cloud-tests build-wait {RUN} --timeout-min=90'))

    def test_a_prefix_of_the_option_and_an_equals_sign_are_read(self):
        self.assert_allowed(self.background(f'heavy-job wait {JOB} --time=600'))
        self.assert_allowed(self.background(f'cloud-tests wait {RUN} --tim 600'))
        self.assert_denied(self.background(f'heavy-job wait {JOB} --timeout=0'))        # 0 is «without limit» there


# One entry per form of a machine with live supervisions: (label, command, rule or None when it passes, what the
# proposal has to keep). {J} is a detached job id and {R} a cloud run id.
FORMS = [
    ('a path in front', '~/.claude/scripts/heavy-job wait {J}', 'unbounded', ['~/.claude/scripts/heavy-job wait']),
    ('2>&1 into tail', 'heavy-job wait {J} 2>&1 | tail -40', 'unbounded', ['2>&1 | tail -40']),
    ('a report after it', 'heavy-job wait {J}; echo fin', 'unbounded', ['; echo fin']),
    ('a tail of a file after it', 'heavy-job wait {J}; tail -5 dev.log', 'unbounded', ['; tail -5 dev.log']),
    ('a loop and a report', 'until grep -q Ready dev.log; do sleep 1; done; tail -5 dev.log', 'unbounded',
     ['grep -q Ready dev.log', '; tail -5 dev.log']),
    ('a follow into grep', 'tail -f x.log | grep ERR', 'unbounded', ['tail -f x.log | grep ERR']),
    ('a hand-made poll and then the canonical wait',
     'until heavy-job jobs | grep {J} | grep -qE "finished|failed"; do sleep 30; done; heavy-job wait {J} | tail -3',
     'hand-poll', ['| tail -3']),
    ('a detached job and its wait', 'heavy-job run --detach --kind test -- make test; heavy-job wait {J}', 'unbounded',
     ['heavy-job run --detach --kind test -- make test;']),
    ('a cloud wait of ten hours into tail', 'cloud-tests wait {R} --timeout 36000 | tail -5', 'too-long', ['| tail -5']),
    ('a build wait in days', 'cloud-tests build-wait {R} --timeout 10800', 'too-long', ['cloud-tests build-wait {R}']),
    ('a loop of a day behind timeout', "timeout 86400 bash -c 'until [ -f x ]; do sleep 1; done'", 'too-long', []),
    ('a loop that works every turn', 'while true; do ./snap.sh >> log; sleep 300; done', 'unbounded',
     ['./snap.sh >> log']),
    ('a loop next to a server', 'npm run dev & until curl -s localhost:1 >/dev/null; do sleep 1; done', 'unbounded',
     ['npm run dev &']),
    ('a loop inside bash -c', "bash -c 'until [ -f x ]; do sleep 1; done'", 'unbounded', ['until [ -f x ]']),
    ('a variable of the same command', 'X=/tmp/f; until [ -s $X ]; do sleep 1; done', 'unbounded', ['X=/tmp/f']),
    ('a memory wait', 'heavy-job memory --need 3 --wait', 'unbounded', ['--need 3 --wait']),
    ('an endless sleep', 'sleep infinity', 'unbounded', ['sleep infinity']),
    ('exec in front', 'exec tail -f x.log', 'unbounded', ['tail -f x.log']),
    ('an assignment in front', 'LOG=1 tail -f x.log', 'unbounded', ['LOG=1']),
    ('a poll of a detached job inside bash -c',
     "timeout 600 bash -c 'until [ -f ~/.local/state/heavy-job/detached/{J}/exit.json ]; do sleep 30; done'",
     'hand-poll', ['heavy-job wait {J}']),
    ('a poll of a cloud run', "timeout 600 bash -c 'until grep -q done runs/{R}.json; do sleep 30; done'", 'hand-poll',
     ['cloud-tests wait {R}']),
    ('a self-matching pgrep', "timeout 600 bash -c 'while pgrep -f \"make smoke\"; do sleep 5; done'", 'self-match', None),
    ('a download', "timeout 600 bash -c 'until [ -f {DL}/report.pdf ]; do sleep 5; done'", 'developer', None),
    # what passes
    ('a bounded canonical wait with a path', '~/.claude/scripts/heavy-job wait {J} --timeout 600 2>&1 | tail -40', None, None),
    ('a cloud wait of six hours into tail', 'cloud-tests wait {R} --timeout 21600 | tail -5', None, None),
    ('a detached job and a bounded wait', 'heavy-job run --detach --kind test -- make test; heavy-job wait {J} --timeout 3600', None, None),
    ('a development server in the background', 'npm run dev > dev.log 2>&1 &', None, None),
    ('a follow behind timeout', "timeout 600 bash -c 'tail -f x.log' | grep ERR", None, None),
    ('the supervisor watcher', '~/.claude/scripts/supervisor-lock wait --owner local_x --timeout 21600', None, None),
    ('the closing watcher', '~/.claude/scripts/supervisor-lock wait-closer --owner local_x', None, None),
    ('a short sleep and a report', 'make build; sleep 30; tail -5 dev.log', None, None),
    ('the shell waits for its own jobs', 'npm run build & npm run lint & wait', None, None),
    ('the shell waits for a pid it keeps', 'make a & PID=$!; wait $PID', None, None),
    ('the shell waits for a server', 'npm run dev & wait $!', None, None),
]


class ProposalTest(GateBase):
    """Review point 3 (B3): the proposal is the same command with its limit in its place, and every proposal is a
    command that this gate lets pass and `bash -n` accepts."""

    def forms(self):
        out = []
        for label, command, rule, keeps in FORMS:
            fill = lambda text: text.format(J=JOB, R=RUN, DL=self.downloads)
            out.append((label, fill(command), rule, None if keeps is None else [fill(k) for k in keeps]))
        return out

    def test_every_form_has_the_decision_and_a_proposal_that_passes(self):
        forms = self.forms()
        results = self.check([command for _l, command, _r, _k in forms])
        for (label, command, rule, keeps), got in zip(forms, results):
            with self.subTest(label=label, command=command):
                if rule is None:
                    self.assertIsNone(got)
                    continue
                self.assertIsNotNone(got)
                self.assertEqual(got['rule'], rule, got)
                proposal = got['proposal']
                if keeps is None:
                    self.assertIsNone(proposal)
                    # the text says how to go on: no ready command, or (a wait for the developer) the question
                    self.assertTrue('No hay una orden lista' in got['reason'] or 'ask-queue add' in got['reason'])
                    continue
                self.assertIsNotNone(proposal, got['reason'])
                self.assertIn(proposal, got['reason'])
                for part in keeps:
                    self.assertIn(part, proposal)
                self.assertNotEqual(proposal, command)
                self.assertEqual(self.check([proposal])[0], None, proposal)
                self.assertEqual(subprocess.run(['bash', '-n', '-c', proposal], capture_output=True).returncode, 0, proposal)

    def test_the_proposal_of_a_denial_is_never_denied_again_with_the_same_text(self):
        # B3 of the review: `heavy-job wait X; echo fin` used to propose `…; echo fin --timeout 3600`, which was denied
        # with the same proposal (a loop of denials)
        first = self.check([f'heavy-job wait {JOB}; echo fin'])[0]
        self.assertEqual(first['proposal'], f'heavy-job wait --timeout 3600 {JOB}; echo fin')
        self.assertNotIn('echo fin --timeout', first['proposal'])
        second = self.check([f'cloud-tests wait {RUN} --timeout 36000 | tail -5'])[0]
        self.assertEqual(second['proposal'], f'cloud-tests wait {RUN} --timeout 3600 | tail -5')

    def test_a_stage_that_has_no_safe_wrapping_runs_the_whole_command_behind_timeout(self):
        got = self.check(['X=/tmp/f; until [ -s $X ]; do sleep 1; done'])[0]
        self.assertEqual(got['proposal'], "timeout 3600 bash -c 'X=/tmp/f; until [ -s $X ]; do sleep 1; done'")

    def test_a_command_that_builds_is_never_wrapped_in_timeout(self):
        # review C-d: a `timeout` over a whole command that also builds would kill the build after an hour
        for command in ('make build & until ! kill -0 $! 2>/dev/null; do sleep 1; done',
                        "bash -c 'make build; until [ -f x ]; do sleep 1; done'"):
            with self.subTest(command=command):
                got = self.check([command])[0]
                self.assertEqual(got['rule'], 'unbounded')
                self.assertIsNone(got['proposal'])
                self.assertIn('No hay una orden lista', got['reason'])
                self.assertNotIn('timeout 3600 bash -c', got['reason'])
        # the wait stage alone is bounded, the build stays as it was
        got = self.check(['make a & wait; until [ -f x ]; do sleep 1; done'])[0]
        self.assertTrue(got['proposal'].startswith('make a & wait; timeout 3600 '), got['proposal'])

    def test_the_hook_gives_the_proposal_to_the_session(self):
        reason = self.assert_denied(self.background(f'heavy-job wait {JOB} 2>&1 | tail -40'))
        self.assertIn(f'heavy-job wait --timeout 3600 {JOB} 2>&1 | tail -40', reason)

    def test_when_no_proposal_is_safe_the_text_says_so_and_proposes_no_broken_command(self):
        reason = self.assert_denied(self.background("timeout 600 bash -c 'while pgrep -f \"make smoke\"; do sleep 5; done'"))
        self.assertIn('No hay una orden lista', reason)
        self.assertNotIn('Orden propuesta', reason)


class RefusedAtLaunchTest(GateBase):
    def test_self_matching_pgrep(self):
        reason = self.assert_denied(self.background("timeout 600 bash -c 'while pgrep -f \"make smoke\"; do sleep 5; done'"))
        self.assertIn('kill -0', reason)

    def test_waiting_for_a_process_to_appear_is_not_called_endless(self):
        # `until pgrep -f X` ends at once (it finds its own shell): the reason says so instead of «nunca»
        reason = self.assert_denied(self.background("timeout 600 bash -c 'until pgrep -f \"make smoke\"; do sleep 5; done'"))
        self.assertIn('al instante', reason)
        self.assertNotIn('no acabaría nunca', reason)

    def test_self_matching_pkill(self):
        for command in ("timeout 600 bash -c 'while pkill -0 -f \"make smoke\"; do sleep 5; done'",
                        "timeout 600 bash -c 'until ! pkill -0 -f make; do sleep 5; done'"):
            with self.subTest(command=command):
                reason = self.assert_denied(self.background(command))
                self.assertIn('pkill -f', reason)

    def test_a_pkill_without_f_matches_names_only_and_passes(self):
        self.assert_allowed(self.background("timeout 600 bash -c 'while pkill -0 smoke; do sleep 5; done'"))

    def test_a_pgrep_that_cannot_match_itself_passes(self):
        self.assert_allowed(self.background("timeout 600 bash -c 'while pgrep -f \"[m]ake smoke\"; do sleep 5; done'"))

    def test_hand_made_poll_of_a_detached_job(self):
        command = ("timeout 600 bash -c 'until [ -f ~/.local/state/heavy-job/detached/%s/exit.json ]; do sleep 30; done'"
                   % JOB)
        reason = self.assert_denied(self.background(command))
        self.assertIn(f'heavy-job wait {JOB} --timeout', reason)

    def test_hand_made_poll_of_a_cloud_run(self):
        command = "timeout 600 bash -c 'until grep -q done runs/%s.json; do sleep 30; done'" % RUN
        reason = self.assert_denied(self.background(command))
        self.assertIn(f'cloud-tests wait {RUN} --timeout', reason)

    def test_waiting_for_a_download(self):
        command = "timeout 600 bash -c 'until [ -f %s/report.pdf ]; do sleep 5; done'" % self.downloads
        reason = self.assert_denied(self.background(command))
        self.assertIn('ask-queue add', reason)
        self.assertIn('solo cabe en primer plano', reason)      # review m2: a download of this session fits only there

    def test_waiting_for_a_file_of_the_project_passes(self):
        self.assert_allowed(self.background("timeout 600 bash -c 'until [ -f %s/out.log ]; do sleep 5; done'" % self.tmp))

    def test_every_deny_is_logged(self):
        self.background(UNTIL, session_id='sess-77')
        line = self.log('decisions.log')
        self.assertIn('sess-77', line)
        self.assertIn('rule=unbounded', line)
        self.assertIn('until grep', line)
        self.background("timeout 600 bash -c 'until [ -f %s/x ]; do sleep 5; done'" % self.downloads, session_id='sess-78')
        self.assertIn('rule=developer', self.log('decisions.log'))


class FailOpenTest(GateBase):
    def test_unparseable_input(self):
        r = self.run_hook('{not json')
        self.assert_allowed(r)

    def test_input_of_another_shape(self):
        self.assert_allowed(self.run_hook([1, 2]))
        self.assert_allowed(self.run_hook({'tool_name': 'Bash', 'tool_input': 'x'}))
        self.assert_allowed(self.run_hook({'tool_name': 'Bash', 'tool_input': {'cmd': UNTIL, 'run_in_background': True}}))

    def test_turned_off(self):
        self.set_config(wait_gate_enabled=False)
        self.assert_allowed(self.background(UNTIL))
        self.assertEqual(self.log('decisions.log'), '')

    def test_a_corrupt_config_still_denies(self):
        with open(os.path.join(self.config, 'supervision.json'), 'w') as handle:
            handle.write('{not json')
        self.assert_denied(self.background(UNTIL))

    def test_a_wrong_value_falls_back_to_the_default(self):
        self.set_config(wait_max_bound_min='long')
        reason = self.assert_denied(self.background("timeout 28800 bash -c '%s'" % UNTIL))
        self.assertIn('2 h', reason.replace('2h', '2 h'))
        r = self.background("timeout 7200 bash -c '%s'" % UNTIL)
        self.assert_allowed(r)
        self.assertIn('wait_max_bound_min', r.stderr)

    def test_a_broken_library_goes_ahead_and_is_logged(self):
        broken = os.path.join(self.tmp, 'brokenlib')
        os.makedirs(broken)
        with open(os.path.join(broken, '__init__.py'), 'w') as handle:
            handle.write('raise RuntimeError("boom")\n')
        self.extra = {'WAIT_GATE_LIB': broken}
        self.assert_allowed(self.background(UNTIL))
        self.assertIn('boom', self.log('errors.log'))

    def test_a_missing_library_goes_ahead(self):
        self.extra = {'WAIT_GATE_LIB': os.path.join(self.tmp, 'nowhere')}
        self.assert_allowed(self.background(UNTIL))
        self.assertTrue(self.log('errors.log'))

    def test_a_call_that_is_not_judged_never_loads_the_library(self):
        self.extra = {'WAIT_GATE_LIB': os.path.join(self.tmp, 'nowhere')}
        self.assert_allowed(self.run_hook({'tool_name': 'Bash', 'tool_input': {'command': UNTIL}}))
        self.assertEqual(self.log('errors.log'), '')


class AdviceTextTest(unittest.TestCase):
    """What the toolkit tells a session to type must not be something its own gate denies."""

    def test_the_detach_output_and_the_rule_suggest_a_bounded_wait(self):
        source = (REPO_ROOT / 'global/scripts/heavy-job').read_text()
        line = next(l for l in source.splitlines() if 'Resultado: heavy-job wait' in l)
        self.assertIn('--timeout', line)
        rule = (REPO_ROOT / 'global/rules/trabajos-pesados.md').read_text()
        mentions = [l for l in rule.splitlines() if 'heavy-job wait <id>' in l]
        self.assertTrue(mentions)
        for l in mentions:
            self.assertIn('--timeout', l)


if __name__ == '__main__':
    unittest.main()
