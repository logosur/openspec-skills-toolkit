"""Tests for scripts/validate-toolkit.py.

Each test builds a throwaway catalog in a temporary directory, breaks (or keeps)
one rule and checks the findings and the exit code. A new validator rule needs at
least one passing and one failing case here.

Run: python3 -m unittest scripts/test_validate_toolkit.py
"""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import random
import sys
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
REPO_ROOT = SCRIPTS.parent

_spec = importlib.util.spec_from_file_location('validate_toolkit', SCRIPTS / 'validate-toolkit.py')
vt = importlib.util.module_from_spec(_spec)
sys.modules['validate_toolkit'] = vt
_spec.loader.exec_module(vt)

ALPHA = 'Builds release notes from merged pull requests. Use when the user asks for release notes or a changelog.'
GAMMA = 'Audits database indexes for slow queries. Use on /gamma, revisa índices.'
# Measured with this validator: 0.67 against ALPHA (collision) and 0.35 (warning).
ALPHA_TWIN = 'Builds release notes from merged pull requests and tags. Use when the user asks for release notes.'
ALPHA_COUSIN = ('Builds release notes from merged pull requests for the Spanish site. '
                'Use when the user asks for translated copy.')


def skill(name: str, description: str, extra: str = '', body: str = '# Body\n\nDo the thing.\n') -> str:
    return f'---\nname: {name}\ndescription: {json.dumps(description)}\n{extra}---\n\n{body}'


def rule(description: str, extra: str = '') -> str:
    return f'---\ndescription: {json.dumps(description)}\nalwaysApply: false\n{extra}---\n\nRule body.\n'


README = '# Skills\n\n| Folder | Purpose |\n|---|---|\n| `alpha` | Release notes |\n| `beta` | Wrapper |\n| `gamma` | Indexes |\n'


def clean_catalog() -> dict[str, str]:
    files = {
        '.claude/commands/foo.md': '---\ndescription: "Run foo"\nargument-hint: "[x]"\n---\n\nBody.\n',
        '.cursor/commands/foo.md': '---\nname: /foo\nid: foo\ncategory: Workflow\ndescription: "Run foo"\n---\n\nBody.\n',
        '.cursor/rules/alpha.mdc': rule(ALPHA),
    }
    for tree in vt.TREES:
        files[f'{tree}/skills/README.md'] = README
        files[f'{tree}/skills/alpha/SKILL.md'] = skill('alpha', ALPHA)
        files[f'{tree}/skills/beta/SKILL.md'] = skill('beta', 'Wrapper for the beta command', 'disable-model-invocation: true\n')
        files[f'{tree}/skills/gamma/SKILL.md'] = skill('gamma', GAMMA)
    return files


class CatalogTestCase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        for rel, text in clean_catalog().items():
            self.write(rel, text)

    def tearDown(self):
        self._tmp.cleanup()

    # -- helpers ---------------------------------------------------------------

    def write(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding='utf-8')

    def append(self, rel: str, text: str) -> None:
        path = self.root / rel
        path.write_text(path.read_text(encoding='utf-8') + text, encoding='utf-8')

    def exceptions(self, text: str) -> None:
        self.write(vt.EXCEPTIONS_FILE, textwrap.dedent(text))

    def add_skill(self, name: str, content: str, trees=vt.TREES, readme: bool = True) -> None:
        for tree in trees:
            self.write(f'{tree}/skills/{name}/SKILL.md', content)
            if readme:
                self.append(f'{tree}/skills/README.md', f'| `{name}` | added |\n')

    def findings(self) -> list:
        return vt.validate(self.root)

    def run_main(self) -> tuple[int, list[str]]:
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = vt.main(['--root', str(self.root)])
        return code, out.getvalue().splitlines()

    def matching(self, severity=None, path=None, rule=None, contains=None) -> list:
        return [
            f for f in self.findings()
            if (severity is None or f.severity == severity)
            and (path is None or f.path == path)
            and (rule is None or f.rule == rule)
            and (contains is None or all(c in f.message for c in ([contains] if isinstance(contains, str) else contains)))
        ]

    def assertFinding(self, severity, path, rule, contains=None):
        found = self.matching(severity, path, rule, contains)
        self.assertTrue(found, f'expected {severity} {path} [{rule}] {contains!r}; got:\n'
                        + '\n'.join(f.line() for f in self.findings()))

    def assertNoRule(self, rule):
        found = self.matching(rule=rule)
        self.assertFalse(found, '\n'.join(f.line() for f in found))

    def assertClean(self):
        self.assertEqual([], [f.line() for f in self.findings()])


class ExitCodeContract(CatalogTestCase):
    def test_clean_catalog_exits_0_with_summary(self):
        code, lines = self.run_main()
        self.assertEqual(0, code)
        self.assertEqual(['validate-toolkit: 0 error(s), 0 warning(s)'], lines)

    def test_two_findings_in_one_run_exit_1(self):
        self.write('.claude/commands/foo.md', '---\ndescription: "Run foo"\nmodel: opus\n---\n\nBody.\n')
        self.write('.cursor/skills/gamma/SKILL.md', skill('gamma-x', GAMMA))
        code, lines = self.run_main()
        self.assertEqual(1, code)
        self.assertTrue(any(l.startswith('ERROR .claude/commands/foo.md: [keys] ') for l in lines), lines)
        self.assertTrue(any(l.startswith('ERROR .cursor/skills/gamma/SKILL.md: [name] ') for l in lines), lines)
        self.assertEqual('validate-toolkit: 2 error(s), 0 warning(s)', lines[-1])

    def test_warnings_only_exit_0_and_listed(self):
        self.write('.claude/skills/alpha/SKILL.md', skill('alpha', ALPHA, body='---\nname: /alpha\nid: alpha\n---\n\n# Body\n'))
        code, lines = self.run_main()
        self.assertEqual(0, code)
        self.assertIn('WARN .claude/skills/alpha/SKILL.md: [inner-frontmatter] ', lines[0])
        self.assertEqual('validate-toolkit: 0 error(s), 1 warning(s)', lines[-1])


class Exceptions(CatalogTestCase):
    def test_dead_claude_only_exception(self):
        self.exceptions("""
            claude_only_skills:
              - name: foo
                reason: Ships as a Cursor rule
        """)
        self.assertFinding('ERROR', vt.EXCEPTIONS_FILE, 'exceptions', ["'foo'", 'remove the entry'])

    def test_exception_that_matches_no_asymmetry_is_dead(self):
        self.exceptions("""
            claude_only_skills:
              - name: alpha
                reason: Ships as a Cursor rule
        """)
        self.assertFinding('ERROR', vt.EXCEPTIONS_FILE, 'exceptions', ["'alpha'", 'also exists in .cursor'])

    def test_exception_without_reason(self):
        self.add_skill('zeta', skill('zeta', 'Zeta helper. Use when zeta is needed.'), trees=('.claude',))
        self.exceptions("""
            claude_only_skills:
              - name: zeta
        """)
        self.assertFinding('ERROR', vt.EXCEPTIONS_FILE, 'exceptions', ["'zeta'", 'no reason'])

    def test_unknown_section(self):
        self.exceptions("""
            ignore_everything:
              - name: alpha
                reason: lazy
        """)
        self.assertFinding('ERROR', vt.EXCEPTIONS_FILE, 'exceptions', 'unknown section')

    def test_real_exceptions_file_is_alive_and_complete(self):
        findings = [f for f in vt.validate(REPO_ROOT) if f.rule == 'exceptions']
        self.assertEqual([], [f.line() for f in findings])


class SetParity(CatalogTestCase):
    def test_command_only_in_claude(self):
        self.write('.claude/commands/bar.md', '---\ndescription: "Run bar"\n---\n\nBody.\n')
        self.assertFinding('ERROR', '.claude/commands/bar.md', 'command-parity', ['bar.md', 'missing from .cursor'])

    def test_declared_claude_only_command(self):
        self.write('.claude/commands/bar.md', '---\ndescription: "Run bar"\n---\n\nBody.\n')
        self.exceptions("""
            claude_only_commands:
              - name: bar
                reason: Claude-specific helper
        """)
        self.assertClean()

    def test_undeclared_skill_asymmetry(self):
        self.add_skill('zeta', skill('zeta', 'Zeta helper. Use when zeta is needed.'), trees=('.cursor',))
        self.assertFinding('ERROR', '.cursor/skills/zeta/SKILL.md', 'skill-parity', ["'zeta'", 'missing from .claude'])

    def test_declared_claude_only_skill(self):
        self.add_skill('zeta', skill('zeta', 'Zeta helper. Use when zeta is needed.'), trees=('.claude',))
        self.exceptions("""
            claude_only_skills:
              - name: zeta
                reason: Cursor ships it as a rule
        """)
        self.assertClean()


class DescriptionParity(CatalogTestCase):
    def test_undeclared_divergence_shows_both_texts(self):
        self.write('.cursor/skills/alpha/SKILL.md', skill('alpha', 'Builds Cursor release notes. Use when asked.'))
        self.assertFinding('ERROR', '.claude/skills/alpha/SKILL.md', 'description-parity',
                           [ALPHA, 'Builds Cursor release notes. Use when asked.'])

    def test_declared_divergence_passes(self):
        self.write('.cursor/skills/alpha/SKILL.md', skill('alpha', 'Builds Cursor release notes. Use when asked.'))
        self.write('.cursor/rules/alpha.mdc', rule('Builds Cursor release notes. Use when asked.'))
        self.exceptions("""
            description_divergence:
              - kind: skill
                name: alpha
                reason: Cursor wording differs on purpose
        """)
        self.assertClean()

    def test_divergence_exception_dead_when_equal(self):
        self.exceptions("""
            description_divergence:
              - kind: command
                name: foo
                reason: used to differ
        """)
        self.assertFinding('ERROR', vt.EXCEPTIONS_FILE, 'exceptions', ["'foo'", 'equal'])


class Frontmatter(CatalogTestCase):
    def test_missing_frontmatter(self):
        self.write('.claude/commands/foo.md', 'Run foo without frontmatter.\n')
        self.assertFinding('ERROR', '.claude/commands/foo.md', 'frontmatter', 'missing frontmatter')

    def test_unparseable_yaml_unquoted_colon(self):
        self.write('.claude/skills/gamma/SKILL.md', '---\nname: gamma\ndescription: Audits indexes: use on /gamma\n---\n\nBody.\n')
        self.assertFinding('ERROR', '.claude/skills/gamma/SKILL.md', 'frontmatter', 'not valid YAML')

    def test_unknown_key_model(self):
        self.write('.claude/skills/gamma/SKILL.md', skill('gamma', GAMMA, 'model: opus\n'))
        self.assertFinding('ERROR', '.claude/skills/gamma/SKILL.md', 'keys', ["'model'", 'allowed: compatibility'])

    def test_rule_missing_always_apply(self):
        self.write('.cursor/rules/alpha.mdc', f'---\ndescription: {json.dumps(ALPHA)}\n---\n\nRule body.\n')
        self.assertFinding('ERROR', '.cursor/rules/alpha.mdc', 'keys', "'alwaysApply'")

    def test_tree_specific_command_keys(self):
        self.write('.claude/commands/foo.md', '---\nname: /foo\ndescription: "Run foo"\n---\n\nBody.\n')
        self.assertFinding('ERROR', '.claude/commands/foo.md', 'keys', "'name'")
        self.assertFalse(self.matching(path='.cursor/commands/foo.md'))


class Names(CatalogTestCase):
    def test_name_drift(self):
        self.write('.claude/skills/gamma/SKILL.md', skill('gamma-report', GAMMA))
        self.assertFinding('ERROR', '.claude/skills/gamma/SKILL.md', 'name', ["'gamma-report'", "'gamma'"])

    def test_non_kebab_command_name(self):
        for tree in vt.TREES:
            self.write(f'{tree}/commands/Foo_Bar.md', (self.root / tree / 'commands/foo.md').read_text())
        self.assertFinding('ERROR', '.claude/commands/Foo_Bar.md', 'name', 'kebab-case')
        self.assertFinding('ERROR', '.cursor/commands/Foo_Bar.md', 'name', 'kebab-case')

    def test_stray_folder(self):
        for tree in vt.TREES:
            (self.root / tree / 'skills' / 'notes').mkdir()
        self.assertFinding('ERROR', '.claude/skills/notes', 'skill-folder', 'not a declared skill group')

    def test_declared_group_validates_nested_skill(self):
        self.exceptions("""
            skill_groups:
              - name: grp
                reason: CLI skills installed as a group
        """)
        self.write('.claude/skills/grp/delta/SKILL.md', skill('delta-x', 'Delta helper. Use when delta is needed.'))
        self.write('.cursor/skills/grp/delta/SKILL.md', skill('delta', 'Delta helper. Use when delta is needed.'))
        for tree in vt.TREES:
            self.append(f'{tree}/skills/README.md', '| [`grp/delta/`](grp/delta/SKILL.md) | nested |\n')
        self.assertFinding('ERROR', '.claude/skills/grp/delta/SKILL.md', 'name', "'delta-x'")
        self.assertEqual(1, len(self.findings()), [f.line() for f in self.findings()])

    def test_undeclared_group_is_a_stray_folder(self):
        self.write('.claude/skills/grp/delta/SKILL.md', skill('delta', 'Delta helper. Use when delta is needed.'))
        self.assertFinding('ERROR', '.claude/skills/grp', 'skill-folder', 'not a declared skill group')


class ReadmeCoverage(CatalogTestCase):
    def test_name_inside_another_word_does_not_count(self):
        self.add_skill('qa', skill('qa', 'Quality report with screenshots. Use on /qa.'), readme=False)
        for tree in vt.TREES:
            self.append(f'{tree}/skills/README.md', 'An aqa folder, a qa-report and plain qa words.\n')
        self.assertFinding('ERROR', '.claude/skills/README.md', 'readme-coverage', "'qa'")
        self.assertFinding('ERROR', '.cursor/skills/README.md', 'readme-coverage', "'qa'")

    def test_backticked_name_counts(self):
        self.add_skill('qa', skill('qa', 'Quality report with screenshots. Use on /qa.'), readme=False)
        for tree in vt.TREES:
            self.append(f'{tree}/skills/README.md', 'See `qa` for reports.\n')
        self.assertNoRule('readme-coverage')

    def test_link_target_counts(self):
        self.assertTrue(vt.mentions('| [Quality](qa/SKILL.md) |', 'qa'))
        self.assertFalse(vt.mentions('| aqa | qa-report |', 'qa'))


class HygieneWarnings(CatalogTestCase):
    def test_stale_inner_frontmatter_is_warn(self):
        body = '---\nname: /alpha\nid: alpha\ncategory: Workflow\n---\n\n# Body\n'
        self.write('.cursor/skills/alpha/SKILL.md', skill('alpha', ALPHA, body=body))
        self.assertFinding('WARN', '.cursor/skills/alpha/SKILL.md', 'inner-frontmatter')
        code, _ = self.run_main()
        self.assertEqual(0, code)

    def test_horizontal_rule_is_not_inner_frontmatter(self):
        self.write('.cursor/skills/alpha/SKILL.md', skill('alpha', ALPHA, body='---\n\n# Body\n\n---\n'))
        self.assertClean()

    def test_homonym_rule_divergence_is_warn(self):
        self.write('.cursor/rules/alpha.mdc', rule('Release notes rule'))
        self.assertFinding('WARN', '.cursor/rules/alpha.mdc', 'homonym-rule', '.cursor/skills/alpha/SKILL.md')

    def test_homonym_falls_back_to_claude_only_skill(self):
        self.add_skill('zeta', skill('zeta', 'Zeta helper. Use when zeta is needed.'), trees=('.claude',))
        self.exceptions("""
            claude_only_skills:
              - name: zeta
                reason: Cursor ships it as a rule
        """)
        self.write('.cursor/rules/zeta.mdc', rule('Zeta rule wording'))
        self.assertFinding('WARN', '.cursor/rules/zeta.mdc', 'homonym-rule', '.claude/skills/zeta/SKILL.md')


class RoutingScope(CatalogTestCase):
    def test_wrapper_exempt_and_invocable_skill_checked(self):
        self.write('.claude/skills/alpha/SKILL.md', skill('alpha', 'Builds release notes'))
        self.write('.cursor/skills/alpha/SKILL.md', skill('alpha', 'Builds release notes'))
        self.write('.cursor/rules/alpha.mdc', rule('Builds release notes'))
        self.assertFinding('ERROR', '.claude/skills/alpha/SKILL.md', 'trigger-clause')
        self.assertFalse(self.matching(path='.claude/skills/beta/SKILL.md'))

    def test_wrapper_still_gets_frontmatter_checks(self):
        self.write('.claude/skills/beta/SKILL.md',
                   skill('beta', 'Wrapper for the beta command', 'disable-model-invocation: true\nmodel: opus\n'))
        self.assertFinding('ERROR', '.claude/skills/beta/SKILL.md', 'keys', "'model'")


class TriggerAndLength(CatalogTestCase):
    def set_gamma(self, description: str) -> None:
        for tree in vt.TREES:
            self.write(f'{tree}/skills/gamma/SKILL.md', skill('gamma', description))

    def test_purpose_only_description(self):
        self.set_gamma('OpenSpec orchestration layer')
        self.assertFinding('ERROR', '.claude/skills/gamma/SKILL.md', 'trigger-clause')
        self.assertFinding('ERROR', '.cursor/skills/gamma/SKILL.md', 'trigger-clause')

    def test_each_trigger_phrase_is_accepted(self):
        for phrase in ('Use when', 'use on', 'AUTO-INVOKE ON', 'Triggers on'):
            with self.subTest(phrase=phrase):
                self.set_gamma(f'Audits database indexes. {phrase} slow queries, revisa índices.')
                self.assertNoRule('trigger-clause')

    def test_1100_character_description(self):
        self.set_gamma(('Audits database indexes. Use when queries are slow. ' + 'x' * 1100)[:1100])
        self.assertFinding('ERROR', '.claude/skills/gamma/SKILL.md', 'description-length', '1100 characters')

    def test_1024_characters_is_allowed(self):
        self.set_gamma(('Audits database indexes. Use when queries are slow. ' + 'x' * 1100)[:1024])
        self.assertNoRule('description-length')


class Collisions(CatalogTestCase):
    def add_delta(self, description: str) -> None:
        self.add_skill('delta', skill('delta', description))

    def test_error_pair(self):
        self.add_delta(ALPHA_TWIN)
        self.assertFinding('ERROR', '.claude/skills/alpha/SKILL.md', 'collision', ["'alpha'", "'delta'", '0.67'])
        self.assertFinding('ERROR', '.cursor/skills/alpha/SKILL.md', 'collision', ["'alpha'", "'delta'"])

    def test_warn_pair_exits_0(self):
        self.add_delta(ALPHA_COUSIN)
        self.assertFinding('WARN', '.claude/skills/alpha/SKILL.md', 'collision', ["'alpha'", "'delta'", '0.35'])
        code, _ = self.run_main()
        self.assertEqual(0, code)

    def test_non_invocable_skill_never_collides(self):
        self.add_delta(ALPHA_TWIN)
        self.add_skill('delta', skill('delta', ALPHA_TWIN, 'disable-model-invocation: true\n'), readme=False)
        self.assertNoRule('collision')

    def test_scores_are_deterministic(self):
        self.add_delta(ALPHA_TWIN)
        first = [f.line() for f in self.findings() if f.rule == 'collision']
        second = [f.line() for f in self.findings() if f.rule == 'collision']
        self.assertEqual(first, second)
        named = [('alpha', ALPHA), ('delta', ALPHA_TWIN), ('gamma', GAMMA), ('cousin', ALPHA_COUSIN)]
        shuffled = named[:]
        random.Random(7).shuffle(shuffled)
        self.assertEqual(vt.description_similarities(named), vt.description_similarities(shuffled))


class Aliases(CatalogTestCase):
    ALIAS = 'Deprecated alias of alpha. Kept so existing references keep resolving; do not invoke.'
    BODY = '# old-alpha (deprecated alias)\n\nRead and follow `alpha/SKILL.md`.\n'

    def test_valid_alias_has_no_finding(self):
        self.add_skill('old-alpha', skill('old-alpha', self.ALIAS, 'disable-model-invocation: true\n', self.BODY))
        self.assertClean()

    def test_invocable_alias(self):
        self.add_skill('old-alpha', skill('old-alpha', self.ALIAS, body=self.BODY))
        self.assertFinding('ERROR', '.claude/skills/old-alpha/SKILL.md', 'alias', 'disable-model-invocation')

    def test_alias_to_missing_skill(self):
        description = self.ALIAS.replace('of alpha', 'of alphas')
        self.add_skill('old-alpha', skill('old-alpha', description, 'disable-model-invocation: true\n', self.BODY))
        self.assertFinding('ERROR', '.claude/skills/old-alpha/SKILL.md', 'alias', "'alphas'")

    def test_alias_that_carries_a_workflow(self):
        body = self.BODY + ''.join(f'{i}. Step {i}\n' for i in range(1, 15))
        self.add_skill('old-alpha', skill('old-alpha', self.ALIAS, 'disable-model-invocation: true\n', body))
        self.assertFinding('ERROR', '.claude/skills/old-alpha/SKILL.md', 'alias', '16 non-blank lines')



class GlobalTreeChecks(CatalogTestCase):
    """global/: manifests, orphans, hook fragments, contracts, cited pieces."""

    def setUp(self):
        super().setUp()
        self.write('global/modules/core.yaml', textwrap.dedent("""\
            name: core
            files:
              - {src: global/hooks/gate, dest: hooks/gate, mode: "0755"}
              - {src: global/rules/gate.md, dest: rules/gate.md}
            hooks: [global/settings/hooks.core.json]
            config: [gate]
            """))
        self.write('global/hooks/gate', '#!/usr/bin/env python3\n')
        self.write('global/rules/gate.md', 'Enforced by `~/.claude/hooks/gate`.\n')
        self.write('global/settings/hooks.core.json',
                   '{"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "python3 ~/.claude/hooks/gate"}]}]}')
        self.write('global/config/gate.json', '{}')
        self.write('global/contracts/gate.yaml', 'piece: gate\ndest: hooks/gate\nprobes: [{name: p, exit: [0]}]\n')

    def test_clean_global_tree(self):
        for rule in ('global-manifest', 'global-orphan', 'global-hooks', 'global-contract', 'global-citation'):
            self.assertNoRule(rule)

    def test_missing_source(self):
        (self.root / 'global/rules/gate.md').unlink()
        self.assertFinding('ERROR', 'global/modules/core.yaml', 'global-manifest', 'global/rules/gate.md')

    def test_missing_config_piece(self):
        (self.root / 'global/config/gate.json').unlink()
        self.assertFinding('ERROR', 'global/modules/core.yaml', 'global-manifest', 'config piece')

    def test_orphan_file(self):
        self.write('global/scripts/stray', 'x\n')
        self.assertFinding('ERROR', 'global/scripts/stray', 'global-orphan', 'not installed')

    def test_settings_layer_must_be_listed_and_exist(self):
        self.write('global/settings/base.core.json', '{"defaults": {}}')
        self.assertFinding('ERROR', 'global/settings/base.core.json', 'global-orphan', 'settings layer')
        manifest = (self.root / 'global/modules/core.yaml').read_text()
        self.write('global/modules/core.yaml', manifest + 'settings: [global/settings/base.core.json]\n')
        self.assertNoRule('global-orphan')
        (self.root / 'global/settings/base.core.json').unlink()
        self.assertFinding('ERROR', 'global/modules/core.yaml', 'global-manifest', 'settings layer')

    def test_systemd_templates_are_not_orphans(self):
        self.write('global/systemd/unit.service.in', '[Service]\nExecStart=@X@\n')
        self.assertNoRule('global-orphan')

    def test_hook_runs_a_piece_not_installed(self):
        self.write('global/settings/hooks.core.json',
                   '{"Stop": [{"hooks": [{"type": "command", "command": "~/.claude/hooks/absent"}]}]}')
        self.assertFinding('ERROR', 'global/settings/hooks.core.json', 'global-hooks', 'hooks/absent')

    def test_hook_without_contract(self):
        (self.root / 'global/contracts/gate.yaml').unlink()
        self.assertFinding('ERROR', 'global/modules/core.yaml', 'global-contract', 'hooks/gate')

    def test_contract_for_nothing(self):
        self.write('global/contracts/ghost.yaml', 'piece: ghost\ndest: hooks/ghost\nprobes: [{name: p}]\n')
        self.assertFinding('ERROR', 'global/contracts/ghost.yaml', 'global-contract', 'no module installs')

    def test_cited_piece_outside_the_closure(self):
        self.append('global/rules/gate.md', 'See `~/.claude/rules/elsewhere.md`.\n')
        self.assertFinding('ERROR', 'global/rules/gate.md', 'global-citation', 'rules/elsewhere.md')

    def test_cited_piece_from_a_dependency_is_fine(self):
        self.write('global/modules/extra.yaml', 'name: extra\ndepends: [core]\nfiles:\n'
                   '  - {src: global/rules/extra.md, dest: rules/extra.md}\n')
        self.write('global/rules/extra.md', 'Uses `~/.claude/rules/gate.md`.\n')
        self.assertNoRule('global-citation')

    def test_cited_folder_the_module_fills_is_fine(self):
        manifest = (self.root / 'global/modules/core.yaml').read_text()
        self.write('global/modules/core.yaml', manifest.replace(
            'files:\n', 'files:\n  - {src: global/scripts/lib/pkg/, dest: scripts/lib/pkg/}\n', 1))
        self.write('global/scripts/lib/pkg/a.py', 'x = 1\n')
        self.append('global/rules/gate.md', 'Watches `~/.claude/scripts/lib/pkg/*.py`.\n')
        self.assertNoRule('global-citation')

    def test_cited_folder_the_module_does_not_fill(self):
        self.append('global/rules/gate.md', 'Watches `~/.claude/scripts/lib/absent/*.py`.\n')
        self.assertFinding('ERROR', 'global/rules/gate.md', 'global-citation', 'scripts/lib/absent')

    def test_global_skill_without_trigger_clause(self):
        self.write('global/modules/core.yaml', (self.root / 'global/modules/core.yaml').read_text()
                   .replace('files:\n', 'files:\n  - {src: global/skills/panel/SKILL.md, dest: skills/panel/SKILL.md}\n'))
        self.write('global/skills/panel/SKILL.md', '---\nname: panel\ndescription: Decides things.\n---\nbody\n')
        self.assertFinding('ERROR', 'global/skills/panel/SKILL.md', 'trigger-clause')
        self.write('global/skills/panel/SKILL.md', '---\nname: panel\ndescription: Decides things. Use when stuck.\n---\nbody\n')
        self.assertNoRule('trigger-clause')

    def test_cycle_is_not_a_valid_dependency_closure(self):
        self.write('global/modules/extra.yaml', 'name: extra\ndepends: [core]\n')
        self.append('global/modules/core.yaml', 'depends: [extra]\n')
        self.assertFinding('ERROR', 'global/modules/core.yaml', 'global-manifest', 'cycle')

    def test_expanded_destinations_cannot_shadow_other_modules(self):
        self.write('global/modules/extra.yaml', 'name: extra\nfiles: [{src: global/docs/, dest: rules/}]\n')
        self.write('global/docs/gate.md', 'other policy')
        self.assertFinding('ERROR', 'global/modules/extra.yaml', 'global-manifest', 'duplicate destination rules/gate.md')

    def test_excluded_files_need_an_owner(self):
        self.write('global/modules/extra.yaml', 'name: extra\nfiles: [{src: global/docs/, dest: docs/, exclude: [a]}]\n')
        self.write('global/docs/a/rule.md', 'unreachable')
        self.assertFinding('ERROR', 'global/docs/a/rule.md', 'global-orphan')

    def test_bad_manifest_shape_does_not_stop_other_checks(self):
        self.write('global/modules/extra.yaml', 'name: extra\nfiles: [broken]\n')
        self.write('global/modules/missing.yaml', '[not, a, mapping]\n')
        self.assertFinding('ERROR', 'global/modules/extra.yaml', 'global-manifest', 'invalid files')
        self.assertFinding('ERROR', 'global/modules/missing.yaml', 'global-manifest', 'mapping')

    def test_destination_must_stay_inside_installation(self):
        self.write('global/modules/extra.yaml', 'name: extra\nfiles: [{src: global/docs/a, dest: ../outside}]\n')
        self.assertFinding('ERROR', 'global/modules/extra.yaml', 'global-manifest', 'relative src')

    def test_duplicate_contract(self):
        self.write('global/contracts/z.yaml', 'dest: hooks/gate\nprobes: [{name: other}]\n')
        self.assertFinding('ERROR', 'global/contracts/z.yaml', 'global-contract', 'duplicate contract')

    def test_invocation_flag_must_be_boolean(self):
        self.add_skill('bad', skill('bad', 'Bad. Use on /bad.', 'disable-model-invocation: "true"\n'))
        self.assertFinding('ERROR', '.claude/skills/bad/SKILL.md', 'keys', 'boolean')

    def test_explicit_global_wrapper_does_not_compete_for_routing(self):
        self.write('global/skills/demo/SKILL.md', skill('demo', ALPHA, 'disable-model-invocation: true\n'))
        self.assertNoRule('collision')

    def test_real_global_tree_is_clean(self):
        repo = Path(__file__).resolve().parent.parent
        found = [f.line() for f in vt.validate(repo) if f.rule.startswith('global-')]
        self.assertEqual([], found)

class ScheduledTaskApproval(CatalogTestCase):
    """Rule scheduled-task-approval: a scheduled task names a tool that asks for approval only in a forbidden block."""

    TASK = 'global/scheduled-tasks/demo/SKILL.md'
    # step 4 of the revive task before the change revive-task-never-prompts: it told the model to call the tool
    OLD_STEP = ('4. Remote Control: ejecuta `~/.claude/scripts/supervisor-lock rc --json`. Si no, lee el estado real con '
                'mcp__ccd_session_mgmt__list_sessions y, para cada elemento de `sessions` cuyo Remote Control esté '
                'apagado y no tenga `declined`, llama a mcp__ccd_session_mgmt__set_remote_control con su `session_id` y '
                '`enabled` en true.\n')

    def setUp(self):
        super().setUp()
        self.write(vt.APPROVAL_FILE, (REPO_ROOT / vt.APPROVAL_FILE).read_text(encoding='utf-8'))

    def task(self, body, description='Tarea de prueba.'):
        self.write(self.TASK, f'---\nname: demo\ndescription: {description}\n---\n\n{body}')

    def hits(self):
        return self.matching('ERROR', rule='scheduled-task-approval')

    def test_the_old_revive_step_fails(self):
        self.task(self.OLD_STEP)
        self.assertFinding('ERROR', f'{self.TASK}:6', 'scheduled-task-approval', 'set_remote_control')

    BLOCK = (vt.FORBIDDEN_BLOCK_MARKER + '\n- `mcp__ccd_session_mgmt__set_remote_control`\n- start_session\n'
             '- `AskUserQuestion`\n')

    def test_a_forbidden_block_is_the_only_allowed_place(self):
        self.task('4. Solo observar: no cambies el Remote Control (ver la lista del final).\n\n' + self.BLOCK)
        self.assertEqual([], [f.line() for f in self.hits()])

    def test_any_mention_outside_the_block_fails_whatever_its_wording(self):
        # the review's four sentences, a bare short name and an English sentence: each one is an error, whether it reads
        # as an order or as a prohibition, because the check is structural
        for body in ('No olvides llamar a set_remote_control.\n',
                     'Si la sesión no responde llama a mcp__ccd_session_mgmt__set_remote_control.\n',
                     'Do not skip calling set_remote_control.\n',
                     'If it is not on call set_remote_control.\n',
                     'set_remote_control\n',
                     'Please trigger AskUserQuestion when unsure.\n',
                     'No llames nunca a mcp__ccd_session_mgmt__set_remote_control.\n'):
            with self.subTest(body=body):
                self.task(body + '\n' + self.BLOCK)
                self.assertEqual(1, len(self.hits()), body)

    def test_spelling_variants_of_a_name_are_the_name(self):
        # second review, defect 3: a markdown escape, another case or hyphens for underscores slipped through
        for body in ('Llama a set\\_remote\\_control.\n', 'Llama a SET_REMOTE_CONTROL.\n', 'Llama a set-remote-control.\n',
                     'Llama a Set-Remote_Control.\n', 'Llama a mcp__ccd_session_mgmt__set\\_remote\\_control.\n',
                     'Llama a MCP__ccd-session-mgmt__SET-REMOTE-CONTROL.\n', 'Ask\\_User\\_Question\n'.replace('Ask\\_User\\_Question', 'ASKUSERQUESTION'),
                     'No-set_remote_control\n'):
            with self.subTest(body=body):
                self.task(body + '\n' + self.BLOCK)
                self.assertEqual(1, len(self.hits()), body)

    def one_hit(self, body):
        self.task(body + '\n' + self.BLOCK)
        self.assertEqual(1, len(self.hits()), body)

    def test_underscores_stuck_to_a_name_do_not_hide_it(self):
        # third review: the word boundary counted `_` as a letter, so `_name_` slipped through
        for body in ('Llama a _set_remote_control_.\n', 'Llama a __AskUserQuestion__.\n', 'Llama a set_remote_control_.\n',
                     'Llama a _start_session_.\n', 'Llama a `mcp__srv__set_remote_control__`.\n'):
            with self.subTest(body=body):
                self.one_hit(body)

    def test_underscores_that_join_a_longer_identifier_are_not_the_name(self):
        self.task('Usa my_set_remote_control_dir y start_session__x y __unset_remote_control.\n')
        self.assertEqual([], [f.line() for f in self.hits()])

    def test_a_name_split_over_two_lines_is_the_name(self):
        for body in ('Llama a set_remote_\ncontrol con enabled.\n', 'Llama a set_remote\n_control con enabled.\n',
                     'Llama a mcp__srv__start_\n  session.\n', '> Llama a Ask-User-\n> Question.\n'):
            with self.subTest(body=body):
                self.one_hit(body)

    def test_camel_case_and_hyphenated_spellings_are_the_name(self):
        for body in ('Llama a setRemoteControl.\n', 'Llama a SetRemoteControl.\n', 'Llama a ask-user-question.\n',
                     'Llama a askUserQuestion.\n', 'Llama a start-session.\n'):
            with self.subTest(body=body):
                self.one_hit(body)

    def test_look_alike_dashes_are_the_hyphen(self):
        for dash in ('\u2011', '\u2010', '\u2013', '\u2014', '\u2212', '\ufe63', '\uff0d'):
            with self.subTest(dash=hex(ord(dash))):
                self.one_hit(f'Llama a set{dash}remote{dash}control.\n')

    def test_invisible_characters_inside_a_name_do_not_hide_it(self):
        for char in ('\u200b', '\u200c', '\u200d', '\u2060', '\ufeff', '\u00ad'):
            with self.subTest(char=hex(ord(char))):
                self.one_hit(f'Llama a set_remote{char}_control.\n')
                self.one_hit(f'Llama a start{char}_session.\n')

    def test_full_width_letters_are_the_letters(self):
        self.one_hit('Llama a ｓｅｔ＿ｒｅｍｏｔｅ＿ｃｏｎｔｒｏｌ.\n')
        self.one_hit('Llama a ＡｓｋＵｓｅｒＱｕｅｓｔｉｏｎ.\n')

    def test_a_space_next_to_the_underscore_does_not_hide_a_name(self):
        # fourth review: `set_remote _control` passed because only a line break was allowed beside the underscore
        for body in ('Llama a set_remote _control.\n', 'Llama a set_remote_ control.\n', 'Llama a set_ remote_ control.\n',
                     'Llama a start\t_session.\n', 'Llama a start_\tsession.\n', 'Llama a set_remote\u00a0_control.\n'):
            with self.subTest(body=body):
                self.one_hit(body)

    def test_markdown_emphasis_and_plain_words_around_a_name_are_not_the_name(self):
        self.task('Cada _start_ _session_ se anota, y start session nunca; set remote control tampoco.\n')
        self.assertEqual([], [f.line() for f in self.hits()])

    def test_html_entities_for_the_underscore_and_the_hyphen_are_the_name(self):
        for body in ('Llama a set&#95;remote&#95;control.\n', 'Llama a set&lowbar;remote&lowbar;control.\n',
                     'Llama a set&#x5f;remote&#X5F;control.\n', 'Llama a set&#45;remote&hyphen;control.\n',
                     'Llama a &#115;et_remote_control.\n'):
            with self.subTest(body=body):
                self.one_hit(body)

    def test_an_unknown_entity_or_a_bare_ampersand_is_just_text(self):
        self.task('Usa R&D; y a&b, &nosuchthing; y &amp con start_session_x.\n')
        self.assertEqual([], [f.line() for f in self.hits()])

    def test_combining_marks_inside_a_name_do_not_hide_it(self):
        for body in ('Llama a s\u0301et_remote_control.\n', 'Llama a set_remote_contro\u0308l.\n',
                     'Llama a \u015bet_remote_control.\n', 'Llama a start_se\u0323ssion.\n'):
            with self.subTest(body=body):
                self.one_hit(body)

    def test_inside_the_block_only_the_exact_form_of_the_list_is_an_item(self):
        for item in ('SET_REMOTE_CONTROL', 'set-remote-control', 'Set_Remote_Control', 'set\\_remote\\_control'):
            with self.subTest(item=item):
                self.task(vt.FORBIDDEN_BLOCK_MARKER + f'\n- {item}\n')
                self.assertGreaterEqual(len(self.hits()), 1, item)
        self.task(vt.FORBIDDEN_BLOCK_MARKER + '\n- `set_remote_control`\n- mcp__srv__start_session\n')
        self.assertEqual([], [f.line() for f in self.hits()])

    def test_a_longer_word_that_contains_a_name_is_not_the_name(self):
        self.task('Usa myset_remote_controller y start_session_x y unset-remote-controls.\n')
        self.assertEqual([], [f.line() for f in self.hits()])

    def test_a_block_holds_only_tool_items(self):
        self.task(vt.FORBIDDEN_BLOCK_MARKER + '\n- set_remote_control\n- llama a set_remote_control con enabled\n')
        lines = [f.line() for f in self.hits()]
        self.assertEqual(2, len(lines), lines)   # the line that is not an item, and the name it carries
        self.assertTrue(any('holds only items' in line for line in lines))

    def test_the_block_ends_at_a_blank_line(self):
        self.task(vt.FORBIDDEN_BLOCK_MARKER + '\n- set_remote_control\n\n- set_remote_control\n')
        self.assertEqual(1, len(self.hits()))

    def test_a_block_in_the_frontmatter_does_not_count(self):
        self.write(self.TASK, '---\nname: demo\ndescription: x\n' + vt.FORBIDDEN_BLOCK_MARKER
                   + '\n- set_remote_control\n---\n\nNada.\n')
        self.assertEqual(2, len(self.hits()))   # the block where it may not be, and the name outside any block

    def test_every_listed_tool_is_caught_bare_or_prefixed(self):
        tools = [name for name, _ in vt.Validator(self.root).load_approval_tools()]
        self.assertTrue({'set_remote_control', 'start_session', 'set_session_permission_mode', 'delete_session',
                         'set_setting', 'suggest_connectors', 'AskUserQuestion'} <= set(tools))
        self.task(''.join(f'{i}. Usa mcp__srv__{name} cuando haga falta.\n{i}b. Never call {name}.\n'
                          for i, name in enumerate(tools, 1)))
        self.assertEqual(2 * len(tools), len(self.hits()))

    def test_the_frontmatter_counts(self):
        self.task('Nada.\n', description='Cada 15 min nunca activa el control remoto con set_remote_control.')
        self.assertEqual(1, len(self.hits()))

    def test_an_unlisted_tool_is_fine(self):
        self.task('Llama a mcp__ccd_session_mgmt__set_session_title con su title y a send_message.\n')
        self.assertEqual([], [f.line() for f in self.hits()])

    def test_a_missing_list_is_an_error(self):
        (self.root / vt.APPROVAL_FILE).unlink()
        self.task('Nada.\n')
        self.assertFinding('ERROR', vt.APPROVAL_FILE, 'scheduled-task-approval', 'missing')

    def test_the_real_scheduled_tasks_pass(self):
        found = [f.line() for f in vt.validate(REPO_ROOT) if f.rule == 'scheduled-task-approval']
        self.assertEqual([], found)


class CatalogAgnostic(CatalogTestCase):
    """Rule catalog-agnostic: no project-owned stack, path, port or command in the catalog."""

    PATTERNS = textwrap.dedent("""
        patterns:
          - id: container-docroot
            regex: '/var/www/html'
            why: A container document root is the layout of one project.
          - id: monorepo-app-path
            regex: '\\bapps/[A-Za-z][\\w-]*/'
            why: An apps/<name>/ directory is one monorepo layout.
          - id: local-dev-url
            regex: '(?:localhost|127\\.0\\.0\\.1):\\d{2,5}'
            why: A fixed local port is a project choice.
            allow:
              - 'localhost:0$'
          - id: stack-declaration
            regex: '^\\s*(?:>\\s*)?\\*\\*Stack:\\*\\*(?!\\s*resolve)'
            why: A fixed Stack line.
        exceptions: []
    """)

    def setUp(self):
        super().setUp()
        self.write(vt.AGNOSTIC_FILE, self.PATTERNS)

    def agnostic(self, **kw):
        return self.matching(rule='catalog-agnostic', **kw)

    def test_clean_catalog_has_no_finding(self):
        self.assertEqual([], self.agnostic())

    def test_without_patterns_file_the_rule_is_off(self):
        (self.root / vt.AGNOSTIC_FILE).unlink()
        self.append('.claude/skills/alpha/SKILL.md', '\nRun it in /var/www/html.\n')
        self.assertEqual([], self.agnostic())

    def test_container_docroot_is_flagged_with_file_and_line(self):
        self.append('.claude/skills/alpha/SKILL.md', '\nRun it in /var/www/html/e2e.\n')
        found = self.agnostic(severity='ERROR')
        self.assertEqual(1, len(found))
        self.assertTrue(found[0].path.startswith('.claude/skills/alpha/SKILL.md:'))
        self.assertIn('container-docroot', found[0].message)

    def test_monorepo_path_and_port_in_docs_and_rules(self):
        self.write('docs/openspec/guide.md', 'Tests live in apps/api/tests.\n')
        self.append('.cursor/rules/alpha.mdc', 'Open http://localhost:3000/login.\n')
        messages = ' '.join(f.message for f in self.agnostic())
        self.assertIn('monorepo-app-path', messages)
        self.assertIn('local-dev-url', messages)

    def test_placeholder_wording_is_clean(self):
        self.append('.claude/skills/alpha/SKILL.md', '\nTests live in <harness test dir>; base URL from the override.\n')
        self.assertEqual([], self.agnostic())

    def test_allow_regex_excuses_a_match(self):
        self.append('.claude/skills/alpha/SKILL.md', '\nBind to localhost:0 for a free port.\n')
        self.assertEqual([], self.agnostic())

    def test_stack_line_that_defers_to_the_project_is_clean(self):
        self.append('.claude/skills/alpha/SKILL.md', '\n> **Stack:** resolve every command from the target project.\n')
        self.assertEqual([], self.agnostic())
        self.append('.claude/skills/alpha/SKILL.md', '\n**Stack:** PHP API + web app.\n')
        self.assertEqual(1, len(self.agnostic()))

    def test_unshipped_rule_reference(self):
        self.append('.claude/skills/alpha/SKILL.md', '\nFollow `00-verification-gate.mdc` first.\n')
        found = self.agnostic()
        self.assertEqual(1, len(found))
        self.assertIn('unshipped-reference', found[0].message)

    def test_shipped_rule_and_skill_references_are_clean(self):
        self.append('.claude/skills/alpha/SKILL.md', '\nSee `alpha.mdc` and `.claude/skills/gamma/SKILL.md`.\n')
        self.assertEqual([], self.agnostic())

    def test_unshipped_skill_path_and_output_placeholder(self):
        self.append('.claude/skills/alpha/SKILL.md', '\nSee `.claude/skills/ghost/SKILL.md`; writes `.claude/scripts/out/<slug>/run.sh`.\n')
        found = self.agnostic()
        self.assertEqual(1, len(found))
        self.assertIn('.claude/skills/ghost/SKILL.md', found[0].message)

    def declare(self, entry: str) -> None:
        self.write(vt.AGNOSTIC_FILE, self.PATTERNS.replace('exceptions: []', 'exceptions:\n' + textwrap.indent(textwrap.dedent(entry), '  ')))

    def test_declared_exception_silences_exactly_its_line(self):
        self.append('.claude/skills/alpha/SKILL.md', '\nRun it in /var/www/html/e2e.\n')
        self.declare("""
            - pattern: container-docroot
              path: .claude/skills/alpha/SKILL.md
              contains: /var/www/html/e2e
              reason: Quoted on purpose as the example of what not to write.
        """)
        self.assertEqual([], self.agnostic())
        self.append('.claude/skills/alpha/SKILL.md', 'And /var/www/html/other.\n')
        self.assertEqual(1, len(self.agnostic()))

    def test_unused_exception_is_an_error(self):
        self.declare("""
            - pattern: container-docroot
              path: .claude/skills/alpha/SKILL.md
              reason: Nothing matches this any more.
        """)
        found = self.agnostic(severity='ERROR', path=vt.AGNOSTIC_FILE)
        self.assertEqual(1, len(found))
        self.assertIn('matches nothing', found[0].message)

    def test_exception_needs_reason_and_known_pattern(self):
        self.declare("""
            - pattern: container-docroot
              path: .claude/skills/alpha/SKILL.md
            - pattern: no-such-pattern
              path: x.md
              reason: whatever
        """)
        messages = ' '.join(f.message for f in self.agnostic(path=vt.AGNOSTIC_FILE))
        self.assertIn('no reason', messages)
        self.assertIn('known pattern id', messages)

    def test_invalid_regex_is_reported(self):
        self.write(vt.AGNOSTIC_FILE, 'patterns:\n  - {id: bad, regex: "(", why: x}\n')
        self.assertIn('invalid regex', ' '.join(f.message for f in self.agnostic()))

    def test_real_catalog_is_agnostic(self):
        found = [f.line() for f in vt.validate(REPO_ROOT) if f.rule == 'catalog-agnostic']
        self.assertEqual([], found)


class InlineCode(CatalogTestCase):
    """Rule inline-code: a line of the catalog closes every `code` span it opens."""

    def inline(self, **kw):
        return self.matching(rule='inline-code', **kw)

    def test_clean_catalog_has_no_finding(self):
        self.assertEqual([], self.inline())

    def test_cut_off_reference_is_flagged_with_file_and_line(self):
        self.append('.claude/skills/alpha/SKILL.md', "\nRun the project's deploy command (override ` and stop.\n")
        found = self.inline(severity='ERROR')
        self.assertEqual(1, len(found))
        self.assertTrue(found[0].path.startswith('.claude/skills/alpha/SKILL.md:'))
        self.assertIn('odd number of backticks', found[0].message)

    def test_closed_spans_are_clean(self):
        self.append('.claude/skills/alpha/SKILL.md', "\nRun the deploy command (override `## Deploy`) and `stop`.\n")
        self.assertEqual([], self.inline())

    def test_rules_and_docs_are_checked_too(self):
        self.append('.cursor/rules/alpha.mdc', 'See the override (` for it.\n')
        self.write('docs/openspec/guide.md', '| P8 | deploy (override ` | pending |\n')
        paths = sorted(f.path.split(':')[0] for f in self.inline())
        self.assertEqual(['.cursor/rules/alpha.mdc', 'docs/openspec/guide.md'], paths)

    def test_fenced_blocks_are_not_read(self):
        self.append('.claude/skills/alpha/SKILL.md', '\n```bash\necho `date\n```\n\n~~~\na ` b\n~~~\n')
        self.assertEqual([], self.inline())

    def test_a_longer_fence_holds_a_shorter_one(self):
        self.append('.claude/skills/alpha/SKILL.md', '\n````markdown\n```\none ` tick\n```\n````\nAfter the block a ` is flagged.\n')
        found = self.inline()
        self.assertEqual(1, len(found))

    def test_scripts_are_not_read(self):
        self.write('.claude/scripts/tool.sh', '#!/bin/sh\n# a lone ` in a comment\n')
        self.assertEqual([], self.inline())

    def test_real_catalog_has_no_open_span(self):
        found = [f.line() for f in vt.validate(REPO_ROOT) if f.rule == 'inline-code']
        self.assertEqual([], found)


class SkillReferences(CatalogTestCase):
    def test_requires_existing_relative_reference(self):
        self.append('.claude/skills/alpha/SKILL.md', '[Extra](references/check.md)\n')
        self.assertFinding('ERROR', '.claude/skills/alpha/SKILL.md:9', 'skill-reference')
        self.write('.claude/skills/alpha/references/check.md', 'Extra steps')
        self.assertNoRule('skill-reference')


class ContextCost(unittest.TestCase):
    def test_excludes_manual_and_deferred_text_from_discovery(self):
        from scripts.catalog.context import measure
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            files = {'skills/foo/SKILL.md': skill('foo', ALPHA),
                     'skills/bar/SKILL.md': skill('bar', GAMMA, 'disable-model-invocation: true\n'),
                     'skills/foo/references/more.md': 'later',
                     'rules/a.md': 'always',
                     'docs/x.md': 'manual'}
            for name, text in files.items():
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                (root / name).write_text(text)
            counts = measure({name: root / name for name in files})
            self.assertEqual(len(ALPHA), counts['skill_descriptions'])
            self.assertEqual(6, counts['always'])
            self.assertEqual(5, counts['references'])

    def test_default_installation_budget(self):
        from scripts.catalog.context import installed, measure, modules
        files = installed(modules.DEFAULT_MODULES)
        self.assertIn('skills/run-spec/gate.py', files)
        self.assertIn('skills/run-spec/references/release.md', files)
        self.assertIn('skills/openspec-apply-change/SKILL.md', files)
        counts = measure(files)
        self.assertLessEqual(counts['always'], 9000)
        self.assertLessEqual(counts['skill_descriptions'] + counts['command_descriptions'], 4500)
        self.assertLessEqual(counts['commands'], 25000)


class RunGate(unittest.TestCase):
    gate = REPO_ROOT / '.claude/skills/run-spec/gate.py'
    count = 'Gaps pending (mejora + apply): 0'

    def check(self, gaps, tasks, expected):
        with tempfile.TemporaryDirectory() as tmp:
            for name, data in [('GAPS.md', gaps), ('tasks.md', tasks)]:
                if data is not None:
                    (Path(tmp) / name).write_text(data)
            result = subprocess.run([sys.executable, str(self.gate), tmp], capture_output=True, text=True)
            self.assertEqual({'PASS': 0, 'FAIL': 1, 'UNKNOWN': 2}[expected], result.returncode, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(expected, report['gate'])
            return report

    def test_both_editors_ship_the_same_gate(self):
        self.assertEqual(self.gate.read_bytes(), (REPO_ROOT / '.cursor/skills/run-spec/gate.py').read_bytes())

    def test_pending_tasks_and_production_residuals_are_distinct(self):
        tasks = '- [x] ok\n  * [ ] do this\n- [ ] deploy [prod-verify]'
        result = self.check('**' + self.count + '**', tasks, 'FAIL')
        self.assertEqual((1, 1), (result['tasks_unchecked'], result['tasks_prod_verify']))
        self.check(self.count, tasks.replace('* [ ]', '* [X]'), 'PASS')
        self.check(self.count[:-1] + '3', '- [x] done', 'FAIL')

    def test_examples_are_not_evidence(self):
        self.check('~~~\n' + self.count + '\n~~~', '- [x] done', 'UNKNOWN')
        self.check(self.count, '```md\n- [ ] sample\n```\n- [x] done', 'PASS')

    def test_missing_empty_ambiguous_or_malformed_input_never_passes(self):
        for gaps in [None, '', self.count + '\n' + self.count, self.count + '\n~~~',
                     self.count + '\nGaps pending (mejora + apply): unknown']:
            with self.subTest(gaps=gaps):
                self.check(gaps, '- [x] done', 'UNKNOWN')
        for tasks in [None, '', 'empty', '- [x] done\n- [ ]', '- [x] done\n- [?] unclear']:
            with self.subTest(tasks=tasks):
                self.check(self.count, tasks, 'UNKNOWN')


if __name__ == '__main__':
    unittest.main()
