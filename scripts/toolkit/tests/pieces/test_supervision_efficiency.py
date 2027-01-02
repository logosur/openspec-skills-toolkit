"""Semantic savings and supervision must hold together on an isolated machine."""
import importlib
import json
import time
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from scripts.toolkit.tests.pieces import test_hierarchy_orders as orders
from scripts.toolkit.tests.pieces import test_hierarchy_stop as stops
from scripts.toolkit.tests.pieces import test_mission_progress as progress
from scripts.toolkit.tests.pieces import test_recovery_run as recovery
from scripts.toolkit.tests.pieces import test_supervisor_brief as briefs
from scripts.toolkit.tests.pieces.test_work_role import library


def module(name):
    return importlib.import_module(f'{library().__name__}.{name}')


class WakeTest(orders.OrdersBase):
    def test_valid_pause_visible_in_audit_but_quiet_until_its_deadline(self):
        self.committed(200)
        rec = self.aged(self.parked(minutes=600), 300)
        self.assertIn(' idle ', self.orders()[0])
        def signals(minute):
            return [it.text for it in orders.watch.news(self.key, self.now + minute * 60)
                    if it.kind == 'ORDER' and rec['id'] in it.text]
        self.assertEqual(signals(599), [])
        self.assertIn('set aside', signals(601)[0])


class InformationalTest(stops.StopBase):
    def test_diagnostic_never_holds_work_and_unreadable_is_reported_once(self):
        with patch.object(module('root_gate'), 'unknown_callers', return_value=4) as count:
            self.assertFalse(any('callers' in line for line in self.print_to_root()))
            count.side_effect = ValueError('ledger')
            self.assertIn('NOMISSION callers unreadable', self.print_to_root())
            self.assertNotIn('callers', self.hold())
            self.assertNotIn('callers', self.hold(31))
            self.assertFalse(any('callers' in line for line in self.print_to_root()))
            rec = self.due()
            self.assertIn(rec['id'], self.hold())


class SummaryTest(briefs.sl.Base):
    def setUp(self):
        super().setUp()
        context = patch.dict(briefs.os.environ, self.env, clear=True)
        context.start()
        self.addCleanup(context.stop)
        self.brief = briefs.sl.load_entry("rich_summary")._module("brief")
        self.root = Path(self.mkdir("demo"))
        self.registry = self.root / "SUPERVISOR-1.md"
        self.project = dict(checkout=str(self.root), registry_dir=str(self.root), key="demo")
        self.owner = dict(self.project, registry=str(self.registry))
    def test_history_only_does_not_send_the_packet_again(self):
        self.registry.write_text('## Resumen operativo\n- Orden suya (24-12): build\n## History\n')
        first = self.brief.render(self.project, self.owner)
        self.assertIn('Objetivo: build', first)
        with self.registry.open('a') as fh:
            fh.write('unseen history\n')
        delta = self.brief.render(self.project, self.owner, since=first.split()[0])
        self.assertIn('sin cambios', delta)
        self.registry.write_text('## Resumen operativo\nObjetivo: changed')
        self.assertIn('changed', self.brief.render(self.project, self.owner, since=first.split()[0]))

    def test_alias_and_rich_labels_do_not_leak_the_history(self):
        vault = Path(self.mkdir('notes'))
        note = vault / 'renamed'
        note.mkdir()
        readme = note / 'README.md'
        readme.write_text('---\nrutas: ' + json.dumps([str(self.root)]) + '\n---')
        (note / 'Estado.md').write_text('## 2026-03-04 — latest\nprivate')
        self.registry.write_text('## Resumen operativo\n- **Objetivo:** example\n| Responsable | lead |\n'
                                 'SIGUIENTE: publish\n## Other\nResultado: old')
        cfg = dict(brief_notes_root=str(vault), brief_notes_aliases={str(self.root): 'renamed'})
        with patch.dict(self.brief.settings.CONFIG, cfg):
            packet = self.brief.render(self.project, self.owner)
            for text in ['latest', 'Objetivo: example', 'Responsable: lead', 'Siguiente: publish']:
                self.assertIn(text, packet)
            self.assertNotIn('old', packet)
            self.assertNotIn('private', packet)
            readme.write_text('---\nrutas: ["/wrong"]\n---')
            self.assertNotIn('latest', self.brief.render(self.project, self.owner))
            self.assertIsNone(self.brief.note_identity.directory(vault, self.root, {str(self.root): '..'}))


class ResourceTest(unittest.TestCase):
    def test_one_live_owner_or_deterministic_successor(self):
        responsible = module('resource_owner').responsible
        roots = [dict(checkout=path, heartbeat=99, state='running') for path in ('/one', '/two')]
        def owners(preferred):
            return [r['checkout'] for r in roots if responsible(r, preferred, 100, roots, float)]
        self.assertEqual(owners('/two'), ['/two'])
        self.assertEqual(owners(None), ['/one'])
        roots[1]['heartbeat'] = -500
        self.assertEqual(owners('/two'), ['/one'])

    def test_budget_includes_delegation_once_and_one_action_is_not_an_exemption(self):
        w = module('effort_window')
        seen = {k: {'tokens': n} for k, n in [('self', 10), ('a', 21), ('b', 10)]}
        read = Mock()
        with patch.object(w.os.path, 'getmtime', return_value=1):
            totals = w.usage([['self'], ['a'], ['a', 'b', 'self']], 0, seen, read, lambda x, _: x['tokens'])
        self.assertEqual(totals, [10, 21, 10])
        self.assertEqual(read.call_count, 3)
        self.assertTrue(w.reason(10, 31, 20, True))
        self.assertTrue(w.reason(90, 0, 20, True))
        self.assertFalse(w.reason(10, 9, 20, True))

    def test_broken_worker_cannot_hide_the_root_or_recount_its_transcript(self):
        effort = module('effort')
        state = {'paths': {path: {'minutes': [[900, count * 1_000_000]]}
                           for path, count in [('root', 15), ('helper', 10), ('worker', 16)]}}
        records = [dict(id=key, state=effort.missions.OPEN) for key in ['broken', 'working']]
        with patch.object(effort, '_root_files', return_value=('root', ['helper'])) as files, \
             patch.object(effort.mission_clock, '_paths', side_effect=[OSError(), ['root', 'helper', 'worker']]), \
             patch.object(effort, 'read') as read, patch.object(effort, '_log') as log, \
             patch.object(effort, '_acted', return_value=True), patch.object(effort.settings, 'effort', return_value=20):
            [row] = effort._of_root({'session_id': 'demo'}, records, state, 1000)
        files.assert_called_once_with('demo')
        log.assert_called_once_with('broken')
        self.assertEqual(read.call_count, 3)
        self.assertIn('26.0 delegated', row[-1])
        self.assertIn(effort.HOLDS, row[1])

    def test_replay_only_undelivered_edges_to_the_same_owner(self):
        d = module('event_delivery')
        import tempfile
        with tempfile.TemporaryDirectory() as home:
            folder = d.spool(home, 'demo', 'owner')
            lines = [name + ' test' for name in sorted(d.EDGES)] + ['CLOSABLE a cierre-ok']
            with self.assertRaises(BrokenPipeError):
                d.deliver(folder, lines, Mock(), Mock(side_effect=BrokenPipeError()), Mock())
            result = []
            self.assertFalse(d.retry(d.spool(home, 'demo', 'other'), result.append, Mock(), Mock()))
            self.assertTrue(d.retry(folder, result.append, Mock(), Mock()))
            self.assertEqual(result, lines)
            self.assertFalse(d.retry(folder, result.append, Mock(), Mock()))


class ArchivedTest(progress.Base):
    def test_archive_on_main_after_checkout_retired(self):
        self.branch()
        rec = self.mission(finish=('tasks', 'integration'))
        self.flow(self.tree)
        self.commit(self.tree, 'deliver')
        rec = self.printed(rec)
        self.merge()
        self.retire()
        self.git(self.repo, 'branch', 'previous', 'HEAD~1')
        day = time.strftime('%Y-%m-%d', time.gmtime())
        archived = Path(self.repo) / 'openspec/changes/archive' / (day + '-export-invoices')
        archived.parent.mkdir()
        (Path(self.repo) / progress.CHANGE).rename(archived)
        self.commit(self.repo, 'archive')
        self.git(self.repo, 'checkout', '-q', 'previous')
        self.assertEqual(progress.progress.missing(rec), [])
        self.assertFalse(archived.exists())


class RecoveryTest(recovery.RunBase):
    def test_one_unreadable_supervisor_does_not_abort_the_pass(self):
        self.machine.add('local_b')
        self.machine.listed.append(self.machine.row('local_b'))
        original = self.machine.facts

        def read(session, row):
            if session == 'local_a':
                raise OSError('unavailable')
            return original(session, row)

        with patch.object(self.machine, 'facts', side_effect=read):
            found = self.run_.for_task(self.machine)
        self.assertEqual([r['session'] for r in found], ['local_b'])

    def test_broken_attempt_does_not_hide_another_one(self):
        attempts = {key: dict(id=key, step='stopped') for key in ('bad', 'ok')}
        with patch.object(self.record, 'load', return_value={'attempts': attempts}), \
                patch.object(self.run_, '_wrote') as logged, \
                patch.object(self.run_, 'advance', side_effect=[OSError(), {'do': 'send'}]):
            self.assertEqual(self.run_._owed(self.machine), [{'id': 'ok', 'do': 'send'}])
            logged.assert_called_once()
