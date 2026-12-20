"""Tests for `heavy-job oom-avoid` and its hooks in `run`, `hold` and `sample` (systemd-oomd preference of the app,
off by default, runtime only).

Everything is synthetic except `RealScopeTest`: `systemctl` and `systemd-run` are fake scripts that record their
arguments, the user's service cgroup is a fake tree with an app scope and the desktop shell's service, and the cgroup
attributes live in plain files (`HEAVY_JOB_XATTR_FAKE_DIR`). The real `set-property` is never called on them and no real
unit is touched. `RealScopeTest` creates ONE throwaway scope of its own, puts the preference on it with the real
systemctl, reads the real attribute from its cgroup and stops it by its exact name; it skips itself where there is no
user manager or no attribute support (the cloud).
"""
import errno
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest

# The safety defaults of the suite (scripts/toolkit/tests/__init__.py: no real systemd scope or unit, no read of the
# machine's pressure, no change to a real oomd preference) also apply when this file runs as a loose script.
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), *['..'] * 4)))
import scripts.toolkit.tests  # noqa: E402,F401
from scripts.toolkit.paths import REPO_ROOT

# the user manager's unit name, written so that it is not read as an e-mail address by the privacy check
USER_MANAGER = 'user' + chr(64) + '1000.service'

SCRIPT = str(REPO_ROOT / 'global/scripts/heavy-job')
APP = 'app-com.anthropic.Claude-4242.scope'
SHELL = '@'.join(('org.gnome.Shell', 'x11.service'))   # built here: the repo's privacy check reads `a@b.c` as an e-mail

FAKE_SYSTEMCTL = r'''#!/bin/sh
printf '%s\n' "$*" >> "$FAKE_SYSTEMCTL_LOG"
case "$*" in *" show "*) echo "${FAKE_PREF:-none}" ;; esac
exit 0
'''
FAKE_SYSTEMD_RUN = r'''#!/bin/sh
while [ $# -gt 0 ]; do a=$1; shift; [ "$a" = "--" ] && break; done
exec "$@"
'''


class OomCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix='hjoom-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = os.path.join(self.tmp, 'user-service')
        for unit in (f'app.slice/{APP}', f'session.slice/{SHELL}', 'app.slice/other.service'):
            os.makedirs(os.path.join(self.root, unit))
        with open(os.path.join(self.root, 'memory.pressure'), 'w') as handle:
            handle.write('some avg10=0.50 avg60=0 avg300=0 total=1\n')
        self.config = os.path.join(self.tmp, 'config')
        self.runtime = os.path.join(self.tmp, 'runtime')
        os.makedirs(self.config)
        os.makedirs(self.runtime)
        self.log = os.path.join(self.tmp, 'systemctl.log')
        self.xattrs = os.path.join(self.tmp, 'xattrs')
        os.makedirs(self.xattrs)
        self.env = dict(os.environ, HOME=os.path.join(self.tmp, 'home'), CLAUDE_TOOLKIT_CONFIG_DIR=self.config,
                        HEAVY_JOB_DIR=os.path.join(self.tmp, 'state'), HEAVY_JOB_SLOTS='2', HEAVY_JOB_LIGHT_SLOTS='0',
                        HEAVY_JOB_SCAN='0', HEAVY_JOB_POLL='0.1', HEAVY_JOB_REAP_GRACE='1',
                        HEAVY_JOB_SETTLE='0', HEAVY_JOB_MIN_AVAIL_GIB='0',
                        HEAVY_JOB_SCOPE_LAUNCHER='systemd', HEAVY_JOB_SYSTEMD_RUN=self.script('systemd-run', FAKE_SYSTEMD_RUN),
                        HEAVY_JOB_SYSTEMCTL=self.script('systemctl', FAKE_SYSTEMCTL), FAKE_SYSTEMCTL_LOG=self.log,
                        HEAVY_JOB_XATTR_FAKE_DIR=self.xattrs,
                        XDG_RUNTIME_DIR=self.runtime, HEAVY_JOB_CGROUP_ROOT=self.root,
                        HEAVY_JOB_USER_PRESSURE=os.path.join(self.root, 'memory.pressure'),
                        HEAVY_JOB_SAMPLES=os.path.join(self.tmp, 'samples.jsonl'),
                        HEAVY_JOB_PROC_ROOT=os.path.join(self.tmp, 'proc'),
                        PROJECT_PAUSE_BIN=os.path.join(self.tmp, 'none'), CLOUD_TESTS_BIN=os.path.join(self.tmp, 'none'),
                        HEAVY_JOB_INTERVENTIONS_LOG=os.path.join(self.tmp, 'i.log'))
        for key in ('HEAVY_JOB_ID', 'HEAVY_JOB_SLOT', 'HEAVY_JOB_OWNER', 'HEAVY_JOB_STATE'):
            self.env.pop(key, None)

    def script(self, name, text):
        path = os.path.join(self.tmp, name)
        with open(path, 'w') as handle:
            handle.write(text)
        os.chmod(path, 0o755)
        return path

    def hold_slot(self, slot, job_id):
        """Another job that RUNS: its slot lock held by this test and stamped with its id, as `claim_slots` does."""
        state = os.path.join(self.tmp, 'state')
        os.makedirs(state, exist_ok=True)
        handle = os.open(os.path.join(state, f'slot-{slot}.lock'), os.O_RDWR | os.O_CREAT, 0o600)
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        os.write(handle, f'{os.getpid()} {time.time():.3f} {job_id}\n'.encode())
        released = []

        def release():
            if not released:
                released.append(True)
                os.close(handle)
        self.addCleanup(release)
        return release

    def enable(self):
        with open(os.path.join(self.config, 'heavy-job.json'), 'w') as handle:
            json.dump({'oom_avoid': True}, handle)

    def hj(self, *args):
        return subprocess.run([sys.executable, SCRIPT, *args], env=self.env, capture_output=True, text=True,
                              timeout=60, cwd=self.tmp)

    def calls(self):
        try:
            with open(self.log) as handle:
                return [line.strip() for line in handle]
        except OSError:
            return []

    def attr_path(self, unit):
        return os.path.join(self.root, 'app.slice' if unit == APP else 'session.slice', unit)

    def has_attr(self, unit):
        name = hashlib.sha1(f'{self.attr_path(unit)}\0user.oomd_avoid'.encode()).hexdigest()
        return os.path.exists(os.path.join(self.xattrs, name))

    def put_attr(self, unit):
        name = hashlib.sha1(f'{self.attr_path(unit)}\0user.oomd_avoid'.encode()).hexdigest()
        with open(os.path.join(self.xattrs, name), 'wb') as handle:
            handle.write(b'1')

    @staticmethod
    def sets(preference):
        return [f'--user set-property --runtime {unit} ManagedOOMPreference={preference}' for unit in (APP, SHELL)]


class OomAvoidTest(OomCase):
    def test_off_by_default_systemctl_is_never_called(self):
        out = self.hj('run', '--kind', 'tests', '--', 'true')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.hj('sample').returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_apply_while_the_job_runs_and_reset_when_none_is_left(self):
        self.enable()
        out = self.hj('run', '--kind', 'tests', '--', 'true')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.calls(), self.sets('avoid') + self.sets('none'))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'state', 'oom-avoid.json')))

    def test_another_job_that_runs_keeps_it_on(self):
        self.enable()
        os.makedirs(os.path.join(self.root, 'app.slice', 'heavy-job-otherjob.service'))
        self.hold_slot(0, 'otherjob')
        out = self.hj('run', '--kind', 'tests', '--', 'true')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.calls(), self.sets('avoid'))
        self.assertTrue(os.path.exists(os.path.join(self.tmp, 'state', 'oom-avoid.json')))

    def test_detached_units_that_only_wait_for_their_turn_do_not_keep_it_on(self):
        """A queued detached job has a unit and no slot: it holds no memory, so the preference is taken off."""
        self.enable()
        for name in ('heavy-job-20261206-010101-aaaaaa.service', 'heavy-job-20261206-010102-bbbbbb.service'):
            os.makedirs(os.path.join(self.root, 'app.slice', name))
        out = self.hj('run', '--kind', 'tests', '--', 'true')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.calls(), self.sets('avoid') + self.sets('none'))
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'state', 'oom-avoid.json')))

    def test_an_unscoped_job_changes_nothing(self):
        self.enable()
        self.env['HEAVY_JOB_SCOPE_LAUNCHER'] = 'none'
        self.assertEqual(self.hj('run', '--', 'true').returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_hold_applies_and_the_next_sample_resets_once_no_job_is_left(self):
        self.enable()
        out = self.hj('hold', '--kind', 'emulator', '--', 'true')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.calls(), self.sets('avoid'))
        job = os.path.join(self.root, 'app.slice', 'heavy-job-run-still.scope')
        os.makedirs(job)
        release = self.hold_slot(0, 'still')
        self.assertEqual(self.hj('sample').returncode, 0)
        self.assertEqual(self.calls(), self.sets('avoid'), 'a job still runs in its scope')
        release()
        self.assertEqual(self.hj('sample').returncode, 0)
        self.assertEqual(self.calls(), self.sets('avoid') + self.sets('none'))


class OomCommandTest(OomCase):
    def test_status_lists_each_unit_with_its_preference_and_owner_check(self):
        out = self.hj('oom-avoid', 'status')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('oom_avoid desactivado (por defecto)', out.stdout)
        for unit in (APP, SHELL):
            self.assertIn(f'{unit}: propiedad ManagedOOMPreference=none; atributo del cgroup ninguno; efectivo: no', out.stdout)
        self.assertIn('efectivo: no', out.stdout)
        self.assertNotIn('la respeta', out.stdout)
        self.assertNotIn('other.service', out.stdout)
        data = json.loads(self.hj('oom-avoid', 'status', '--json').stdout)
        self.assertEqual([row['unit'] for row in data['units']], [APP, SHELL])
        self.assertFalse(data['enabled'])
        self.assertEqual(data['jobs_running'], [])
        self.assertTrue(all(c.startswith('--user show -p ManagedOOMPreference') for c in self.calls()))

    def test_status_counts_only_the_jobs_that_run(self):
        os.makedirs(os.path.join(self.root, 'app.slice', 'heavy-job-run-live.scope'))
        os.makedirs(os.path.join(self.root, 'app.slice', 'heavy-job-20261206-010101-aaaaaa.service'))
        self.hold_slot(0, 'live')
        data = json.loads(self.hj('oom-avoid', 'status', '--json').stdout)
        self.assertEqual(data['jobs_running'], ['heavy-job-run-live.scope'])
        self.assertEqual(len(data['job_scopes']), 2)
        out = self.hj('oom-avoid', 'status').stdout
        self.assertIn('Trabajos en marcha en su scope ahora: 1 (y 1 unidad(es) esperando turno', out)

    def test_dry_run_prints_the_lines_and_calls_nothing(self):
        out = self.hj('oom-avoid', 'apply', '--dry-run')
        self.assertEqual(out.returncode, 0, out.stderr)
        for line in self.sets('avoid'):
            self.assertIn(line, out.stdout)
        self.assertEqual(self.calls(), [])
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'state', 'oom-avoid.json')))

    def test_apply_and_reset_by_hand(self):
        self.assertEqual(self.hj('oom-avoid', 'apply').returncode, 0)
        self.assertEqual(self.hj('oom-avoid', 'reset').returncode, 0)
        self.assertEqual(self.calls(), self.sets('avoid') + self.sets('none'))

    def test_apply_that_matches_no_unit_fails_and_reset_does_not(self):
        """Nothing was protected: `apply` must not exit 0 as if it had. A `reset` with nothing to reset is fine."""
        shutil.rmtree(os.path.join(self.root, 'app.slice', APP))
        shutil.rmtree(os.path.join(self.root, 'session.slice', SHELL))
        out = self.hj('oom-avoid', 'apply')
        self.assertNotEqual(out.returncode, 0)
        self.assertIn('ninguna unidad coincide', out.stderr)
        self.assertIn('no se ha protegido nada', out.stderr)
        self.assertEqual(self.calls(), [])
        reset = self.hj('oom-avoid', 'reset')
        self.assertEqual(reset.returncode, 0, reset.stderr)
        dry = self.hj('oom-avoid', 'apply', '--dry-run')
        self.assertEqual(dry.returncode, 0, 'a dry run claims nothing, so it has nothing to fail')
        self.assertIn('ninguna unidad coincide', dry.stdout)

    def test_the_help_says_that_the_periodic_pass_undoes_a_hand_apply_when_the_policy_is_off(self):
        out = self.hj('oom-avoid', '--help')
        self.assertEqual(out.returncode, 0, out.stderr)
        flat = ' '.join(out.stdout.split())
        self.assertIn('Con `oom_avoid` apagado, la pasada periódica (`heavy-job sample`) deshace un `apply` hecho a mano', flat)

    def test_with_the_policy_off_the_next_pass_without_jobs_undoes_a_hand_apply(self):
        """What the help says is what happens."""
        self.assertEqual(self.hj('oom-avoid', 'apply').returncode, 0)
        self.assertTrue(self.has_attr(APP))
        self.assertEqual(self.hj('sample').returncode, 0)
        self.assertFalse(self.has_attr(APP) or self.has_attr(SHELL))

    def test_a_failing_systemctl_is_reported(self):
        self.env['HEAVY_JOB_SYSTEMCTL'] = self.script('systemctl', '#!/bin/sh\necho "Failed: fake" >&2\nexit 1\n')
        out = self.hj('oom-avoid', 'apply')
        self.assertEqual(out.returncode, 1)
        self.assertIn('NO es efectivo: systemctl: Failed: fake', out.stderr)


class OomAppCgroupsTest(OomCase):
    """The app's cgroups found by its processes (design D1), against a synthetic process table and cgroup tree."""

    DOCK = 'app-gnome-claude-desktop-5555.scope'
    OLD = 'app-com.anthropic.Claude-1111.scope'
    BINARY = '/usr/lib/claude-desktop/claude-desktop'

    def put(self, path, text):
        path = os.path.join(self.tmp, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as handle:
            handle.write(text)

    def process(self, pid, unit, start):
        self.put(f'proc/{pid}/stat', f'{pid} (claude-desktop) S 1 ' + '0 ' * 17 + f'{start} 0 0\n')
        self.put(f'proc/{pid}/cmdline', self.BINARY + '\0')
        self.put(f'proc/{pid}/cgroup', f'0::/user.slice/user-1000.slice/{USER_MANAGER}/app.slice/{unit}\n')

    def cgroup(self, unit):
        os.makedirs(os.path.join(self.root, 'app.slice', unit), exist_ok=True)
        for name, text in (('memory.current', f'{1 << 30}\n'), ('memory.stat', 'anon 1073741824\nfile 0\n')):
            with open(os.path.join(self.root, 'app.slice', unit, name), 'w') as handle:
                handle.write(text)

    def test_status_warns_about_an_app_process_in_a_cgroup_no_glob_matches(self):
        self.cgroup(self.DOCK)
        self.process(5555, self.DOCK, start=9000)
        out = self.hj('oom-avoid', 'status')
        self.assertEqual(out.returncode, 0, out.stderr)
        warning = next(line for line in out.stdout.splitlines() if 'AVISO' in line)
        self.assertIn(self.DOCK, warning)
        self.assertIn('ningún patrón', warning)
        self.assertIn(f'app: {self.DOCK}: proceso principal de la app', out.stdout)
        data = json.loads(self.hj('oom-avoid', 'status', '--json').stdout)
        self.assertEqual([u['unit'] for u in data['unmatched']], [self.DOCK])

    def test_a_cgroup_a_glob_matches_gets_no_warning(self):
        self.cgroup(APP)
        self.process(4242, APP, start=9000)
        out = self.hj('oom-avoid', 'status')
        self.assertNotIn('AVISO', out.stdout)
        self.assertIn(f'app: {APP}: proceso principal de la app', out.stdout)

    def test_a_leftover_is_named_and_never_protected(self):
        old = self.OLD
        self.cgroup(old)
        self.cgroup(APP)
        self.process(1111, old, start=100)        # an earlier instance: started before the live main process
        self.process(4242, APP, start=9000)
        self.enable()
        out = self.hj('oom-avoid', 'status')
        self.assertIn(f'app: {old}: resto de una instancia anterior', out.stdout)
        self.assertIn('no cuenta como app ni se protege', out.stdout)
        self.hj('oom-avoid', 'apply')
        calls = ' '.join(self.calls())
        self.assertIn(f'ManagedOOMPreference=avoid', calls)
        self.assertNotIn(old, calls)              # the leftover's scope never gets the preference
        self.assertIn(APP, calls)

    def test_without_the_process_table_nothing_changes(self):
        self.cgroup(APP)
        out = self.hj('oom-avoid', 'status')
        self.assertNotIn('AVISO', out.stdout)
        self.assertIn(f'app: {APP}: proceso principal de la app', out.stdout)   # by glob, nothing readable inside


class OomEffectTest(OomCase):
    """The attribute systemd-oomd reads, not only the property, is what `apply` must leave and `status` must report."""

    def test_apply_writes_the_attribute_reads_it_back_and_says_so(self):
        out = self.hj('oom-avoid', 'apply')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertTrue(self.has_attr(APP) and self.has_attr(SHELL))
        self.assertIn(f'{APP}: ManagedOOMPreference=avoid, atributo user.oomd_avoid presente (leído del cgroup)', out.stdout)

    def test_apply_that_cannot_write_the_attribute_does_not_say_applied_and_fails(self):
        open(os.path.join(self.xattrs, 'DENY'), 'w').close()
        out = self.hj('oom-avoid', 'apply')
        self.assertEqual(out.returncode, 1)
        self.assertNotIn('atributo user.oomd_avoid presente', out.stdout)
        for unit in (APP, SHELL):
            self.assertIn(f'oom-avoid avoid en {unit} NO es efectivo: la propiedad quedó puesta pero el atributo del cgroup no se pudo escribir', out.stderr)

    def test_reset_removes_the_attribute_and_checks_it(self):
        self.assertEqual(self.hj('oom-avoid', 'apply').returncode, 0)
        out = self.hj('oom-avoid', 'reset')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertFalse(self.has_attr(APP) or self.has_attr(SHELL))
        self.assertIn('atributo user.oomd_avoid ausente (leído del cgroup)', out.stdout)

    def test_reset_that_cannot_remove_the_attribute_fails_and_keeps_the_marker(self):
        self.assertEqual(self.hj('oom-avoid', 'apply').returncode, 0)
        open(os.path.join(self.xattrs, 'DENY'), 'w').close()
        out = self.hj('oom-avoid', 'reset')
        self.assertEqual(out.returncode, 1)
        self.assertIn('NO es efectivo', out.stderr)
        self.assertTrue(os.path.exists(os.path.join(self.tmp, 'state', 'oom-avoid.json')))

    def test_status_says_not_effective_when_only_the_property_is_set(self):
        """What the real manager does after `set-property` on a live unit: the property reads avoid, the cgroup has no
        attribute. It must not claim oomd respects it."""
        self.env['FAKE_PREF'] = 'avoid'
        out = self.hj('oom-avoid', 'status')
        self.assertIn(f'{APP}: propiedad ManagedOOMPreference=avoid; atributo del cgroup ninguno; efectivo: no, '
                      'la propiedad dice avoid pero el cgroup no tiene el atributo: oomd la ignora', out.stdout)
        data = json.loads(self.hj('oom-avoid', 'status', '--json').stdout)
        self.assertTrue(all(row['effective'] is False for row in data['units']))

    def test_status_says_effective_only_after_reading_the_attribute(self):
        self.env['FAKE_PREF'] = 'avoid'
        self.put_attr(APP)
        data = {row['unit']: row for row in json.loads(self.hj('oom-avoid', 'status', '--json').stdout)['units']}
        self.assertTrue(data[APP]['effective'])
        self.assertEqual(data[APP]['xattrs'], ['user.oomd_avoid'])
        self.assertFalse(data[SHELL]['effective'])
        out = self.hj('oom-avoid', 'status').stdout
        self.assertIn(f'{APP}: propiedad ManagedOOMPreference=avoid; atributo del cgroup user.oomd_avoid; efectivo: sí', out)
        self.assertIn('Comprobado: el atributo del cgroup y su dueño. No comprobado: que systemd-oomd lo respete bajo '
                      'presión de memoria.', out)

    def test_status_json_carries_what_was_and_was_not_checked(self):
        """Third review: the text said what `efectivo: sí` rests on, the JSON that tools read did not."""
        self.env['FAKE_PREF'] = 'avoid'
        self.put_attr(APP)
        scope = json.loads(self.hj('oom-avoid', 'status', '--json').stdout)['scope']
        self.assertEqual(scope, {'checked': 'el atributo del cgroup y su dueño',
                                 'not_checked': 'que systemd-oomd lo respete bajo presión de memoria', 'shown': True})
        text = self.hj('oom-avoid', 'status').stdout
        self.assertIn(f'Comprobado: {scope["checked"]}. No comprobado: {scope["not_checked"]}.', text)

    def test_status_json_says_the_note_is_not_shown_when_nothing_is_effective(self):
        scope = json.loads(self.hj('oom-avoid', 'status', '--json').stdout)['scope']
        self.assertFalse(scope['shown'])
        self.assertTrue(scope['checked'] and scope['not_checked'])

    def test_status_does_not_describe_what_was_checked_when_nothing_is_effective(self):
        self.assertNotIn('Comprobado:', self.hj('oom-avoid', 'status').stdout)

    def test_status_does_not_take_an_unreadable_attribute_for_absent(self):
        """A cgroup whose attribute cannot be read says so; it is not reported as 'no preference'."""
        import importlib.machinery
        import importlib.util
        loader = importlib.machinery.SourceFileLoader('hj_oom_status', SCRIPT)
        spec = importlib.util.spec_from_loader('hj_oom_status', loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)

        def boom(path, name):
            raise OSError(errno.EOPNOTSUPP, 'Operation not supported')
        module.xattr_read = boom
        module.systemctl_bin = lambda: self.env['HEAVY_JOB_SYSTEMCTL']
        row = module.oom_unit_state(APP, self.attr_path(APP), self.root)
        self.assertFalse(row['effective'])
        self.assertIn('no se pudo leer el atributo', row['why'])


class OomModuleTest(OomCase):
    """The functions of the script itself, where a doubled attribute store would hide what the real one does."""

    def module(self):
        import importlib.machinery
        import importlib.util
        loader = importlib.machinery.SourceFileLoader('hj_oom_module', SCRIPT)
        spec = importlib.util.spec_from_loader('hj_oom_module', loader)
        module = importlib.util.module_from_spec(spec)
        loader.exec_module(module)
        module.systemctl_bin = lambda: self.env['HEAVY_JOB_SYSTEMCTL']
        return module

    def test_apply_reads_the_attribute_back_instead_of_trusting_its_own_write(self):
        """A write that returns without error but leaves nothing on the cgroup is not an applied preference."""
        module = self.module()
        module.xattr_write = lambda path, name, value: None
        module.xattr_read = lambda path, name: None
        why = module.oom_apply_unit(APP, self.attr_path(APP), 'avoid')
        self.assertIn('no está en el cgroup', why)

    def test_reset_checks_that_the_attribute_is_gone(self):
        module = self.module()
        module.xattr_remove = lambda path, name: None
        module.xattr_read = lambda path, name: b'1'
        why = module.oom_apply_unit(APP, self.attr_path(APP), 'none')
        self.assertIn('sigue en el cgroup', why)

    def test_only_a_missing_attribute_reads_as_absent(self):
        """`xattr_read` itself (not a replacement of it): ENODATA and ENOENT are 'not there'; anything else (no xattr
        support, no permission) must reach the caller, which reports the cgroup as unreadable."""
        from unittest import mock
        module = self.module()
        env = {key: value for key, value in os.environ.items() if key != 'HEAVY_JOB_XATTR_FAKE_DIR'}
        with mock.patch.dict(os.environ, env, clear=True):
            for code in (errno.ENODATA, errno.ENOENT):
                with mock.patch('os.getxattr', side_effect=OSError(code, 'x')):
                    self.assertIsNone(module.xattr_read('/x', 'user.oomd_avoid'), errno.errorcode[code])
            for code in (errno.EOPNOTSUPP, errno.EACCES, errno.EIO):
                with mock.patch('os.getxattr', side_effect=OSError(code, 'x')):
                    with self.assertRaises(OSError, msg=errno.errorcode[code]):
                        module.xattr_read('/x', 'user.oomd_avoid')
            with mock.patch('os.getxattr', return_value=b'1'):
                self.assertEqual(module.xattr_read('/x', 'user.oomd_avoid'), b'1')


class OomReconcileTest(OomCase):
    """The periodic pass (`sample`) re-checks the attribute while a job runs."""

    def running_job(self):
        os.makedirs(os.path.join(self.root, 'app.slice', 'heavy-job-run-live.scope'))
        self.hold_slot(0, 'live')

    def test_a_scope_without_the_attribute_gets_it_on_the_next_pass(self):
        self.enable()
        self.running_job()
        self.put_attr(APP)
        self.assertEqual(self.hj('sample').returncode, 0)
        self.assertEqual(self.calls(), [f'--user set-property --runtime {SHELL} ManagedOOMPreference=avoid'])
        self.assertTrue(self.has_attr(SHELL))

    def test_nothing_is_called_when_every_unit_carries_the_attribute(self):
        self.enable()
        self.running_job()
        self.put_attr(APP)
        self.put_attr(SHELL)
        self.assertEqual(self.hj('sample').returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_a_failed_reapply_is_reported_on_stderr_of_the_pass(self):
        self.enable()
        self.running_job()
        open(os.path.join(self.xattrs, 'DENY'), 'w').close()
        out = self.hj('sample')
        self.assertEqual(out.returncode, 0)
        self.assertIn('NO es efectivo', out.stderr)

    def test_switching_on_while_a_job_runs_leaves_nothing_on_once_it_ends(self):
        """`oom_avoid` is off when the hold starts and on later: the pass applies avoid without any wrapper having
        marked it, and must mark it, or nobody takes it off when the hold ends."""
        os.makedirs(os.path.join(self.root, 'app.slice', 'heavy-job-run-live.scope'))
        release = self.hold_slot(0, 'live')
        self.enable()
        self.assertEqual(self.hj('sample').returncode, 0)
        self.assertTrue(self.has_attr(APP) and self.has_attr(SHELL))
        self.assertTrue(os.path.exists(os.path.join(self.tmp, 'state', 'oom-avoid.json')), 'the pass must leave the mark')
        release()
        self.assertEqual(self.hj('sample').returncode, 0)
        self.assertEqual(self.hj('sample').returncode, 0)
        self.assertFalse(self.has_attr(APP) or self.has_attr(SHELL), 'no job runs: the attribute must be gone')
        self.assertFalse(os.path.exists(os.path.join(self.tmp, 'state', 'oom-avoid.json')))
        self.env['FAKE_PREF'] = 'none'
        status = self.hj('oom-avoid', 'status').stdout
        self.assertNotIn('efectivo: sí', status)

    def test_off_or_without_a_running_job_the_pass_reapplies_nothing(self):
        self.running_job()
        self.assertEqual(self.hj('sample').returncode, 0)
        self.enable()
        os.rmdir(os.path.join(self.root, 'app.slice', 'heavy-job-run-live.scope'))
        self.assertEqual(self.hj('sample').returncode, 0)
        self.assertEqual(self.calls(), [])


def real_scope_environment():
    """(systemd-run, systemctl) when a systemd user manager answers and the cgroup of a throwaway scope can carry a
    user attribute, else None. Probes with a scope of its own, stopped by its exact name."""
    run, ctl = shutil.which('systemd-run'), shutil.which('systemctl')
    if not run or not ctl:
        return None
    try:
        probe = subprocess.run([ctl, '--user', 'show', '-p', 'Version', '--value'], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError):
        return None
    return (run, ctl) if probe.returncode == 0 and probe.stdout.strip() else None


class RealScopeTest(unittest.TestCase):
    """The one test that touches systemd for real: a throwaway scope this test starts and stops by its exact name."""

    def setUp(self):
        env = real_scope_environment()
        if not env:
            self.skipTest('no systemd user manager here')
        self.run_bin, self.ctl = env
        self.tmp = tempfile.mkdtemp(prefix='hjoomreal-')
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.unit = f'hjtest-oom-{os.getpid()}-{int(time.time() * 1000)}.scope'
        started = subprocess.Popen([self.run_bin, '--user', '--scope', f'--unit={self.unit}', 'sleep', '300'],
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(self.stop_scope, started)
        self.path = None
        for _ in range(50):
            shown = subprocess.run([self.ctl, '--user', 'show', '-p', 'ControlGroup', '--value', self.unit],
                                   capture_output=True, text=True, timeout=10)
            group = shown.stdout.strip()
            if group and os.path.isdir('/sys/fs/cgroup' + group):
                self.path = '/sys/fs/cgroup' + group
                break
            time.sleep(0.1)
        if not self.path:
            self.skipTest('the throwaway scope did not start')
        try:   # can this cgroup carry a user attribute at all? (the cloud: no)
            os.setxattr(self.path, 'user.hjtest_probe', b'1')
            os.removexattr(self.path, 'user.hjtest_probe')
        except OSError:
            self.skipTest('the cgroup cannot carry user attributes here')
        config = os.path.join(self.tmp, 'config')
        os.makedirs(config)
        with open(os.path.join(config, 'heavy-job.json'), 'w') as handle:
            json.dump({'oom_avoid_globs': [f'app.slice/{self.unit}']}, handle)
        self.env = {key: value for key, value in os.environ.items()
                    if key not in ('HEAVY_JOB_CGROUP_ROOT', 'HEAVY_JOB_XATTR_FAKE_DIR')}
        self.env.update(HOME=os.path.join(self.tmp, 'home'), CLAUDE_TOOLKIT_CONFIG_DIR=config,
                        HEAVY_JOB_DIR=os.path.join(self.tmp, 'state'), HEAVY_JOB_SYSTEMCTL=self.ctl,
                        HEAVY_JOB_SAMPLES=os.path.join(self.tmp, 'samples.jsonl'))

    def stop_scope(self, started):
        subprocess.run([self.ctl, '--user', 'stop', self.unit], capture_output=True, timeout=20)
        try:
            started.wait(timeout=10)
        except subprocess.TimeoutExpired:
            started.kill()
            started.wait()

    def hj(self, *args):
        return subprocess.run([sys.executable, SCRIPT, *args], env=self.env, capture_output=True, text=True,
                              timeout=60, cwd=self.tmp)

    def attr(self):
        try:
            return os.getxattr(self.path, 'user.oomd_avoid')
        except OSError as err:
            if err.errno == errno.ENODATA:
                return None
            raise

    def test_apply_makes_the_real_cgroup_carry_the_attribute_and_reset_removes_it(self):
        self.assertIsNone(self.attr())
        before = json.loads(self.hj('oom-avoid', 'status', '--json').stdout)
        self.assertEqual([row['unit'] for row in before['units']], [self.unit], 'the globs must match only the own scope')
        self.assertFalse(before['units'][0]['effective'])
        out = self.hj('oom-avoid', 'apply')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(self.attr(), b'1', 'the cgroup carries the attribute systemd-oomd reads')
        shown = subprocess.run([self.ctl, '--user', 'show', '-p', 'ManagedOOMPreference', '--value', self.unit],
                               capture_output=True, text=True, timeout=10).stdout.strip()
        self.assertEqual(shown, 'avoid')
        after = json.loads(self.hj('oom-avoid', 'status', '--json').stdout)['units'][0]
        self.assertTrue(after['effective'], after)
        out = self.hj('oom-avoid', 'reset')
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIsNone(self.attr())
        self.assertFalse(json.loads(self.hj('oom-avoid', 'status', '--json').stdout)['units'][0]['effective'])


if __name__ == '__main__':
    unittest.main()
