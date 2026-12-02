"""Subproject selectors never depend on the process working directory (change supervisor-subprojects).

A selector is the project's name or an absolute checkout path. A bare name used to be resolved by the directory
matcher against the process cwd, so it "matched" whenever the command ran inside the checkout, whatever the project.
Every selection case runs with the process cwd at the checkout root, in a folder inside it and in an unrelated
directory.
"""
import json
import os
import subprocess
import sys

from scripts.toolkit.tests.pieces import test_supervisor_lock as base
from scripts.toolkit.tests.pieces.test_supervisor_lock import ENTRY


class SelectorCwdTest(base.SubprojectBase):
    def setUp(self):
        super().setUp()
        self.repo_path = self.repo('demo-repo')
        self.inside = os.path.join(self.repo_path, 'app')
        os.makedirs(self.inside)
        self.elsewhere = self.mkdir('unrelated')

    def cwds(self):
        return (('checkout root', self.repo_path), ('folder inside it', self.inside),
                ('unrelated directory', self.elsewhere))

    def select(self, cwd):
        """{'selected': declaration or None} or {'refused': ValueError text}, with the interpreter's cwd at `cwd`."""
        r = self.module_run(f'''
import json, os
lock = load('supervisor_lock')
p = lock._module('projects').resolve({self.repo_path!r})
os.chdir({cwd!r})
try:
    print(json.dumps({{'selected': lock._module('subprojects').select_declaration(p)}}))
except ValueError as exc:
    print(json.dumps({{'refused': str(exc)}}))
''')
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def assert_everywhere(self, expected):
        for label, cwd in self.cwds():
            with self.subTest(cwd=label):
                self.assertEqual(self.select(cwd), expected)

    def test_a_foreign_bare_name_selector_is_not_inherited(self):
        self.configure({'editorial-acertijos': {'marketing': self.declaration(['marketing'])}})
        self.assert_everywhere({'selected': None})

    def test_a_foreign_bare_name_does_not_clash_with_this_repos_absolute_path(self):
        own = {'app-web': self.declaration(['app'])}
        self.configure({'editorial-acertijos': {'marketing': self.declaration(['marketing'])},
                        self.repo_path: own})
        self.assert_everywhere({'selected': own})

    def test_a_bare_name_equal_to_this_repo_still_selects_it(self):
        own = {'app-web': self.declaration(['app'])}
        self.configure({'demo-repo': own})
        self.assert_everywhere({'selected': own})

    def test_a_tilde_path_is_expanded_and_selects_by_directory(self):
        own = {'app-web': self.declaration(['app'])}
        os.symlink(self.repo_path, os.path.join(self.home, 'linked'))
        self.configure({'~/linked': own})
        self.assert_everywhere({'selected': own})

    def test_a_relative_path_is_not_a_path_selector(self):
        self.configure({'./demo-repo/app': {'app-web': self.declaration(['app'])},
                        'app': {'app-web': self.declaration(['app'])}})
        self.assert_everywhere({'selected': None})

    def test_a_name_and_an_absolute_path_for_this_repo_still_clash(self):
        self.configure({'demo-repo': {'app-web': self.declaration(['app'])},
                        self.repo_path: {'marketing': self.declaration(['marketing'])}})
        for label, cwd in self.cwds():
            with self.subTest(cwd=label):
                got = self.select(cwd)
                self.assertEqual(list(got), ['refused'])
                self.assertIn('several selectors match this repository', got['refused'])

    def test_the_cli_reports_no_subprojects_when_run_from_inside_the_checkout(self):
        plain = self.repo('plain-repo')
        self.configure({'editorial-acertijos': {'marketing': self.declaration(['marketing'])}})
        r = subprocess.run([sys.executable, ENTRY, 'project', '--dir', plain, '--subproject', 'nope'],
                           capture_output=True, text=True, env=self.env, timeout=60, cwd=plain)
        self.assertEqual(r.returncode, 2, r.stdout)
        self.assertNotIn('marketing', r.stderr)

    def test_a_repo_that_declares_nothing_keeps_the_legacy_output_from_inside_the_checkout(self):
        plain = self.repo('plain-repo')
        self.configure({'editorial-acertijos': {'marketing': self.declaration(['marketing'])}})

        def run(*args):
            return subprocess.run([sys.executable, ENTRY, *args, '--dir', plain], capture_output=True, text=True,
                                  env=self.env, timeout=60, cwd=plain)

        project = run('project', '--json')
        self.assertEqual(project.returncode, 0, project.stderr)
        self.assertNotIn('subproject', json.loads(project.stdout))
        self.assertNotIn('base_key', json.loads(project.stdout))
        self.assertEqual(run('acquire', '--session', 'local_x').returncode, 0)
        status = run('status')
        self.assertNotIn('subproject=', status.stdout)
        self.assertEqual(status.stderr, '')
