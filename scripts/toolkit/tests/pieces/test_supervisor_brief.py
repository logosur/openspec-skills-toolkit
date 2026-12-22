"""Scoped summaries and a Stop receipt, without contacting any running session."""
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from scripts.toolkit.tests.pieces import test_supervisor_lock as sl


class BriefTest(sl.Base):
    def setUp(self):
        super().setUp()
        env = patch.dict(os.environ, self.env, clear=True)
        env.start()
        self.addCleanup(env.stop)
        self.entry = sl.load_entry('brief_test')
        self.brief = self.entry._module('brief')
        self.root = Path(self.mkdir('project'))
        (self.root / 'CLAUDE.md').touch()
        self.project = self.entry.resolve(str(self.root))
        self.registry = Path(self.project['registry_dir']) / 'SUPERVISOR-1.md'
        self.registry.parent.mkdir(parents=True)
        self.registry.write_text('## Resumen operativo\nObjetivo: unit test\nResponsable: reader\n'
                                 'Siguiente: verify\n## History\nprivate history')
        self.owner = dict(self.project, registry=str(self.registry.relative_to(self.root)), phase='F6', round=2)

    def test_scoped_cache_and_invalidation(self):
        first = self.brief.render(self.project, self.owner)
        self.assertIn('Objetivo: unit test', first)
        self.assertNotIn('private history', first)
        with patch.object(self.brief, '_prefix', side_effect=AssertionError('unexpected reread')):
            self.assertEqual(self.brief.render(self.project, self.owner), first)
            same = self.brief.render(self.project, self.owner, since=first.split()[0])
            self.assertIn('sin cambios', same)
        self.registry.write_text('## Resumen operativo\nSiguiente: updated')
        self.assertIn('updated', self.brief.render(self.project, self.owner, since=first.split()[0]))
        self.assertNotEqual(first, self.brief.render(self.project, dict(self.owner, phase='F7')))

    def test_only_selected_note_heading_and_no_cross_project_read(self):
        note = self.root / 'Estado.md'
        note.write_text('## 2026-04-04 — latest\nprivate body\n## 2026-01-01 — older')
        result = self.brief.render(self.project, self.owner, self.root)
        self.assertIn('latest', result)
        self.assertNotIn('private body', result)
        self.assertNotIn('older', result)
        self.assertNotIn('latest', self.brief.resume(self.owner))
        other = dict(self.project, registry_dir=str(self.root / 'another'), key='other')
        self.assertNotIn('unit test', self.brief.render(other, self.owner))
        self.registry.unlink()
        self.registry.symlink_to(note)
        self.assertIn('Sin registro', self.brief.render(self.project, self.owner))

    def test_private_notes_require_the_right_checkout_and_share_the_cached_version(self):
        root = Path(self.mkdir('vault'))
        notes = root / self.root.name
        notes.mkdir()
        readme = notes / 'README.md'
        status = notes / 'Estado.md'
        status.write_text('## 2026-04-04 — latest\nprivate body')
        with patch.dict(self.brief.settings.CONFIG, brief_notes_root=str(root)):
            readme.write_text('---\nrepositorio: /different/checkout\n---')
            self.assertNotIn('latest', self.brief.resume(self.owner))
            readme.write_text(f'---\nrepositorio: {self.root}\n---')
            result = self.brief.resume(self.owner)
            self.assertIn('latest', result)
            self.assertNotIn('private body', result)
            with patch.object(self.brief, '_prefix', side_effect=AssertionError('unexpected reread')):
                same = self.brief.render(self.project, self.owner, since=result.split()[0])
                self.assertIn('sin cambios', same)
            status.write_text('## 2026-04-05 — updated')
            self.assertIn('updated', self.brief.resume(self.owner))
            readme.unlink()
            self.assertIn('updated', self.brief.render(self.project, self.owner, notes))
            self.assertNotIn('updated', self.brief.resume(self.owner))

    def test_migrated_registry_accepts_only_the_same_filename_inside_its_scope(self):
        scope = self.registry.parent / 'web'
        scope.mkdir()
        project = dict(self.project, registry_dir=str(scope), subproject='web', key='project--web')
        moved = scope / self.registry.name
        self.registry.rename(moved)
        self.registry.symlink_to(Path('web') / moved.name)
        self.assertIn('Objetivo: unit test', self.brief.render(project, self.owner))
        self.registry.unlink()
        self.registry.symlink_to(self.root / 'Estado.md')
        self.assertNotIn('unit test', self.brief.render(project, self.owner))

    def test_legacy_record_only_points_to_work_and_decisions_not_history(self):
        self.registry.write_text('## Meta (F0b)\nExample goal\n## Trabajo en vuelo (§W)\nprivate work'
                                 '\n## Cola de decisiones\nprivate decision\n## Log de rondas\nprivate log')
        result = self.brief.resume(self.owner)
        self.assertIn('Example goal', result)
        self.assertIn('Trabajo en vuelo', result)
        self.assertIn('Cola de decisiones', result)
        self.assertNotIn('private', result)
        self.assertLessEqual(len(result.strip()), self.brief.LIMIT)

    def test_cli_and_compact_reuse_the_same_version(self):
        self.brief.util.write_json_atomic(self.brief.lock.Store.path(self.project['key']), self.owner)
        result = self.run_cli('brief', '--dir', str(self.root))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), self.brief.resume(self.owner).strip())
        self.assertLessEqual(len(result.stdout.strip()), self.brief.LIMIT)

    def test_read_race_does_not_cache_a_missing_record(self):
        with patch.object(self.brief, '_prefix', side_effect=FileNotFoundError):
            self.assertIn('no disponible', self.brief.render(self.project, self.owner))
        self.assertIn('Objetivo: unit test', self.brief.render(self.project, self.owner))

    def test_missing_and_corrupt_state(self):
        self.registry.unlink()
        self.assertIn('Sin registro', self.brief.render(self.project, self.owner))
        for cache in (Path(self.brief.util.home()) / 'brief').glob('*.json'):
            cache.write_text('{')
        self.assertIn('Sin registro', self.brief.render(self.project, self.owner))

    def test_receipt_requires_one_attended_message_and_real_closing_answer(self):
        dev = self.entry._module('developer')
        log = self.root / 'events'
        question = dict(type='user', uuid='u1', timestamp=datetime.now(timezone.utc).isoformat(),
                        message=dict(content='Comprueba la instalación'))
        call = dict(type='tool_use', name='mcp__ccd_turn__wrap_up', id='w', input={'recap': 'Atendido: probado'})
        result = dict(type='tool_result', tool_use_id='w')
        answer = 'He comprobado el arranque en el entorno de pruebas.'
        payload = dict(transcript_path=str(log), last_assistant_message=answer)

        def stop(key, *, first=None, tool=call, reply=result, final=answer, phase='F6'):
            rows = ([first] if first else []) + [
                question, dict(type='assistant', message=dict(content=[tool])),
                dict(type='user', message=dict(content=[reply])),
                dict(type='assistant', message=dict(content=[dict(type='text', text=final)], stop_reason='end_turn'))]
            log.write_text(''.join(json.dumps(row) + '\n' for row in rows))
            return dev.developer_block(dict(self.owner, key=key, phase=phase), 'local_test', payload)

        self.assertEqual('', stop('answered'))
        with log.open('a') as stream:
            stream.write(json.dumps(dict(question, uuid='u2')) + '\n')
        self.assertFalse(dev.turn_receipt.acknowledged(payload, (0, 'u1', '')))
        self.assertIn('te ha escrito', stop('multiple', first=dict(question, uuid='u0')))
        self.assertIn('te ha escrito', stop('failed', reply=dict(result, is_error=True)))
        self.assertIn('te ha escrito', stop('missing', tool=dict(call, input={})))
        self.assertIn('te ha escrito', stop('unrelated', final='otra cosa'))
        self.assertIn('Estás de guardia', stop('guard', phase='guardia'))
