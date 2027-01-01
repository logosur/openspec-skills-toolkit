"""Independent context budget. Exercise real output on a synthetic record in an isolated HOME."""
import os
from pathlib import Path
from unittest.mock import patch

from scripts.toolkit.tests.pieces import test_supervisor_lock as sl


class SummaryBudget(sl.Base):
    def test_history_growth_does_not_increase_the_packet_or_repeat_reads(self):
        with patch.dict(os.environ, self.env, clear=True):
            entry = sl.load_entry('budget_test')
            brief = entry._module('brief')
            root = Path(self.mkdir('project'))
            (root / 'CLAUDE.md').touch()
            project = entry.resolve(str(root))
            path = Path(project['registry_dir']) / 'SUPERVISOR-1.md'
            path.parent.mkdir(parents=True)
            owner = dict(project, registry=str(path.relative_to(root)), round=1, phase='F3')
            required = ['Objetivo: ship', 'Responsable: lead', 'Resultado: built',
                        'Evidencia: record', 'Pendiente: review', 'Siguiente: verify']
            header = '## Resumen operativo\n' + '\n'.join(required) + '\n## History\n'
            path.write_text(header + 'obsolete')
            small = brief.render(project, owner)
            path.write_text(header + 'obsolete\n' * 30000)
            with patch.object(brief, '_prefix', wraps=brief._prefix) as reads:
                packet = brief.render(project, owner)
                self.assertEqual(1, reads.call_count)
                self.assertLessEqual(reads.call_args.args[1], 16384)
                self.assertEqual(packet, brief.render(project, owner))
                delta = brief.render(project, owner, since=packet.split()[0])
                self.assertEqual(1, reads.call_count)
            self.assertEqual(small.split()[1:], packet.split()[1:])
            for field in required:
                self.assertIn(field, packet)
            self.assertNotIn('obsolete', packet)
            self.assertLessEqual(len(packet), 1200)
            self.assertLessEqual(len(delta), 80)
            self.assertLess(len(packet.encode()) + len(delta.encode()), path.stat().st_size)
