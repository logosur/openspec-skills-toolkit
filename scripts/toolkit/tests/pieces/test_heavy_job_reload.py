"""A waiter of heavy-job loads the program again when another version or another configuration is installed (LR26). Real
processes over a copy of the program in a temporary folder, which the tests replace while a job waits."""
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import unittest
from unittest import mock

from scripts.toolkit.tests.pieces._tied import tied_popen
from scripts.toolkit.tests.pieces.test_heavy_job_io import SCRIPT, IoCase
from scripts.toolkit.tests.pieces.test_heavy_job_quiet_slots import HJ

AGAIN = 'lo vuelvo a cargar sin perder mi puesto'
PROBE = 'import os, sys; print("id", os.environ["HEAVY_JOB_ID"], "left", os.environ.get("HEAVY_JOB_RESUME"), "own", os.environ.get("OWN"))'
# like `systemd-run --user`: it only asks for the command after the options. Who starts it, as the user manager does, is the
# test: it is no child of the job that asked and does not have its environment
ASK_TO_START = """#!/bin/sh
while [ "${1#--}" != "$1" ]; do shift; done
printf '%s\\n' "$@" > "$0.now" && mv "$0.now" "$0.asked"
"""
# every Python of the test loads it: it says when a waiter has finished trying a program, also one that does not load
NOTICE = """import atexit, sys
if '_resume-check' in sys.orig_argv:
    atexit.register(lambda: open({!r}, 'a').write('tried\\n'))
"""
START = '    take_resumed()\n'
SLOW_START = '    os.environ.get(RESUME_ENV) and time.sleep(1.5)\n' + START


class ReloadTest(IoCase):
    def setUp(self):
        super().setUp()
        self.bin = os.path.join(self.tmp, 'bin')
        os.makedirs(self.bin)
        shutil.copy(SCRIPT, self.bin)
        shutil.copytree(os.path.join(os.path.dirname(SCRIPT), 'lib'), os.path.join(self.bin, 'lib'),
                        ignore=shutil.ignore_patterns('__pycache__'))
        self.program = os.path.join(self.bin, 'heavy-job')
        self.gate = os.path.join(self.tmp, 'go')
        self.env['HEAVY_JOB_DETACH_LAUNCHER'] = 'setsid'
        self.trials = os.path.join(self.tmp, 'trials')
        with open(os.path.join(self.bin, 'sitecustomize.py'), 'w') as handle:
            handle.write(NOTICE.format(self.trials))
        self.env['PYTHONPATH'] = os.pathsep.join(filter(None, [self.bin, self.env.get('PYTHONPATH')]))

    def start(self, *args, env=None, cwd=None):
        proc = tied_popen([sys.executable, self.program, *args], env=env or self.env, cwd=cwd or self.work, text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.procs.append(proc)
        return proc

    def busy(self):
        """A job that holds the only slot until `free()`."""
        job = self.start('run', '--label', 'busy', '--', 'sh', '-c', f'while [ ! -e {self.gate} ]; do sleep 0.05; done')
        self.wait_for(lambda: os.path.exists(os.path.join(self.state, 'slot-0.json')), 'the busy job')
        return job

    def free(self):
        open(self.gate, 'w').close()

    def queued(self, *args, **kwargs):
        before = set(self.tickets())
        proc = self.start(*args, **kwargs)
        pid = self.wait_for(lambda: set(self.tickets()) - before, 'the ticket').pop()
        self.wait_for(lambda: 'reason' in self.tickets()[pid], 'its first look, which completes the ticket')
        return proc, pid

    def tried(self):
        """Wait until a waiter has tried the program of now, and a little more: what it decided is done."""
        self.wait_for(lambda: os.path.exists(self.trials), 'the trial')
        os.unlink(self.trials)
        time.sleep(0.7)

    def runner(self):
        """The pid of the only waiter, a runner without a parent here: the test stops it."""
        pid = self.wait_for(self.tickets, 'the ticket').popitem()[0]
        self.addCleanup(lambda: os.path.exists(f'/proc/{pid}') and os.kill(pid, signal.SIGKILL))
        return pid

    def detached(self, *args, **kwargs):
        """(job id, pid of its runner) of a detached job that waits."""
        job = self.start('run', '--detach', *args, **kwargs).communicate(timeout=30)[0].split()[0]
        return job, self.runner()

    def ended(self, job):
        """(exit code, what it printed) that `wait` gives for a detached job."""
        proc = self.start('wait', job, '--timeout', '30')
        out, said = proc.communicate(timeout=40)
        return proc.returncode, out + said

    def ticket(self, pid):
        """(name, content) of the ticket of that waiter."""
        folder = os.path.join(self.state, 'queue')
        name = next(name for name in os.listdir(folder) if name.endswith(f'-{pid}.ticket'))
        return name, self.tickets()[pid]

    def install(self, old="adelante.", new='adelante con la nueva.'):
        """Another version of the program, as the installer leaves it: a new file with the name of the old one."""
        with open(self.program) as handle:
            text = handle.read()
        self.assertIn(old, text)
        with open(self.program + '.new', 'w') as handle:
            handle.write(text.replace(old, new))
        os.replace(self.program + '.new', self.program)

    def events(self, name):
        with open(self.history) as handle:
            return [item for item in map(json.loads, handle) if item.get('event') == name]

    def resumed(self, pid):
        """True once that process runs the program for the second time: what it got then is in its first environment."""
        with open(f'/proc/{pid}/environ', 'rb') as handle:
            return b'HEAVY_JOB_RESUME=' in handle.read()

    def test_a_waiter_goes_on_with_the_new_version_and_keeps_its_place(self):
        self.busy()
        first, pid = self.queued('run', '--label', 'first', '--', sys.executable, '-c', PROBE)
        behind, last = self.queued('run', '--label', 'behind', '--', 'true')
        before = self.ticket(pid)
        self.install()
        self.wait_for(lambda: self.resumed(pid) and self.resumed(last), 'the two waiters to load it')
        after = self.ticket(pid)
        self.assertEqual(after[0], before[0])
        self.assertEqual([after[1][key] for key in ('job', 'queued', 'key', 'label')],
                         [before[1][key] for key in ('job', 'queued', 'key', 'label')])
        self.free()
        out, said = first.communicate(timeout=30)
        self.assertEqual(first.returncode, 0, said)
        self.assertEqual(out.split(), ['id', before[1]['job'], 'left', 'None', 'own', 'None'])
        self.assertIn(AGAIN, said)
        self.assertIn('adelante con la nueva.', said)
        behind.communicate(timeout=30)
        labels = [item.get('label') for item in self.events('queued')]
        self.assertEqual(sorted(labels), ['behind', 'busy', 'first'], 'nobody was queued twice')
        self.assertEqual([item['job'] for item in self.events('admitted')][1], before[1]['job'], 'the first one enters first')
        self.assertEqual(self.events('cancelled'), [])

    def test_a_detached_job_keeps_its_environment_and_its_id(self):
        self.busy()
        job, pid = self.detached('--', sys.executable, '-c', PROBE, env=dict(self.env, OWN='mine'))
        self.install()
        self.wait_for(lambda: self.resumed(pid), 'the runner to load it')
        self.free()
        code, text = self.ended(job)
        self.assertEqual(code, 0, text)
        self.assertIn(f'id {job} left None own mine', text)
        self.assertIn('adelante con la nueva.', text)

    def test_a_hold_goes_on_too(self):
        self.busy()
        proc, pid = self.queued('hold', '--', sys.executable, '-c', PROBE)
        job = self.ticket(pid)[1]['job']
        self.install()
        self.wait_for(lambda: self.resumed(pid), 'the waiter to load it')
        self.free()
        out, said = proc.communicate(timeout=30)
        self.assertEqual((proc.returncode, out.split()), (0, ['id', job, 'left', 'None', 'own', 'None']), said)

    def test_a_version_that_cannot_go_on_is_not_taken(self):
        for name, change in (('broken', ('def main(argv=None):', 'def main(argv=None:')),
                             ('without an option of this job', ("'--need-memory'", "'--need-of-memory'")),
                             ('of before', ("RESUME_CHECK = '_resume-check'", "RESUME_CHECK = '_no-such-check'")),
                             ('of another agreement', ("RESUME_VERSION = '1'", "RESUME_VERSION = '2'"))):
            with self.subTest(name):
                shutil.copy(SCRIPT, self.program)
                if os.path.exists(self.gate):
                    os.unlink(self.gate)
                busy = self.busy()
                proc, pid = self.queued('run', '--need-memory', '0', '--', 'echo', 'done')
                before = self.ticket(pid)
                self.install(*change)
                self.tried()
                self.assertEqual(self.ticket(pid), before)
                self.assertFalse(self.resumed(pid))
                self.free()
                out, said = proc.communicate(timeout=30)
                self.assertEqual((proc.returncode, out), (0, 'done\n'), said)
                self.assertNotIn(AGAIN, said)
                busy.communicate(timeout=30)

    def test_a_new_configuration_counts_for_who_waits(self):
        """A job of weight 2 with one slot free: after how long it enters with that one is read when it arrives."""
        self.env['HEAVY_JOB_SLOTS'] = '2'
        self.config_piece(reserve_after_min=0.001, pass_after_min=0, reserved_partial_after_min=600)
        self.busy()
        proc, pid = self.queued('run', '--weight', '2', '--', 'echo', 'done')
        time.sleep(1)
        self.assertEqual(self.ticket(pid)[1].get('reason'), 'slots')
        self.config_piece(reserve_after_min=0.001, pass_after_min=0, reserved_partial_after_min=0.001)
        out, said = proc.communicate(timeout=30)
        self.assertEqual((proc.returncode, out), (0, 'done\n'), said)
        self.assertIn(AGAIN, said)
        self.assertIn('entro con 1 de los 2 huecos', said)

    def test_its_clocks_go_on(self):
        self.busy()
        started = time.monotonic()
        proc, pid = self.queued('run', '--max-wait', '4', '--', 'true')
        time.sleep(1)
        self.install()
        self.wait_for(lambda: self.resumed(pid), 'the waiter to load it')
        said = proc.communicate(timeout=30)[1]
        self.assertEqual(proc.returncode, 75, said)
        self.assertLess(time.monotonic() - started, 7, 'the four seconds do not start again')
        waits = self.events('cancelled')[0]['waits']
        self.assertGreater(sum(waits.values()), 3, waits)

    def test_a_ticket_that_is_gone_is_written_again_with_the_same_arrival(self):
        self.busy()
        proc, pid = self.queued('run', '--', 'true')
        name, _info = self.ticket(pid)
        os.unlink(os.path.join(self.state, 'queue', name))
        self.install()
        self.wait_for(lambda: self.resumed(pid) and self.tickets(), 'the waiter to load it')
        self.assertEqual(self.ticket(pid)[0], name)
        self.free()
        self.assertEqual(proc.wait(timeout=30), 0)

    def test_a_ticket_that_goes_while_it_loads_keeps_what_it_said(self):
        self.busy()
        first, _pid = self.queued('run', '--', 'true')
        first.terminate()
        first.communicate(timeout=30)
        proc, pid = self.queued('run', '--', 'true')       # asked again: it gets its turn back
        before = self.ticket(pid)
        self.assertIn('kept_turn', before[1])
        path = os.path.join(self.state, 'queue', before[0])
        first_file = os.stat(path).st_ino
        os.link(path, os.path.join(self.tmp, 'ticket'))        # so that no other file gets its number
        self.install(START, '    os.environ.get(RESUME_ENV) and os.unlink(json.loads(os.environ[RESUME_ENV])["path"])\n' + START)
        self.wait_for(lambda: os.path.exists(path) and os.stat(path).st_ino != first_file, 'the ticket it writes again')
        after = self.ticket(pid)
        self.assertEqual((after[0], after[1].get('kept_turn')), (before[0], before[1]['kept_turn']))
        self.free()
        self.assertEqual(proc.wait(timeout=30), 0)

    def test_a_detached_waiter_outlives_the_job_that_asked_for_it(self):
        """The end of a job stops what carries its mark: a detached one was asked for by it and is not part of it."""
        fake, asked, end = (os.path.join(self.tmp, name) for name in ('systemd-run', 'asked', 'end'))
        with open(fake, 'w') as handle:
            handle.write(ASK_TO_START)
        os.chmod(fake, 0o755)
        plain = dict(self.env)
        self.env.update(HEAVY_JOB_DETACH_LAUNCHER='systemd', PATH=f'{self.tmp}:{self.env["PATH"]}')
        self.busy()
        inner = f'{sys.executable} {self.program} run --kind test --detach -- echo done'
        outer = self.start('run', '--kind', 'lint', '--', 'sh', '-c', f'{inner} > {asked}; while [ ! -e {end} ]; do sleep 0.05; done')
        self.wait_for(lambda: os.path.exists(fake + '.asked'), 'the request')
        with open(fake + '.asked') as handle:
            self.start(*handle.read().split()[2:], env=plain)
        pid = self.runner()
        self.install()
        self.wait_for(lambda: self.resumed(pid), 'the runner to load it')
        open(end, 'w').close()
        self.assertNotIn('parados', outer.communicate(timeout=30)[1])
        self.assertIn(pid, self.tickets())
        self.free()
        with open(asked) as handle:
            code, text = self.ended(handle.read().split()[0])
        self.assertEqual(code, 0, text)
        self.assertIn('done', text)

    def test_what_let_it_in_is_not_asked_again(self):
        self.config_piece(memory_reserve_pct=15)
        self.busy()
        proc, pid = self.queued('run', '--need-memory', '80', '--', 'true')
        self.config_piece(memory_reserve_pct=25)        # 80 + 25: a job that arrived now would be refused
        self.wait_for(lambda: self.resumed(pid), 'the waiter to load it')
        time.sleep(1)
        self.assertIsNone(proc.poll())
        self.assertEqual(self.ticket(pid)[1]['need'], 80)

    def test_a_version_that_changes_while_it_is_tried_is_not_taken(self):
        """Somebody puts the one of before back between the trial and the load."""
        started = os.path.join(self.tmp, 'started')
        self.busy()
        proc, pid = self.queued('run', '--', 'echo', 'done')
        before = self.ticket(pid)
        self.install('    print(RESUME_VERSION)\n', f'    open({started!r}, "w").close()\n    time.sleep(1.5)\n    print(RESUME_VERSION)\n')
        self.wait_for(lambda: os.path.exists(started), 'the start of the trial')
        self.install("RESUME_CHECK = '_resume-check'", "RESUME_CHECK = '_no-such-check'")
        self.tried()                # the one it began
        self.tried()                # the one that was put back
        self.assertFalse(self.resumed(pid))
        self.assertEqual(self.ticket(pid), before)
        self.free()
        self.assertEqual(proc.communicate(timeout=30)[0], 'done\n')

    def test_a_stop_while_it_loads_is_heard(self):
        self.busy()
        proc, pid = self.queued('run', '--', 'true')
        self.install(START, SLOW_START)
        self.wait_for(lambda: self.resumed(pid), 'the waiter to load it')
        proc.terminate()
        said = proc.communicate(timeout=30)[1]
        self.assertEqual(proc.returncode, 128 + signal.SIGTERM, said)
        self.assertEqual([item['reason'] for item in self.events('cancelled')], ['signal'])

    def test_a_detached_job_stopped_while_it_loads_leaves_its_code(self):
        self.busy()
        job, pid = self.detached('--', 'true')
        self.install(START, SLOW_START)
        self.wait_for(lambda: self.resumed(pid), 'the runner to load it')
        os.kill(pid, signal.SIGTERM)
        code, text = self.ended(job)
        self.assertEqual(code, 128 + signal.SIGTERM, text)

    def test_its_command_hears_the_signals(self):
        """What was held back while the program loaded is not held back for the command."""
        mask = 'import signal; print(sorted(signal.pthread_sigmask(signal.SIG_BLOCK, [])))'
        for command in ('run', 'hold'):
            with self.subTest(command):
                if os.path.exists(self.gate):
                    os.unlink(self.gate)
                busy = self.busy()
                proc, pid = self.queued(command, '--', sys.executable, '-c', mask)
                self.install(*(('adelante.', 'adelante con la nueva.') if command == 'run' else ('con la nueva.', 'con otra.')))
                self.wait_for(lambda: self.resumed(pid), 'the waiter to load it')
                self.free()
                self.assertEqual(proc.communicate(timeout=30)[0], '[]\n')
                busy.communicate(timeout=30)

    def test_a_folder_with_another_name(self):
        folder = os.path.join(self.work, 'here')
        os.makedirs(folder)
        self.busy()
        job, pid = self.detached('--', 'pwd', '-P', cwd=folder)
        os.rename(folder, folder + '-now')
        self.install()
        self.wait_for(lambda: self.resumed(pid), 'the runner to load it')
        self.free()
        code, text = self.ended(job)
        self.assertEqual(code, 0, text)
        self.assertIn('here-now', text)


class RunnerAliveTest(unittest.TestCase):
    JOB = '20270101-000000-abc123'

    def alive(self, *looks):
        with mock.patch.object(HJ, '_argv_of', side_effect=looks) as look:
            return HJ.runner_alive(self.JOB, os.getpid()), look.call_count

    def test_a_process_that_loads_a_program_has_no_command_for_a_moment(self):
        mine, other = ['python3', 'heavy-job', '_detached', self.JOB], ['python3', 'other']
        self.assertEqual(self.alive(mine), (True, 1))
        self.assertEqual(self.alive(None, mine), (True, 2))
        self.assertEqual(self.alive(None, None), (False, 2))
        self.assertEqual(self.alive(other), (False, 1), 'another process with that pid')


if __name__ == '__main__':
    unittest.main()
