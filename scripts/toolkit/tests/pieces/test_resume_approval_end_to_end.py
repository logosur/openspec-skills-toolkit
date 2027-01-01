"""End to end of the resume approval, with nothing stood in for the pieces under test (change resume-cost-approval, 8.x).

Run:  python3 -m unittest scripts.toolkit.tests.pieces.test_resume_approval_end_to_end -v   (from the repository root)
      RESUME_APPROVAL_E2E_TRACE=1 ... prints each step with the real output of the commands it ran.

What is real: the `resume-approval` command (ledger, estimate, batch, answer), the repository's own `ask-queue`, and the
sender gate (`cross-project-message-gate`) run as the hook the app runs, in a subprocess, asking the real ledger through
the real client. What is synthetic and throwaway: the HOME, the CLI registry, the usage-watch records and prices, the
transcripts and the app records. No real session is read, asked or woken and no message leaves the temp directory.
"""
import json
import os
import subprocess
import sys

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces.test_resume_approval import HOUR, NOW, SCRIPT, iso
from scripts.toolkit.tests.pieces.test_resume_approval_batch import ASK_QUEUE, BatchHarness

HOOK = str(REPO_ROOT / 'global' / 'hooks' / 'cross-project-message-gate')
SEND_TOOL = 'mcp__ccd_session_mgmt__send_message'
SENDER = 'cccccccc-1111-4111-8111-111111111111'
TRACE = bool(os.environ.get('RESUME_APPROVAL_E2E_TRACE'))
OPUS = 'claude-opus-5-5'


class RealPieces(BatchHarness):
    """The world of these tests, without any test: other files run theirs in it."""

    def setUp(self):
        super().setUp()
        self.gate_state = os.path.join(self.tmp, 'gate-state')
        os.makedirs(self.gate_state)
        with open(os.path.join(self.dirs['config'], 'supervision.json'), 'w') as fh:
            json.dump({'message_exceptions': []}, fh)
        self.keep_gate = {k: os.environ.get(k) for k in (
            'CROSS_PROJECT_GATE_STATE', 'CROSS_PROJECT_GATE_REGISTRY', 'CROSS_PROJECT_GATE_APP_SESSIONS',
            'SUPERVISOR_RESUME_APPROVAL')}
        os.environ['CROSS_PROJECT_GATE_STATE'] = self.gate_state
        os.environ['CROSS_PROJECT_GATE_REGISTRY'] = self.dirs['sessions']
        os.environ['CROSS_PROJECT_GATE_APP_SESSIONS'] = self.dirs['app']
        os.environ['SUPERVISOR_RESUME_APPROVAL'] = SCRIPT   # the real command, not a stand-in
        self.addCleanup(self.restore_gate)
        self.questions_session('local_questions', 'proj-e2e')

    def restore_gate(self):
        for key, value in self.keep_gate.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value

    # -- the real pieces -----------------------------------------------------------------------------------------

    def trace(self, step, text=''):
        if TRACE:
            print(f'\n--- {step}\n{text.rstrip()}', file=sys.stderr)

    def send(self, target, text='sigue donde lo dejaste', step=None):
        """The sender gate as the app runs it: the hook with the tool call on its stdin. None when it lets it through."""
        payload = {'tool_name': SEND_TOOL, 'session_id': SENDER, 'cwd': self.project('proj-e2e'),
                   'permission_mode': 'bypassPermissions', 'tool_input': {'session_id': target, 'message': text}}
        out = subprocess.run([sys.executable, HOOK], input=json.dumps(payload), capture_output=True, text=True,
                             env=dict(os.environ), timeout=120)
        self.assertEqual(0, out.returncode, out.stderr)
        answer = json.loads(out.stdout)['hookSpecificOutput'] if out.stdout.strip() else None
        if step:
            self.trace(step, 'gate: allowed (empty answer)' if answer is None else
                       f"gate: {answer['permissionDecision']}: {answer['permissionDecisionReason']}")
        return answer

    def cli(self, *argv, step=None):
        proc = self.run_cli(*argv)
        self.assertEqual(0, proc.returncode, proc.stderr)
        if step:
            self.trace(step, f'$ resume-approval {" ".join(argv)}\n{proc.stdout}')
        return proc.stdout

    def gate_log(self):
        try:
            with open(os.path.join(self.gate_state, 'decisions.log')) as fh:
                return fh.read()
        except OSError:
            return ''

    def queue(self):
        return self.queue_items('proj-e2e')

    def limit_cut(self, cli, ctx, idle_s, model=OPUS):
        """A session whose process is alive and whose last turn ended on the usage limit, `idle_s` seconds ago."""
        cwd = self.project('proj-e2e')
        at = NOW - idle_s
        self.registry(cli, cwd=cwd)
        self.calls_file([self.call(cli, at, ctx=ctx, model=model)])
        self.transcript(cli, [{'type': 'assistant', 'isApiErrorMessage': True, 'error': 'rate_limit',
                               'timestamp': iso(at), 'message': {'model': model, 'usage': {}}}], cwd=cwd, mtime=at)
        return f'local_{cli}'


class EndToEnd(RealPieces):

    # -- the cycle of an expensive resume -----------------------------------------------------------------------------

    def test_an_expensive_resume_waits_is_answered_goes_out_once_and_is_refused_again(self):
        cwd = self.project('proj-e2e')
        target = self.seed_stopped('cli-big', 300000, model=OPUS, cwd=cwd)   # idle for three hours, process alive

        refused = self.send(target, step='1. a message that would wake an expensive stopped session')
        self.assertEqual('deny', refused['permissionDecision'])
        self.assertIn('300.000 tokens', refused['permissionDecisionReason'])
        self.assertIn('está esperando su decisión en', refused['permissionDecisionReason'])
        self.assertIn('deny-resume-approval', self.gate_log())

        (item,) = self.queue()   # the batch is in the project's real ask-queue, presentable at once
        self.assertIs(item['resume'], True)
        self.assertEqual('open', item['status'])
        self.assertEqual('No reanudar', item['default'])
        self.trace('2. the batch in ask-queue', f"{item['id']} resume={item['resume']} key={item['key']} "
                   f"default={item['default']!r}\n{item['question']}")
        listing = self.cli('list', step='   resume-approval list')
        self.assertIn(target, listing)

        self.assertIsNotNone(self.send(target), 'nothing resumes before his answer')

        answered = self.cli('answer', item['id'], '--approve', target, step='3. his answer, recorded')
        self.assertIn('approved 1', answered)
        approved = json.loads(self.cli('approved', '--json', step='   approvals nobody used yet'))
        self.assertEqual([target], [row['target'] for row in approved['approved']])
        self.assertEqual('answered', self.queue()[0]['status'])

        self.assertIsNone(self.send(target, step='4. the same message after his yes'), 'the approval lets it out')
        self.assertIn('allow-resume-granted', self.gate_log())
        self.assertEqual([], json.loads(self.cli('approved', '--json'))['approved'], 'and is used up')

        again = self.send(target, step='5. a second message right after')
        self.assertIsNotNone(again, 'an approval is spent once')
        self.assertEqual('deny', again['permissionDecision'])
        self.trace('   decision log', self.cli('log', '--last', '10'))

    def test_a_cheap_resume_goes_out_without_asking_anyone(self):
        cwd = self.project('proj-e2e')
        target = self.seed_stopped('cli-small', 130000, model='claude-sonnet-5-5', cwd=cwd)
        self.assertIsNone(self.send(target, step='a message that would wake a cheap stopped session'))
        self.assertIn('allow-resume-granted', self.gate_log())
        self.assertEqual([], self.queue(), 'no batch was opened')
        self.assertIn('nothing waits', self.cli('list', step='   resume-approval list'))
        shown = self.cli('log', '--last', '5', step='   what went out without him')
        self.assertIn('below threshold', shown)
        # and it goes out again: nothing was spent or left pending
        self.assertIsNone(self.send(target))

    # -- the stops that leave a live process ----------------------------------------------------------------------------

    def test_a_session_stopped_by_inactivity_with_a_live_process_is_judged_by_its_cost(self):
        cwd = self.project('proj-e2e')
        big = self.seed_stopped('cli-idle-big', 280000, model=OPUS, cwd=cwd)
        small = self.seed_stopped('cli-idle-small', 120000, model='claude-sonnet-5-5', cwd=cwd)
        self.assertEqual('deny', self.send(big, step='idle, expensive')['permissionDecision'])
        self.assertIsNone(self.send(small, step='idle, cheap'))
        info = json.loads(self.cli('estimate', '--json', '--session', big))
        self.assertEqual('cold', info['sessions'][0]['cache'])   # it idled past the cache's hour: a cold write

    def test_a_session_cut_by_the_limit_with_a_live_process_waits_when_it_is_expensive(self):
        cold = self.limit_cut('cli-cut-cold', 300000, idle_s=3 * HOUR)
        refused = self.send(cold, step='cut by the limit three hours ago, expensive')
        self.assertEqual('deny', refused['permissionDecision'])
        self.assertIn('300.000 tokens', refused['permissionDecisionReason'])

        warm = self.limit_cut('cli-cut-warm', 300000, idle_s=10 * 60)
        self.assertIsNone(self.send(warm, step='cut by the limit ten minutes ago: its cache is still warm'),
                          'a cache read of the same context is cheap and goes out')
        shown = self.cli('log', '--last', '5')
        self.assertIn('below threshold', shown)

        approvals = self.cli('list')
        self.assertIn(cold, approvals)
        self.assertNotIn(warm, approvals)
