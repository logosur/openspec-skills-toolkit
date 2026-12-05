"""Session recycling, the baton: where it goes and what its lint finds (tasks 3.1 and 3.2)."""
import json
import os
import time

from scripts.toolkit.tests.pieces import test_session_recycling_detector as det

SECTIONS = ("Developer's open orders", 'Next step', 'Read first', 'Verify on disk before trusting', 'Only here')


def iso(epoch):
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(epoch))


class BatonBase(det.Base):
    def setUp(self):
        super().setUp()
        r = self.run_cli('beat', '--dir', self.repo_dir, '--session', 'local_sup', '--phase', 'F6')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.key = json.loads(self.run_cli('status', '--dir', self.repo_dir, '--json').stdout)['key']
        self.folder = os.path.join(self.repo_dir, '.claude', 'context', 'supervisor')
        os.makedirs(self.folder, exist_ok=True)
        self.registry_file = os.path.join(self.folder, 'SUPERVISOR-20261205.md')
        self.write_registry(minutes_ago=5)

    def write_registry(self, minutes_ago, rows=''):
        with open(self.registry_file, 'w') as handle:
            handle.write('## Trabajo en vuelo (§W)\n| Unidad | Tipo | Dueño | Inicio | Plazo | Última señal | Estado |\n'
                         '|---|---|---|---|---|---|---|\n' + rows + '\n')
        stamp = time.time() - minutes_ago * 60
        os.utime(self.registry_file, (stamp, stamp))

    def baton_text(self, body=None, written=None, phase='F6', key=None, session='local_sup', orders='none'):
        body = {name: 'none' for name in SECTIONS} | {SECTIONS[0]: orders} | (body or {})
        head = ('# Baton — supervisor of demo\n| Key | Value |\n|---|---|\n| role | supervisor |\n'
                f'| project | demo · lock `{key or self.key}` · session `{session}` |\n| phase / round | {phase} / 1 |\n'
                f'| registry | `x` · updated now |\n| written | {iso(written or time.time())} · trigger T7 · context before 1 |\n')
        return head + ''.join(f'\n## {name}\n{text}\n' for name, text in body.items())

    def put(self, text, role='supervisor', age_min=0):
        path = os.path.join(self.folder, f'BATON-{role}.md')
        with open(path, 'w') as handle:
            handle.write(text)
        stamp = time.time() - age_min * 60
        os.utime(path, (stamp, stamp))
        return path

    def lint(self, session='local_sup'):
        r = self.run_cli('baton', '--dir', self.repo_dir, '--session', session, '--lint')
        return r.returncode, r.stdout.strip().splitlines(), r.stderr


class PathTest(det.Base):
    def path(self, session='local_sup'):
        return self.recycle('--baton-path', session=session)

    def test_toolkit_default_is_the_registry_folder(self):
        r = self.path()
        self.assertEqual((r.returncode, r.stdout.strip()),
                         (0, os.path.join(self.repo_dir, '.claude', 'context', 'supervisor', 'BATON-supervisor.md')))

    def test_a_template_expands_project_key_and_role(self):
        target = os.path.join(self.tmp, 'notes')
        self.write_config(baton_path=target + '/{project}/BATON-{role}.md')
        self.assertEqual(self.path('local_closer').stdout.strip(), target + '/demo/BATON-closer.md')

    def test_a_home_template_resolves_the_tilde(self):
        self.write_config(baton_path='~/notes/{project}/BATON-{role}.md')
        self.assertEqual(self.path().stdout.strip(), os.path.join(self.home, 'notes/demo/BATON-supervisor.md'))

    def test_a_relative_template_falls_back_and_names_the_refusal(self):
        self.write_config(baton_path='notes/{project}.md')
        r = self.path()
        self.assertTrue(r.stdout.strip().endswith('.claude/context/supervisor/BATON-supervisor.md'))
        self.assertIn('refused', r.stderr)

    def test_an_unknown_placeholder_falls_back(self):
        self.write_config(baton_path='/abs/{who}/BATON.md')
        r = self.path()
        self.assertTrue(r.stdout.strip().endswith('BATON-supervisor.md'))
        self.assertIn('refused', r.stderr)

    def test_a_non_string_template_is_the_default(self):
        self.write_config(baton_path=7)
        self.assertTrue(self.path().stdout.strip().endswith('BATON-supervisor.md'))

    def test_off_prints_recycle_off(self):
        self.write_config(enabled=False)
        r = self.path()
        self.assertEqual((r.returncode, r.stdout.split()[0]), (0, 'RECYCLE-OFF'))


class LintTest(BatonBase):
    def test_a_clean_baton(self):
        self.put(self.baton_text())
        self.assertEqual(self.lint()[:2], (0, ['BATON-OK']))

    def test_a_missing_file(self):
        code, lines, _ = self.lint()
        self.assertEqual(code, 1)
        self.assertTrue(lines[0].startswith('BATON missing'))

    def test_oversized(self):
        self.put(self.baton_text({'Only here': 'x' * 9000}))
        code, lines, _ = self.lint()
        self.assertEqual(code, 1)
        self.assertTrue(any(line.startswith('BATON too-big 9') and line.endswith('>8192') for line in lines), lines)

    def test_the_size_limit_is_inclusive(self):
        base = self.baton_text({'Only here': 'x'})
        pad = 8192 - len(base.encode())
        self.put(self.baton_text({'Only here': 'x' * (1 + pad)}))
        self.assertEqual(os.path.getsize(os.path.join(self.folder, 'BATON-supervisor.md')), 8192)
        self.assertEqual(self.lint()[1], ['BATON-OK'])
        self.put(self.baton_text({'Only here': 'x' * (2 + pad)}))
        self.assertIn('BATON too-big 8193>8192', self.lint()[1])

    def test_a_missing_and_an_empty_section(self):
        text = self.baton_text().replace('## Read first\nnone\n', '').replace('## Next step\nnone', '## Next step\n')
        self.put(text)
        _, lines, _ = self.lint()
        self.assertIn('BATON missing-section Read first', lines)
        self.assertIn('BATON empty-section Next step', lines)

    def test_a_header_that_disagrees_with_the_lock(self):
        self.put(self.baton_text(phase='F9', key='other-key', session='local_zzz'))
        _, lines, _ = self.lint()
        for field in ('key', 'session', 'phase'):
            self.assertIn(f'BATON header-mismatch {field}', lines)

    def test_missing_open_orders(self):
        when = time.time() - 2 * 3600
        self.transcript('cli-sup', {'type': 'user', 'timestamp': iso(when), 'message': {
            'role': 'user', 'content': 'por favor no despliegues nada hasta que yo lo diga'}}, self.call(120000, iso(when + 5)))
        self.put(self.baton_text(orders='none'))
        _, lines, _ = self.lint()
        self.assertTrue(any(line.startswith('BATON unquoted-order') for line in lines), lines)
        self.put(self.baton_text(orders='- "por favor no despliegues nada hasta que yo lo diga" (answered)'))
        self.assertEqual(self.lint()[1], ['BATON-OK'])

    def test_a_stale_registry(self):
        self.write_registry(minutes_ago=45)
        self.put(self.baton_text())
        _, lines, _ = self.lint()
        self.assertTrue(any(line.startswith('BATON registry-stale') for line in lines), lines)

    def test_the_registry_freshness_limit_is_inclusive_of_thirty_minutes(self):
        self.write_registry(minutes_ago=29)
        self.put(self.baton_text())
        self.assertEqual(self.lint()[1], ['BATON-OK'])

    def test_a_baton_older_than_the_registry(self):
        self.put(self.baton_text(written=time.time() - 3600))
        _, lines, _ = self.lint()
        self.assertIn('BATON baton-older-than-registry', lines)

    def test_a_live_subagent_without_a_registry_row(self):
        use = {'type': 'assistant', 'timestamp': det.STAMP, 'message': {'model': 'm', 'usage': {'input_tokens': 3},
               'content': [{'type': 'tool_use', 'id': 't9', 'name': 'Agent', 'input': {}}]}}
        self.transcript('cli-sup', use)
        self.put(self.baton_text())
        self.assertIn('BATON in-flight-unlisted 1', self.lint()[1])
        self.write_registry(5, '| subagente | subagent | local_sup | 10:00 | 11:00 | 10:05 | running |')
        self.put(self.baton_text())
        self.assertEqual(self.lint()[1], ['BATON-OK'])

    def test_off_exits_7_and_writes_nothing(self):
        self.write_config(enabled=False)
        before = sorted(os.listdir(self.folder))
        code, _, err = self.lint()
        self.assertEqual(code, 7)
        self.assertIn('RECYCLE-OFF', err)
        self.assertEqual(sorted(os.listdir(self.folder)), before)
