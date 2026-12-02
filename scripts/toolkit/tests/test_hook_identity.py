"""A toolkit-owned hook is identified by (event, command): a changed matcher updates the live entry in place."""
from __future__ import annotations

import json
import unittest

from scripts.toolkit.tests import test_installer as base

GATE = 'process-kill-gate'


def entry(matcher: str | None, command: str, *more: str) -> dict:
    out = {'hooks': [{'type': 'command', 'command': c} for c in (command, *more)]}
    return {'matcher': matcher, **out} if matcher is not None else out


class HookIdentity(base.Sandbox):
    modules = 'core'

    def live(self, name: str, event: str = 'PreToolUse') -> list[dict]:
        return [e for e in self.settings().get('hooks', {}).get(event, [])
                if any(name in h['command'] for h in e['hooks'])]

    def matchers(self, name: str, event: str = 'PreToolUse') -> list:
        return [e.get('matcher') for e in self.live(name, event)]

    def set_live(self, mutate) -> None:
        data = self.settings()
        mutate(data['hooks'])
        (self.target / 'settings.json').write_text(json.dumps(data))

    def personal(self, text: dict) -> None:
        self.write('override.yaml', 'schema: 1\nmodules: [core]\n', self.override)
        self.write('hooks/personal.json', json.dumps(text), self.override)

    def test_an_old_matcher_the_toolkit_wrote_is_updated_in_place_not_added_beside(self):
        self.assertEqual(self.run_cli('install')[0], 0)
        wanted = self.matchers(GATE)
        self.assertEqual(len(wanted), 1)

        def old(hooks):                      # what a machine installed by an earlier toolkit has
            for e in hooks['PreToolUse']:
                if any(GATE in h['command'] for h in e['hooks']):
                    e['matcher'] = 'Bash|OldTool'
        self.set_live(old)
        code, out = self.run_cli('install', '--dry-run')
        self.assertIn(f'hook-set    PreToolUse Bash|OldTool -> {wanted[0]}', out)
        self.assertEqual(self.run_cli('install')[0], 0)
        self.assertEqual(self.matchers(GATE), wanted)
        manifest = json.loads((self.target / 'toolkit/installed.json').read_text())
        keys = [k for k in manifest['hooks_added'] if GATE in k[2]]
        self.assertEqual(keys, [['PreToolUse', wanted[0], keys[0][2]]])
        code, out = self.run_cli('install')
        self.assertIn('already installed', out)

    def test_uninstall_removes_the_updated_entry_and_only_toolkit_entries(self):
        self.write('settings.json', json.dumps({'hooks': {'PreToolUse': [entry('Bash', '~/bin/mine')]}}))
        self.run_cli('install')
        self.set_live(lambda hooks: [e.update(matcher='Bash|OldTool') for e in hooks['PreToolUse'] if GATE in e['hooks'][0]['command']])
        self.run_cli('install')
        self.assertEqual(self.run_cli('uninstall')[0], 0)
        self.assertEqual(self.settings()['hooks'], {'PreToolUse': [entry('Bash', '~/bin/mine')]})

    def test_a_personal_declaration_wins_and_ends_as_one_entry_whatever_its_spelling(self):
        self.personal({'PreToolUse': [entry('Bash|Monitor', f'python3 ~/.claude/hooks/{GATE}')]})
        self.assertEqual(self.run_cli('install', override=True)[0], 0)
        self.assertEqual(self.matchers(GATE), ['Bash|Monitor'])
        self.personal({'PreToolUse': [entry('Bash|Monitor|mcp__.*__run_in_terminal', f'python3 ~/.claude/hooks/{GATE}')]})
        self.assertEqual(self.run_cli('install', override=True)[0], 0)
        self.assertEqual(self.matchers(GATE), ['Bash|Monitor|mcp__.*__run_in_terminal'])
        code, out = self.run_cli('install', override=True)
        self.assertIn('already installed', out)

    def test_a_personal_hook_with_its_own_command_is_kept_as_declared_and_updated_when_it_changes(self):
        self.personal({'PreToolUse': [entry('Bash', '~/bin/personal-gate')]})
        self.run_cli('install', override=True)
        self.assertEqual(self.matchers('personal-gate'), ['Bash'])
        self.personal({'PreToolUse': [entry('Bash|Monitor', '~/bin/personal-gate')]})
        self.run_cli('install', override=True)
        self.assertEqual(self.matchers('personal-gate'), ['Bash|Monitor'])

    def test_a_command_no_source_declares_is_never_touched(self):
        mine = entry('Bash|HandMade', '~/bin/hand-made')
        self.write('settings.json', json.dumps({'hooks': {'PreToolUse': [mine]}}))
        self.assertEqual(self.run_cli('install')[0], 0)
        self.assertEqual(self.live('hand-made'), [mine])
        self.assertEqual(self.run_cli('uninstall')[0], 0)
        self.assertEqual(self.settings()['hooks'], {'PreToolUse': [mine]})

    def test_an_entry_that_was_there_before_the_install_is_updated_in_place_and_kept_by_uninstall(self):
        # the machine was set up by hand (or by an older installer without a record): same command, other matcher
        old = entry('Bash|OldTool', f'{self.home}/.claude/hooks/{GATE}')
        self.write('settings.json', json.dumps({'hooks': {'PreToolUse': [old]}}))
        self.assertEqual(self.run_cli('install')[0], 0)
        self.assertEqual(len(self.live(GATE)), 1)
        self.assertNotEqual(self.matchers(GATE), ['Bash|OldTool'])
        manifest = json.loads((self.target / 'toolkit/installed.json').read_text())
        self.assertFalse([k for k in manifest['hooks_added'] if GATE in k[2]])      # not added by the installer
        self.run_cli('uninstall')
        self.assertEqual(len(self.live(GATE)), 1)                                   # so uninstall leaves it

    def test_one_command_under_several_matchers_is_reconciled_per_matcher(self):
        four = ['startup', 'resume', 'clear', 'compact']
        self.personal({'SessionStart': [entry(m, '~/bin/ctx') for m in four]})
        self.run_cli('install', override=True)
        self.assertEqual(self.matchers('ctx', 'SessionStart'), four)
        self.run_cli('install', override=True)
        self.assertEqual(self.matchers('ctx', 'SessionStart'), four)       # idempotent, no duplicates
        self.personal({'SessionStart': [entry(m, '~/bin/ctx') for m in ('startup', 'resume', 'compact', 'fresh')]})
        self.run_cli('install', override=True)
        self.assertEqual(sorted(self.matchers('ctx', 'SessionStart')), ['compact', 'fresh', 'resume', 'startup'])
        self.personal({'SessionStart': [entry('startup', '~/bin/ctx')]})
        self.run_cli('install', override=True)
        self.assertEqual(self.matchers('ctx', 'SessionStart'), ['startup'])

    def test_an_entry_shared_with_another_command_is_split_not_widened(self):
        self.run_cli('install')
        mine = '~/bin/neighbour'

        def share(hooks):
            for e in hooks['PreToolUse']:
                if any(GATE in h['command'] for h in e['hooks']):
                    e['matcher'] = 'Bash|OldTool'
                    e['hooks'].append({'type': 'command', 'command': mine})
        self.set_live(share)
        self.run_cli('install')
        self.assertEqual(self.matchers(GATE), [self.matchers(GATE)[0]])
        self.assertNotEqual(self.matchers(GATE), ['Bash|OldTool'])
        self.assertEqual(self.matchers('neighbour'), ['Bash|OldTool'])      # the neighbour keeps its matcher


if __name__ == '__main__':
    unittest.main()
