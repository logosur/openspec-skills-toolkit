"""Tests for global/scripts/lib/actions_launch_detect.py: which shell lines start a GitHub Actions run."""
import json
import os
import shutil
import sys
import tempfile
import unittest

from scripts.toolkit.paths import REPO_ROOT

LIB = str(REPO_ROOT / 'global/scripts/lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)
import actions_launch_detect as detect  # noqa: E402

LAUNCHES = [
    'gh workflow run app.yml --ref main',
    'gh -R o/r workflow run app.yml',
    'gh workflow run -R o/r app.yml',
    '/usr/bin/gh workflow run app.yml',
    'gh run rerun 123',
    'gh run rerun 123 --failed',
    'cd /tmp && gh workflow run app.yml',
    'gh api repos/o/r/actions/workflows/app.yml/dispatches -f ref=main',
    'gh api -X POST repos/o/r/actions/workflows/1/dispatches --input body.json',
    'gh api --method POST /repos/o/r/actions/runs/1/rerun',
    'gh api -X POST repos/o/r/actions/runs/1/rerun-failed-jobs',
    'gh api -X POST repos/o/r/actions/jobs/9/rerun',
    'gh api repos/o/r/dispatches -f event_type=go',
    'gh api "repos/$O/$R/actions/workflows/$ID/dispatches" -f ref=main',
    'curl -X POST https://api.github.com/repos/o/r/actions/workflows/1/dispatches -d @b',
    'timeout 60 gh workflow run app.yml',
    'env FOO=1 gh workflow run app.yml',
    'env -S "gh workflow run app.yml"',
    'FOO=1 nohup gh workflow run app.yml &',
    'bash -c "gh workflow run app.yml"',
    "bash -lc 'cd x && gh run rerun 1'",
    'eval "gh workflow run app.yml"',
    'for i in 1 2 3; do gh workflow run app.yml; done',
    'if true; then gh workflow run app.yml; fi',
    'while ! gh run rerun 1; do sleep 5; done',
    'launch() { gh workflow run app.yml; }; launch',
    'echo app.yml | xargs gh workflow run',
    'echo app.yml | xargs -I{} sh -c "gh workflow run {}"',
    'id=$(gh workflow run app.yml)',
    'echo "$(gh workflow run app.yml)"',
    'echo "started: `gh run rerun 4`"',
    'flock -w 60 /tmp/l gh workflow run app.yml',
    'flock /tmp/l -c "gh workflow run app.yml"',
    'watch -n 60 "gh run rerun 1"',
    'tmux new-session -d "gh workflow run app.yml"',
    "systemd-run --user gh workflow run app.yml",
    "~/.claude/scripts/heavy-job run --kind gate --label x -- gh workflow run app.yml",
    'GH=gh; $GH workflow run app.yml',
    '"${GH:-gh}" workflow run app.yml',
    '$TOOL workflow run app.yml',
    'CMD="workflow run"; gh $CMD app.yml',
    "bash <<'EOF'\ngh workflow run app.yml\nEOF",
    "cat <<'EOF' | bash\ngh workflow run app.yml\nEOF",
    'echo "gh workflow run app.yml" | sh',
    "cat > /tmp/actions-launch-none.sh <<'EOF'\ngh workflow run app.yml\nEOF\nbash /tmp/actions-launch-none.sh",
    "python3 -c \"import subprocess; subprocess.run(['gh', 'workflow', 'run', 'app.yml'])\"",
    "python3 - <<'EOF'\nimport os\nos.system('gh workflow run app.yml')\nEOF",
    "node -e \"require('child_process').execSync('gh workflow run app.yml')\"",
    "gh alias set go 'workflow run app.yml'",
    'git push && gh workflow run app.yml',
    'diff <(gh workflow run app.yml) /dev/null',
    'bash <<< "gh workflow run app.yml"',
    "python3 -c \"import os; os.execvp('gh', ['gh', 'workflow', 'run', 'app.yml'])\"",
    'A=(workflow run app.yml); gh "${A[@]}"',
    'f() { gh "$@"; }; f workflow run app.yml',
    'alias g=gh; g workflow run app.yml',
    "trap 'gh workflow run app.yml' EXIT",
    'command gh workflow run app.yml',
    '(gh workflow run app.yml)',
    'case x in x) gh workflow run app.yml;; esac',
]

NOT_LAUNCHES = [
    'ls', 'gh workflow list', 'gh workflow view app.yml --yaml', 'gh run list --workflow app.yml',
    'gh run view 1 --log-failed', 'gh run watch 1 --exit-status', 'gh run download 1', 'gh run cancel 1',
    'gh workflow run --help', 'gh help workflow run',
    'gh api repos/o/r/actions/runs', 'gh api repos/o/r/actions/workflows/1/runs?per_page=5',
    'gh api -X GET repos/o/r/actions/workflows/1/dispatches',
    'gh pr create --title x --body "run gh workflow run app.yml"',
    'echo gh workflow run app.yml', 'printf "%s\\n" "gh workflow run app.yml"',
    'grep -rn "gh workflow run" docs', "rg 'gh run rerun' .", 'git log --grep "gh workflow run"',
    'git commit -m "Document gh workflow run"',
    'git commit -m "Document \\`gh workflow run\\`"',
    "cat > doc.md <<'EOF'\nUse gh workflow run app.yml\n`gh run rerun 1`\nEOF",
    "gh pr create --body \"$(cat <<'EOF'\nIt ran `gh workflow run app.yml`\nEOF\n)\"",
    "python3 - <<'EOF'\nopen('doc.md', 'w').write('gh workflow run app.yml')\nEOF",
    'ls # gh workflow run app.yml',
    'curl -s https://api.github.com/repos/o/r/actions/runs',
    'bash /tmp/this-script-does-not-exist.sh',
    'gh workflow run "unterminated',
    '$TOOL status',
    'docker compose up workflow run',
    'f() { gh "$@"; }; f run list',
    'f() { gh "$@"; }; f run list; cat jobs/rerun.sh; echo "then gh workflow run"',
    'gh run view 1 | grep "gh workflow run"',
    'watch -n 5 "gh run list"',
    "trap 'rm -f /tmp/x' EXIT",
    'cat <<< "gh workflow run app.yml"',
]


class TableTest(unittest.TestCase):
    def test_every_way_of_starting_a_run_is_found(self):
        for command in LAUNCHES:
            with self.subTest(command=command):
                self.assertTrue(detect.find_launch(command, '/tmp'), command)

    def test_reading_and_mentioning_are_not_a_launch(self):
        for command in NOT_LAUNCHES:
            with self.subTest(command=command):
                self.assertIsNone(detect.find_launch(command, '/tmp'), command)


class FilesTest(unittest.TestCase):
    def setUp(self):
        self.dir = os.path.realpath(tempfile.mkdtemp(prefix='actions-detect-'))
        self.addCleanup(shutil.rmtree, self.dir, True)

    def write(self, name, text):
        path = os.path.join(self.dir, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w') as handle:
            handle.write(text)
        os.chmod(path, 0o755)
        return path

    def test_a_script_that_launches_is_found_however_it_is_called(self):
        self.write('go.sh', '#!/bin/bash\nset -e\ngh workflow run app.yml\n')
        self.write('outer.sh', '#!/bin/bash\n./go.sh\n')
        for command in ('./go.sh', 'bash go.sh', f'{self.dir}/go.sh', 'timeout 5 ./go.sh', 'source go.sh', '. ./go.sh',
                        './outer.sh', 'bash < go.sh', 'cat go.sh | bash', 'nohup setsid ./go.sh'):
            with self.subTest(command=command):
                hit = detect.find_launch(command, self.dir)
                self.assertTrue(hit, command)
        self.assertIn('go.sh', detect.find_launch('./go.sh', self.dir))
        self.assertTrue(detect.find_launch(f'cd {self.dir} && ./go.sh', '/'))

    def test_a_script_that_only_reads_or_that_is_only_read_passes(self):
        self.write('status.sh', '#!/bin/bash\ngh run list\n# gh workflow run app.yml\necho "gh workflow run app.yml"\n')
        self.write('go.sh', '#!/bin/bash\ngh workflow run app.yml\n')
        for command in ('./status.sh', 'cat go.sh', 'bash -n go.sh', 'grep gh go.sh', 'shellcheck go.sh'):
            with self.subTest(command=command):
                self.assertIsNone(detect.find_launch(command, self.dir))

    def test_only_the_subcommand_being_run_is_judged(self):
        self.write('ci.sh', '#!/bin/bash\ncase "$1" in\n  status) gh run list ;;\n  go) gh workflow run app.yml ;;\nesac\n')
        self.assertIsNone(detect.find_launch('./ci.sh status', self.dir))
        self.assertTrue(detect.find_launch('./ci.sh go', self.dir))

    def test_a_python_script_make_target_or_package_script_that_launches_is_found(self):
        self.write('go.py', "import subprocess\nsubprocess.run(\n    ['gh', 'workflow', 'run', 'app.yml'])\n")
        self.write('doc.py', "TEXT = 'gh workflow run app.yml'\nprint(TEXT)\n")
        self.write('Makefile', 'ship: check\n\t@gh workflow run app.yml\ncheck:\n\techo ok\nall: ship\n')
        self.write('package.json', json.dumps({'scripts': {'ship': 'gh workflow run app.yml', 'test': 'jest'}}))
        for command in ('python3 go.py', 'make ship', 'make all', 'npm run ship', 'yarn ship', 'pnpm run ship'):
            with self.subTest(command=command):
                self.assertTrue(detect.find_launch(command, self.dir), command)
        for command in ('python3 doc.py', 'make check', 'npm run test', 'npm test', 'make -n ship'):
            with self.subTest(command=command):
                self.assertIsNone(detect.find_launch(command, self.dir), command)

    def test_a_script_that_calls_itself_ends(self):
        self.write('loop.sh', '#!/bin/bash\n./loop.sh\n')
        self.assertIsNone(detect.find_launch('./loop.sh', self.dir))


class LauncherTest(unittest.TestCase):
    """The launcher is told apart from anything else that carries its name, and from one whose environment was changed."""

    def setUp(self):
        self.dir = os.path.realpath(tempfile.mkdtemp(prefix='actions-detect-'))
        self.addCleanup(shutil.rmtree, self.dir, True)
        self.launcher = os.path.join(self.dir, 'scripts', 'actions-launch')
        os.makedirs(os.path.dirname(self.launcher))
        with open(self.launcher, 'w') as handle:
            handle.write('#!/usr/bin/env python3\n')

    def scan(self, command):
        return detect.scan(command, self.dir, launcher=self.launcher)

    def test_the_launcher_is_seen_and_is_not_a_launch(self):
        for command in (f'{self.launcher} --workflow a.yml', f'python3 {self.launcher} --workflow a.yml',
                        f'cd /tmp && timeout 900 {self.launcher} --workflow a.yml', f'bash -c "{self.launcher} --workflow a.yml"'):
            with self.subTest(command=command):
                found = self.scan(command)
                self.assertEqual((found.launch, len(found.launchers)), (None, 1))
                self.assertEqual(found.launchers[0].args, ['--workflow', 'a.yml'])
                self.assertEqual(found.launchers[0].changed, [])

    def test_a_changed_environment_is_reported(self):
        for command in (f'HOME=/tmp/x {self.launcher} --workflow a.yml', f'env PATH=/tmp/x {self.launcher} --workflow a.yml',
                        f'export CLAUDE_TOOLKIT_CONFIG_DIR=/tmp/x; {self.launcher} --workflow a.yml',
                        f'env -u CLAUDE_CODE_SESSION_ID {self.launcher} --workflow a.yml',
                        f'unset CLAUDE_CODE_SESSION_ID; {self.launcher} --workflow a.yml',
                        f'env -i {self.launcher} --workflow a.yml'):
            with self.subTest(command=command):
                self.assertTrue(self.scan(command).launchers[0].changed, command)
        self.assertEqual(self.scan(f'SUPERVISOR_LOCK_HOME=/tmp/x {self.launcher} --workflow a.yml').launchers[0].changed,
                         ['SUPERVISOR_LOCK_HOME'])
        self.assertEqual(self.scan(f'FOO=1 {self.launcher} --workflow a.yml').launchers[0].changed, [])

    def test_another_file_with_its_name_is_judged_by_what_it_runs(self):
        fake = os.path.join(self.dir, 'actions-launch')
        with open(fake, 'w') as handle:
            handle.write('#!/bin/bash\ngh workflow run a.yml\n')
        found = self.scan('bash ./actions-launch')
        self.assertTrue(found.launch)
        self.assertEqual(found.launchers, [])


if __name__ == '__main__':
    unittest.main()
