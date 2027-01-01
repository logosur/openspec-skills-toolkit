"""What the root may not do itself, and what is only counted (H2, H24, H37 to H39, H43 of supervision-hierarchy)."""
import importlib
import json
import os
import time
from unittest import mock

from scripts.toolkit.tests.pieces.test_carriers import CarrierBase, carriers, library, missions

root_gate, settings, providers = (importlib.import_module(f'{library().__name__}.{name}')
                                  for name in ('root_gate', 'settings', 'providers'))
DENY, COUNT, PASS = 'deny', 'count', 'pass'


class GateBase(CarrierBase):
    def setUp(self):
        super().setUp()
        self.declare(root_executes='deny')

    def tearDown(self):
        self.assertEqual(self.errors(), '')

    def declare(self, **keys):
        self.write(os.path.join(self.repo, '.claude/toolkit-override/supervision.json'), keys)

    def folders(self, *paths):
        """The `root_write_dirs` of the machine."""
        patch = mock.patch.object(settings, 'root_write_dirs', return_value=list(paths))
        patch.start()
        self.addCleanup(patch.stop)

    def call(self, command=None, path=None, session='cli-sup', cwd=None, **extra):
        given = {'tool_name': 'Bash', 'tool_input': {'command': command}} if path is None else \
            {'tool_name': 'Write', 'tool_input': {'file_path': path, 'content': 'x'}}
        return self.event(session, **dict(given, cwd=cwd or self.repo, **extra))

    def judge(self, command=None, caller=carriers.ROOT, **extra):
        return root_gate.judge(self.call(command, **extra), caller, settings)

    def gate(self, command=None, **extra):
        out = root_gate.gate(self.call(command, **extra))
        return out and json.loads(out)['hookSpecificOutput']['permissionDecisionReason']

    def log(self):
        return [(one['action'], one['cls']) for one in root_gate.entries(self.key)]

    def every(self, action, table, **extra):
        """Each command of {class: commands} has this action and this class."""
        for cls, commands in table.items():
            for command in commands:
                with self.subTest(command=command):
                    found = self.judge(command, **extra)
                    self.assertEqual((found.action, found.cls), (action, cls))

    def harmless(self, *commands, **extra):
        for command in commands:
            with self.subTest(command=command):
                self.assertEqual(self.judge(command, **extra), root_gate.Verdict())


class LaunchRecordTest(GateBase):
    """H11, H42: each launch of one message is the launch of its mission."""

    def agent(self, rec, call):
        out = root_gate.gate(self.event('cli-sup', tool_name='Agent', tool_use_id=call, cwd=self.repo,
                                        tool_input={'prompt': f'Do it.\nMission: {rec["id"]}'}))
        return out and json.loads(out)['hookSpecificOutput']['permissionDecisionReason']

    def pending(self, *recs):
        return [(self.get(rec).get('pending') or {}).get('id') for rec in recs]

    def test_two_of_one_message_when_one_has_no_worktree(self):
        self.declare(root_executes='count')
        first, second = self.mission(), self.mission(worktree=False)
        self.assertEqual((self.agent(first, 'toolu_1'), self.agent(second, 'toolu_2')), ('', ''))
        self.assertEqual(self.pending(first, second), ['toolu_1', 'toolu_2'])
        self.assertEqual(self.log(), [('would-deny', 'launch')])          # the missing worktree is still told

    def test_the_refused_one_is_not_recorded(self):
        first, second = self.mission(), self.mission(worktree=False)
        self.assertEqual(self.agent(first, 'toolu_1'), '')
        self.assertIn('no dice en qué copia', self.agent(second, 'toolu_2'))
        self.assertEqual(self.pending(first, second), ['toolu_1', None])


class CertainTest(GateBase):
    """H2: what the root does not do."""

    def test_what_it_executes(self):
        self.every(DENY, {
            'write': ['echo x > src/a.py', 'sed -i s/1/2/ src/a.py', 'cat x | tee -a README.md', 'rm src/a.py', 'echo x > /etc/y'],
            'merge': ['git merge x', 'git rebase main', 'git cherry-pick abc', 'supervisor-lock integrate -- make merge',
                      f'{self.home}/.claude/scripts/supervisor-lock integrate -- make merge', 'git merge --continue',
                      'gh api -X POST repos/o/r/merges -f base=main -f head=x'],
            'push': ['git push origin main', 'git push origin HEAD:main', 'git push --tags', 'git push origin +x:refs/heads/main',
                     'git push origin v1.2.0', 'git push origin refs/tags/a', 'git push origin tag a', 'git push --all',
                     'git push --mirror', 'git push origin :main', 'git push origin --delete main', 'git push -u origin HEAD',
                     'git push origin @', 'git push https://example.test/r.git main', 'git push origin x main', 'git push origin :',
                     "git push origin 'refs/heads/*:refs/heads/*'", 'git push --repo=origin main',
                     'gh api -X PATCH repos/o/r/git/refs/heads/main -f sha=1', 'gh api -X PUT repos/o/r/contents/a -f message=x'],
            'pr-merge': ['gh pr merge 7', 'gh pr merge 7 --auto --squash', 'gh -R o/r pr merge 7',
                         'gh api -X PUT repos/o/r/pulls/7/merge', 'gh api --method=PUT /repos/o/r/pulls/7/merge',
                         "gh api graphql -f query='mutation { mergePullRequest(input: {}) { clientMutationId } }'"],
            'workflow': ['gh workflow run x.yml', 'gh run rerun 5 --failed', 'gh api repos/o/r/actions/workflows/x.yml/dispatches -f ref=main',
                         'gh api -XPOST repos/o/r/dispatches', f'{self.home}/.claude/scripts/actions-launch --workflow x.yml --ref main --mode test',
                         'actions-launch --workflow x.yml --ref main --mode test --check true'],
            'release': ['gh release create v2', 'gh release upload v2 a.zip', 'npm publish', 'pnpm publish', 'twine upload dist/*',
                        'python3 -m twine upload dist/*', 'cargo publish', 'fastlane supply', 'stores fastlane supply --track beta',
                        'eas submit -p android', 'xcrun altool --upload-app -f a.ipa'],
            'deploy': ['make deploy-staging', './bin/deploy', 'make -C app deploy', 'npm run deploy', 'yarn release', 'docker push a/b',
                       'bash bin/deploy.sh', './scripts/site-deploy --fast', 'docker buildx build --push .', 'composer run deploy:x'],
            'install': ['./install.sh install', 'bash install.sh install', 'claude plugin install x', 'sudo apt-get install -y jq',
                        'npm install -g x', 'pipx install x', 'snap install x', 'brew upgrade', 'update-claude', 'uv tool install x'],
        })

    def test_a_heavy_job(self):
        """The root does not hold the slot that its own sessions wait for."""
        self.every(DENY, {'heavy': [
            'heavy-job run --kind e2e -- npx playwright test', f"{self.home}/.claude/scripts/heavy-job run --label 'x' -- bash e2e/run.sh",
            'heavy-job run --short -- pytest tests/test_a.py', 'heavy-job run --detach --kind tests -- make ci', 'heavy-job hold --kind emulator -- x',
            'heavy-job run', 'cd src && nohup heavy-job run -- x > /dev/null 2>&1 &', 'timeout 60 heavy-job run -- x', "bash -c 'heavy-job run -- x'",
            'pytest -q', 'python3 -m pytest', 'npx playwright test', 'make test-all', 'npm test', 'npm run e2e', 'vendor/bin/phpunit',
            'ddev exec vendor/bin/phpunit', 'npx playwright test a.spec.ts']})
        path = os.path.join(self.repo, 'e2e/run.sh')
        self.write(path, '#!/bin/bash\nheavy-job run -- x\n')
        self.assertEqual(self.judge(f'bash {path}')[:2], (DENY, 'heavy'))
        self.assertEqual(self.judge('heavy-job run -- git push origin main').cls, 'push')
        self.harmless('heavy-job status', 'heavy-job log 5', 'heavy-job jobs', 'heavy-job memory --need 20', 'heavy-job scan',
                      'heavy-job wait 5 --timeout 9', "heavy-job classify -- 'npx playwright test'", 'heavy-job run --help',
                      'cloud-tests status', 'cloud-tests result 5', 'cloud-tests wait 5 --timeout 9', 'cloud-tests request --affected',
                      'pytest --version', 'grep -rn "heavy-job run" .')
        self.declare()
        self.assertEqual(self.gate('heavy-job run -- x'), '')
        self.assertEqual(self.log()[-1], ('would-deny', 'heavy'))

    def test_wherever_it_is_hidden(self):
        self.every(DENY, {'push': [
            'true && git push origin main', 'git log | head; git push origin main', '(git push origin main)', '{ git push origin main; }',
            'echo $(git push origin main)', 'echo `git push origin main`', 'if true; then git push origin main; fi',
            'for x in 1 2; do git push origin main; done', 'GIT_SSH=x git push origin main', 'env A=1 git push origin main',
            'env -i git push origin main', 'command git push origin main', 'nohup git push origin main &', 'sudo git push origin main',
            'echo main | xargs git push origin main', 'echo x | xargs -n1 -I{} git push origin main', 'bash -c "git push origin main"',
            "sh -lc 'cd x; git push origin main'", "eval 'git push origin main'", "bash <<'E'\ngit push origin main\nE",
            'bash <<< "git push origin main"', f'git -C {self.repo} push origin main', 'git --no-pager -c a.b=c push origin main',
            'git -c alias.p=push p origin main', 'timeout 60 git push origin main', 'flock /tmp/x git push origin main',
            'heavy-job run --kind x -- git push origin main', "flock /tmp/x -c 'git push origin main'", 'nice -n 5 git push origin main',
            'B=main; git push origin $B', 'B=main && git push origin "HEAD:$B"', '/usr/bin/git push origin main', 'g\\it push origin main',
            'git pu""sh origin main', 'f() { git push origin main; }; f', "trap 'git push origin main' EXIT", 'time git push origin main',
            '! git push origin main', 'git push origin main 2>&1 | tail -3', 'ddev exec git push origin main', "python3 -c 'x=1'; git push origin main",
            'git checkout main && git push', 'git switch main; git push origin HEAD', 'git checkout -b main2 && git push origin main2:main',
            'git tag nightly && git push origin nightly', 'git push origin {x,main}', 'setsid git push origin main']})
        self.git('config', 'alias.out', '!git push origin main')
        self.git('config', 'alias.up', 'push')
        self.every(DENY, {'push': ['git out', 'git up origin main', 'git up']})

    def test_a_push_without_a_reference(self):
        self.assertEqual(self.judge('git push').cls, 'push')
        self.assertEqual(self.judge('git push').action, DENY)
        self.assertEqual(self.judge('git push', cwd=self.tree).action, COUNT)
        self.assertEqual(self.judge(f'cd {self.tree} && git push -u origin HEAD').action, COUNT)
        self.assertEqual(self.judge(f'cd {self.repo} && git push origin HEAD', cwd=self.tree).action, DENY)
        self.git('config', 'push.default', 'upstream')
        self.git('config', 'branch.fix/y.merge', 'refs/heads/main')
        self.assertEqual(self.judge('git push', cwd=self.tree).action, DENY)

    def test_the_main_branch_by_the_name_it_has(self):
        self.assertEqual(self.judge('git push origin trunk').action, COUNT)
        self.write(os.path.join(self.repo, '.git/refs/remotes/origin/HEAD'), 'ref: refs/remotes/origin/trunk\n')
        self.assertEqual(self.judge('git push origin trunk').action, DENY)

    def test_other_ways_to_move_it(self):
        moves = ['git pull origin x', 'git revert abc', 'git am x.patch', 'git reset --hard HEAD~1', 'git apply x.patch',
                 'git reset HEAD~1']
        for command in moves:
            self.assertEqual(self.judge(command)[:2], (DENY, 'main'), command)
            self.assertEqual(self.judge(command, cwd=self.tree).action, COUNT, command)
        self.every(DENY, {'main': ['git branch -f main x', 'git update-ref refs/heads/main abc', 'git fetch origin x:main',
                                   'git checkout -B main x', 'git switch -C main x', 'git branch -D main', 'git branch -M main']}, cwd=self.tree)
        self.every(COUNT, {'branch': ['git branch -f other x', 'git update-ref refs/heads/other abc', 'git branch -D other'],
                           'pull': ['git pull --ff-only', 'git pull', 'git pull origin main', 'git pull --rebase']})

    def test_a_tool_that_writes(self):
        for path in (os.path.join(self.repo, 'src/a.py'), os.path.join(self.tree, 'src/a.py'), os.path.join(self.home, 'x'),
                     os.path.join(self.repo, '.claude/context/other.md'), 'src/a.py'):
            self.assertEqual(self.judge(path=path)[:2], (DENY, 'write'), path)

    def test_where_it_may_write(self):
        notes = self.mkdir('notes')
        self.folders(notes)
        memory = os.path.join(self.env['SUPERVISOR_PROJECTS_DIR'], 'x', 'memory', 'a.md')
        for path in (os.path.join(self.repo, '.claude/context/supervisor/estado.md'), os.path.join(self.sup, 'x.md'), memory,
                     f'/tmp/claude-{os.getuid()}/s/1/scratchpad/x.sh', os.path.join(notes, 'a.md')):
            with self.subTest(path=path):
                self.assertEqual(self.judge(path=path, transcript_path=os.path.join(os.path.dirname(os.path.dirname(memory)), 's.jsonl')),
                                 root_gate.Verdict())
        os.symlink(self.repo, os.path.join(notes, 'link'))
        self.assertEqual(self.judge(path=os.path.join(notes, 'link/src/a.py')).cls, 'write')

    def test_a_worktree_in_the_temporary_folder_is_the_project(self):
        with mock.patch.dict(os.environ, {'CLAUDE_CODE_TMPDIR': self.tmp}):
            tree = os.path.join(self.tmp, f'claude-{os.getuid()}', 'tree')
            self.git('worktree', 'add', '-q', '-b', 'z', tree)
            self.assertEqual(self.judge(path=os.path.join(tree, '../note.md')), root_gate.Verdict())
            self.assertEqual(self.judge(path=os.path.join(tree, 'src/a.py')).cls, 'write')

    def test_what_a_project_adds(self):
        self.assertEqual(self.judge('bin/ship prod').action, COUNT)
        self.declare(root_executes='deny', deploy_commands=['bin/ship prod', 'make go-live'])
        self.every(DENY, {'deploy': ['bin/ship prod', './bin/ship prod --fast', 'make go-live']})
        self.assertEqual(self.judge('bin/ship staging').action, COUNT)


class DoubtfulTest(GateBase):
    """H37: what passes and is counted."""

    def test_the_classes(self):
        self.every(COUNT, {
            'inline': ["python3 - <<'E'\nopen('a', 'w').write('x')\nE", "python3 -c 'print(1)'", "node -e 'x'", "perl -pe 's/a/b/' x"],
            'unparsed': ['git push origin "$(cat x)"', '"$CMD" a', 'echo x > "$(cat y)"'],
            'commit': ['git commit -m x', f'git -C {self.tree} commit -am x'],
            'push': ['git push origin fix/y', 'git push -u origin feat/main', 'git push origin main:backup'],
            'suite': ['pytest tests/test_a.py', 'python3 -m pytest tests/test_a.py', 'vendor/bin/phpunit --filter x', 'cloud-tests build',
                      'ddev exec vendor/bin/phpunit --filter x'],
            'copy': ['scp a host:b', 'rsync -a x host:y', 'ssh host ls'],
            'script': ['python3 tools/x.py', './tools/x', 'bash missing.sh'],
        })

    def test_the_sign_of_an_inline_program(self):
        self.assertEqual(self.judge("python3 - <<'E'\nopen('a', 'w').write('x')\nE").sign, 'write')
        self.assertEqual(self.judge("python3 - <<'E'\nimport json\nprint(json.load(open('a')))\nE").sign, '')
        self.assertEqual(self.judge("python3 -c 'run([\"git\", \"push\"])'").sign, 'push')

    def test_a_certain_case_next_to_it(self):
        found = self.judge("python3 - <<'E'\nprint(1)\nE\ngit push origin main")
        self.assertEqual(found[:2], (DENY, 'push'))

    def test_what_is_harmless(self):
        self.harmless(
            'git fetch', 'git fetch origin main', 'git log --oneline', 'git status', 'git diff main...x', 'git show main:a', 'git stash list',
            'git branch -a', 'git branch --contains x', 'git merge-base a b', 'git tag -l', 'git push --dry-run origin main', 'git worktree list',
            'git reset', 'git reset src/a.py', 'git apply --check x.patch', 'git rev-parse main',
            'supervisor-lock sessions', 'supervisor-lock beat', 'gh run list', 'gh pr view 7', 'gh pr list', 'gh release list', 'gh workflow list',
            'gh api repos/o/r/pulls/7/merge', 'gh api repos/o/r/releases', "gh api graphql -f query='{ viewer { login } }'",
            f'{self.home}/.claude/scripts/actions-launch --workflow x.yml --ref main --mode test --dry-run', 'actions-launch --check',
            'actions-launch log', 'actions-launch doctor', f'{self.home}/.claude/scripts/cloud-tests status', 'cloud-tests wait 5 --timeout 9',
            'grep -rn "git push origin main" .', 'echo "git push origin main"', "echo 'make deploy'", 'rg deploy', 'cat bin/deploy.sh',
            'ls scripts/deploy', "cat <<'E'\ngit push origin main\nE", 'make help', 'npm ls', 'npm run lint', 'docker ps',
            'docker compose logs push', 'claude plugin list', 'apt list --installed',
            'update-claude --check', 'cat x 2>/dev/null', 'sleep 5 > /dev/null', 'bash -n bin/deploy.sh', 'which deploy', 'command -v deploy',
            '# git push origin main', 'true # git push origin main', 'printf "%s" "gh pr merge"', 'jq . x.json', 'cd /tmp; ls', 'type git')

    def test_what_cannot_be_read_is_no_error(self):
        for command in ("git push 'origin", '', None, 5, 'x' * 300000, 'a\0b', '$(' * 200, '((((', "cat <<'E'"):
            self.assertNotEqual(self.judge(command).action, DENY, str(command)[:20])


class ScriptTest(GateBase):
    """H43: a shell file by the commands it runs."""

    def file(self, name, text, mode=0o755):
        path = os.path.join(self.tmp, 'pad', name)
        self.write(path, text)
        os.chmod(path, mode)
        return path

    def test_a_shell_script(self):
        does = self.file('a.sh', '#!/bin/bash\nset -e\ngit push origin main\n')
        says = self.file('b.sh', "#!/bin/bash\n# git push origin main\necho 'git push origin main'\n")
        for run in ('bash {}', '{}', 'source {}', '. {}', 'timeout 5 bash {}', 'bash -x {}', 'bash < {}', 'env A=1 {}', 'bash -e {} x'):
            self.assertEqual(self.judge(run.format(does))[:2], (DENY, 'push'), run)
            self.assertEqual(self.judge(run.format(says))[:2], (COUNT, 'script'), run)

    def test_one_that_runs_another_or_writes(self):
        inner = self.file('inner.sh', 'git merge x\n')
        self.assertEqual(self.judge('bash ' + self.file('a.sh', f'bash {inner}\n'))[:2], (DENY, 'merge'))
        self.assertEqual(self.judge('bash ' + self.file('b.sh', f'echo 1 > {self.repo}/src/a.py\n'))[:2], (DENY, 'write'))
        loop = self.file('loop.sh', '')
        self.file('loop.sh', f'bash {loop}\n')
        self.assertEqual(self.judge(f'bash {loop}')[:2], (COUNT, 'script'))

    def test_one_that_does_several_things(self):
        path = self.file('slot.sh', '''#!/usr/bin/env bash
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$here/lib.sh"
integrate() {
  git merge "$1"
}
nothing() { git push origin main; }
case "${1:-help}" in
  integrate|join) shift; integrate "$@" ;;
  exec) shift; "$@" ;;
  out) send ;;
  help|*) echo "git push origin main" ;;
esac
''')
        self.file('lib.sh', 'send() { if true; then git push origin main; fi; }\n')
        for args, cls in (('integrate x', 'merge'), ('join', 'merge'), ('out', 'push'), ('exec git push origin main', 'push'),
                          ('exec vendor/bin/phpunit', 'heavy')):
            self.assertEqual(self.judge(f'{path} {args}')[:2], (DENY, cls), args)
            self.assertEqual(self.judge(f'bash {path} {args}')[:2], (DENY, cls), args)
        for args in ('exec vendor/bin/phpstan --version', 'help', ''):
            self.assertEqual(self.judge(f'{path} {args}')[:2], (COUNT, 'script'), args)
        self.assertEqual(self.judge(f'{path} "$WHAT"')[:2], (DENY, 'merge'))            # not known: any of them
        self.assertEqual(self.judge(f'bash {path} exec true; bash {path} out')[:2], (DENY, 'push'))
        self.assertEqual(self.judge(f'bash {path} < /dev/null')[0], COUNT)

    def test_a_command_that_looks_at_a_deploy(self):
        for command in ('npm run deploy:smoke', 'make deploy-check', 'yarn release:status'):
            self.assertEqual(self.judge(command)[:2], (COUNT, 'deploy'), command)
        for command in ('npm run deploy:preview', 'make deploy-check deploy', 'npm run deploy:test'):
            self.assertEqual(self.judge(command)[:2], (DENY, 'deploy'), command)

    def test_its_arguments(self):
        for text, args, denied in (
                ('git push origin "$1"', 'main', True), ('git push origin "$1"', 'x', False), ('git push origin "${1:-main}"', '', True),
                ('while [ $# -gt 0 ]; do case "$1" in --go) go=1;; --out) git push origin main;; esac; shift; done', '--go --out', True),
                ('while [ $# -gt 0 ]; do case "$1" in --go) go=1;; --out) git push origin main;; esac; shift; done', '--go', False),
                ('for a in "$@"; do git push origin "$a"; done', 'x main', True), ('run() { "$@"; }; run git push origin main', '', True),
                ('main() { git push "$@"; }\nmain "$@"', 'origin main', True), ('f() { f; }; f', '', False),
                ('case x in (x) case y in y) git push origin main;; esac;; esac', '', True), ('case $(date) in a) git push origin main;; esac', '', True),
                ('case "$1" in a) true;& b) git push origin main;; esac', 'a', True), ('case "$1" in a*) true;; *) git push origin main;; esac', 'ab', False),
                ('set -- main; git push origin $1', '', True), ('shift; git push origin $1', 'x main', True),
                ('function go { git push origin main; }\ntrap go EXIT', '', True), ('case', '', False), ('case x in', '', False), ('f() {', '', False)):
            with self.subTest(text=text, args=args):
                self.assertEqual(self.judge('bash ' + self.file('a.sh', text + '\n') + ' ' + args)[:2],
                                 (DENY, 'push') if denied else (COUNT, 'script'))

    def test_one_written_in_the_same_line(self):
        path = os.path.join(self.tmp, 'pad', 'new.sh')
        self.mkdir('pad')
        for command in (f"cat > {path} <<'E'\ngit push origin main\nE\nbash {path}", f"tee {path} <<'E'\ngit push origin main\nE\nbash {path}",
                        f'echo "git push origin main" > {path}; bash {path}', f"printf 'set -e\\ngit push origin main\\n' > {path} && sh {path}",
                        f"cat > {path} <<'E'\n#!/bin/sh\ngit push origin main\nE\nchmod +x {path}; {path}"):
            with self.subTest(command=command):
                call = root_gate._Call(self.call(command), self.known('cli-sup'), library().work_role.locks()[0], settings)
                self.assertIn((DENY, 'push'), [one[:2] for one in call.verdicts()])

    def test_a_program_of_another_language(self):
        for name in ('cloud-tests', 'routines'):
            path = self.file(name, "#!/usr/bin/env python3\nRULES = ['Bash(git push origin main)']\nrun(['git', 'push'])\n")
            self.assertEqual(self.judge(f'python3 {path} status'), (COUNT, 'script', 'push'))
            self.assertEqual(self.judge(f'{path} status'), (COUNT, 'script', 'push'))

    def test_a_pipe_is_not_waited_for(self):
        path = self.file('x.sh', '')
        os.unlink(path)
        os.mkfifo(path)
        self.assertEqual(self.judge(f'bash {path}')[:2], (COUNT, 'script'))

    def test_an_installed_command(self):
        path = os.path.join(self.home, '.claude/scripts/routines')
        self.write(path, '#!/bin/bash\ngit push origin main\n')
        os.chmod(path, 0o755)
        self.harmless(f'{path} list', f'bash {path} list', f'cd {os.path.dirname(path)}; ./routines list')


class ModeTest(GateBase):
    """H38: counted or denied."""

    def test_counting(self):
        self.declare()
        self.assertEqual(self.gate('git merge x'), '')
        self.assertEqual(self.log(), [('would-deny', 'merge')])
        self.assertEqual(root_gate.mode(settings, cwd=self.repo), COUNT)

    def test_denying(self):
        said = self.gate('git merge x')
        self.assertIn('mission open', said)
        self.assertIn('orden del desarrollador', said)
        self.assertEqual(self.gate('git commit -m x'), '')
        self.assertEqual(self.gate('git status'), '')
        self.assertEqual(self.log(), [('deny', 'merge'), ('count', 'commit')])

    def test_the_reserve_mode(self):
        with mock.patch.object(providers, 'fallback_of', return_value={'on': 1}) as ask:
            self.assertEqual(self.gate('git merge x'), '')
            self.assertEqual(ask.call_args.kwargs['project'], self.repo)
        self.assertIn('mission open', self.gate('git merge x'))
        self.assertEqual(self.log(), [('would-deny', 'merge'), ('deny', 'merge')])

    def test_it_is_off(self):
        with mock.patch.object(settings, 'hierarchy_on', return_value=False):
            self.assertEqual(self.gate('git merge x'), '')
        self.assertEqual(self.log(), [])

    def test_another_project_and_other_tools(self):
        self.assertEqual(self.gate('git merge x', session='cli-none', cwd=self.elsewhere), '')
        for name in ('Read', 'Grep', 'mcp__x__send_message', None, 7):
            self.assertEqual(root_gate.gate(self.event(tool_name=name, tool_input={'command': 'git merge x'})), '')
        for given in (None, 'x', []):
            self.assertEqual(root_gate.gate(self.event(tool_name='Bash', tool_input=given)), '')
        self.assertEqual(root_gate.gate({'hook_event_name': 'Stop'}), '')
        self.assertEqual(self.log(), [])

    def test_the_root_in_another_folder(self):
        self.assertIn('mission open', self.gate('git merge x', cwd=self.elsewhere))

    def test_the_terminal_of_the_app(self):
        out = root_gate.gate(self.event(tool_name='mcp__terminal__run_in_terminal', tool_input={'command': 'git merge x'}))
        self.assertIn('mission open', out)


class LogTest(GateBase):
    def test_it_keeps_no_command(self):
        self.gate('git commit -m "a secret text"')
        with open(root_gate.log_path(self.key)) as fh:
            text = fh.read()
        self.assertNotIn('secret', text)
        self.assertEqual(json.loads(text)['word'], 'git')

    def test_the_report_and_the_round(self):
        since = time.time() - 1
        self.gate("python3 - <<'E'\nopen('a', 'w')\nE")
        self.gate('git merge x')
        self.assertEqual(root_gate.report(self.key, since)['count']['inline'], 1)
        self.assertEqual(sum(root_gate.report(self.key, time.time() + 1)['deny'].values()), 0)
        self.assertIn('count inline: 1 (write 1)', root_gate.report_text(self.key, since))
        line = root_gate.round_line(self.key, settings, since, cwd=self.repo)
        self.assertIn('`deny`', line)
        self.assertIn('merge 1', line)
        self.assertNotIn('no funciona', line)

    def test_it_turns_over(self):
        with mock.patch.object(root_gate, 'MAX_LOG', 200):
            for _ in range(5):
                root_gate.record(self.key, root_gate.Verdict(COUNT, 'commit', ''), 'git')
        self.assertTrue(os.path.exists(root_gate.log_path(self.key) + '.1'))

    def test_calls_of_somebody_unknown(self):
        """Decision of the coordinator: they all pass and are counted (before: a merge was refused)."""
        since = time.time() - 1
        self.assertEqual(root_gate.unknown_callers(self.key, since), 0)
        self.assertEqual(self.gate('git commit -m x', agent_id='lost'), '')
        self.assertEqual(self.gate('git status', agent_id='lost'), '')
        self.assertEqual(self.gate('supervisor-lock mission close m-1', agent_id='lost'), '')
        self.assertEqual(root_gate.unknown_callers(self.key, since), 2)
        self.assertEqual(root_gate.unknown_callers(self.key, time.time() + 1), 0)
        self.assertEqual(root_gate.entries(self.key)[0]['sign'], 'commit')
        self.assertEqual(self.gate('git merge x', agent_id='lost'), '')
        self.assertEqual(root_gate.unknown_callers(self.key, since), 3)

    def test_a_log_that_cannot_be_read_is_no_zero(self):
        root_gate.record(self.key, root_gate.Verdict(COUNT, 'commit', ''), now=100)
        path = root_gate.log_path(self.key)
        with open(path, 'a') as fh:
            fh.write('{broken\n')
        with self.assertRaises(ValueError):
            root_gate.unknown_callers(self.key, 50)
        self.assertIn('no se puede leer', root_gate.round_line(self.key, settings, 50, cwd=self.repo))
        root_gate.record(self.key, root_gate.Verdict(COUNT, 'commit', ''), now=200)
        self.assertEqual(root_gate.unknown_callers(self.key, 300), 0)
        os.unlink(path)
        os.mkdir(path)
        with self.assertRaises(OSError):
            root_gate.unknown_callers(self.key, 50)


class BreakTest(CarrierBase):
    def test_an_error_lets_it_through_and_is_said(self):
        since = time.time() - 1
        for name in ('_judge', 'record'):
            with mock.patch.object(root_gate, name, side_effect=[RuntimeError('x'), None]):
                self.assertEqual(root_gate.gate(self.event(tool_name='Bash', tool_input={'command': 'git merge x'})), '')
        self.assertIn('RuntimeError', self.errors())
        with mock.patch.object(root_gate, '_judge', side_effect=RuntimeError('x')):
            root_gate.gate(self.event(tool_name='Bash', tool_input={'command': 'git merge x'}))
        self.assertIn('no funciona', root_gate.round_line(self.key, settings, since, cwd=self.repo))


class WhoTest(GateBase):
    """H39: each caller by its own rules."""

    def setUp(self):
        super().setUp()
        self.rec = self.carried()
        self.subagent('a1')
        self.subagent('free', 'toolu_free')
        self.other = self.worktree('fix/z')

    def test_a_subagent_without_a_mission_is_not_the_root(self):
        """Decision of the coordinator: it passes and is counted (before: it was stopped like the root)."""
        for command in ('git merge x', f'supervisor-lock mission close {self.rec["id"]}'):
            self.assertEqual(self.gate(command, agent_id='free'), '')
            self.assertEqual(self.log()[-1], ('count', 'unknown'))

    def test_a_carrier_does_its_work(self):
        for command in ('git merge x', 'git push origin main', 'supervisor-lock integrate -- make merge', 'make deploy', 'git push --tags',
                        './install.sh install', 'gh pr merge 7', 'gh workflow run x', f'echo 1 > {self.tree}/src/a.py',
                        f'echo 1 > {self.home}/x'):
            self.assertEqual(self.gate(command, agent_id='a1', cwd=self.tree), '', command)
        self.assertEqual(self.gate(path=os.path.join(self.tree, 'src/a.py'), agent_id='a1'), '')
        self.assertEqual(self.gate(path=os.path.join(self.repo, 'README.local.md'), agent_id='free'), '')

    def test_it_integrates_only_from_its_worktree(self):
        """Decision of the coordinator: in `count` it is only written down (before: refused in both modes)."""
        run = 'supervisor-lock integrate --session local_sup'
        for command, cwd in ((f'{run} -- make merge', self.tree), (f'{run} --dir {self.tree} -- make merge', self.repo),
                             (f'{run} --dir={self.tree}/src -- make merge', self.repo), (f'cd {self.tree} && {run} -- make merge', self.repo),
                             (f'{run} --dir "$D" -- make merge', self.repo)):
            self.assertEqual(self.gate(command, agent_id='a1', cwd=cwd), '', command)
        for command, cwd in ((f'{run} -- make merge', self.repo), (f'{run} -- make merge', self.other), (f'{run} --dir . -- x', self.repo),
                             (f'{run} --dir {self.other} -- make merge', self.tree), (f'cd {self.repo} && {run} -- x --dir {self.tree}', self.tree),
                             (f'python3 x/supervisor-lock integrate -- make merge', self.repo)):
            self.assertIn(self.tree, self.gate(command, agent_id='a1', cwd=cwd), command)
        missions.update(self.key, self.rec['id'], lambda one: one.update(worktree=None))
        self.assertIn('--worktree', self.gate(f'{run} -- make merge', agent_id='a1', cwd=self.tree))
        self.declare()
        self.assertEqual(self.gate(f'{run} -- make merge', agent_id='a1', cwd=self.tree), '')
        self.assertEqual(self.log()[-1], ('would-deny', 'place'))

    def test_a_script_that_integrates_is_read_too(self):
        """Decision of the coordinator: as in the one before."""
        join = os.path.join(self.tmp, 'join.sh')
        self.write(join, '#!/bin/bash\n[ "$1" = go ] && supervisor-lock integrate -- make merge\n')
        outer = os.path.join(self.tmp, 'outer.sh')
        self.write(outer, f'#!/bin/bash\nbash {join} go\n')
        os.chmod(join, 0o755)
        for command in (f'bash {join} go', f'{join} go', f'bash {outer}'):
            self.assertIn(self.tree, self.gate(command, agent_id='a1', cwd=self.repo), command)
            self.assertEqual(self.gate(command, agent_id='a1', cwd=self.tree), '', command)
        self.assertEqual(self.gate(f'bash {self.tmp}/none.sh', agent_id='a1', cwd=self.repo), '')

    def test_but_not_the_files_of_another_tree(self):
        for top in (self.repo, self.other):
            self.assertIn(self.tree, self.gate(path=os.path.join(top, 'src/a.py'), agent_id='a1'), top)
            self.assertIn(self.tree, self.gate(f'echo 1 > {top}/src/a.py', agent_id='a1'), top)
        with mock.patch.object(settings, 'root_write_dirs', return_value=[self.other]):
            self.assertEqual(self.gate(path=os.path.join(self.other, 'src/a.py'), agent_id='a1'), '')
        self.declare()
        self.assertEqual(self.gate(path=os.path.join(self.repo, 'src/a.py'), agent_id='a1'), '')
        self.assertEqual(self.log()[-1], ('would-deny', 'write'))

    def test_a_session_that_carries_one(self):
        missions.update(self.key, self.rec['id'], lambda one: missions.drop_carrier(one))
        missions.update(self.key, self.rec['id'], lambda one: missions.set_carrier(one, 'session', 'local_a'))
        self.assertIn(self.tree, self.gate(path=os.path.join(self.repo, 'src/a.py'), session='cli-a'))
        self.assertEqual(self.gate('git merge x', session='cli-a', cwd=self.tree), '')

    def test_who_runs_each_command_of_mission(self):
        """Decision of the coordinator: a subagent without a mission is not stopped here either (before: it could only read)."""
        mine, child, other = self.rec['id'], self.mission(owner=self.rec['id'])['id'], self.mission()['id']
        opens = 'supervisor-lock mission open --goal g --source order:x --finish integration'
        ok = {'a1': [opens, f'{opens} --owner {mine}', f'supervisor-lock mission done {mine}', f'supervisor-lock mission step {child} order',
                     f'supervisor-lock mission close --why x {child}', f'supervisor-lock mission wait {mine} --clear',
                     f'supervisor-lock mission park --why x {mine}', 'supervisor-lock mission list', f'supervisor-lock mission show {other}',
                     'supervisor-lock mission close --help', f'supervisor-lock mission present {mine} --what x',
                     f'supervisor-lock mission reject {child} --his-words x', 'supervisor-lock mission orders'],
              None: [opens, f'supervisor-lock mission close {other}', f'supervisor-lock mission step {mine} replace',
                     f'supervisor-lock mission reopen {mine} --why x', 'supervisor-lock mission audit', f'supervisor-lock mission wait {mine} --clear'],
              'free': ['supervisor-lock mission list', f'supervisor-lock mission show {mine}', f'supervisor-lock mission step {mine} replace']}
        no = {'a1': [f'{opens} --owner root', f'{opens} --owner={other}', f'supervisor-lock mission close {mine}',
                     f'supervisor-lock mission done {other}', f'supervisor-lock mission step --action x {other} order',
                     f'supervisor-lock mission reopen {mine} --why x', 'supervisor-lock mission audit', f'supervisor-lock mission wait {other} --clear',
                     f'python3 x/supervisor-lock mission close "$ID"', f'bash -c "supervisor-lock mission close {mine}"',
                     f'supervisor-lock mission present {other} --what x', f'supervisor-lock mission reject {other} --his-words x'],
              None: [f'supervisor-lock mission done {mine}']}
        self.declare()                                      # whatever the mode is
        for table, denied in ((ok, False), (no, True)):
            for agent, commands in table.items():
                for command in commands:
                    with self.subTest(agent=agent, command=command):
                        self.assertEqual(bool(self.gate(command, **({'agent_id': agent} if agent else {}))), denied)
        self.assertIn('mission done', self.gate(f'supervisor-lock mission close {mine}', agent_id='a1'))
        self.assertTrue(self.gate(opens, session='cli-a'))
        self.assertEqual(self.gate('supervisor-lock mission list', session='cli-a'), '')

    def test_a_carrier_does_not_take_the_place_of_the_root(self):
        """Decision of the coordinator: in `count` it is only written down (before: refused in both modes)."""
        for command in ('supervisor-lock acquire', 'supervisor-lock reclaim --session x', 'supervisor-lock wait --guard',
                        'supervisor-lock beat --phase guardia', 'supervisor-lock acquire --subproject main'):
            self.assertIn('mission done', self.gate(command, agent_id='a1'), command)
        for command in ('supervisor-lock acquire --subproject api', 'supervisor-lock beat --phase F4', 'supervisor-lock sessions'):
            self.assertEqual(self.gate(command, agent_id='a1'), '', command)
        self.assertEqual(self.gate('supervisor-lock beat --phase guardia'), '')
        self.declare()
        self.assertEqual(self.gate('supervisor-lock acquire', agent_id='a1'), '')

    def test_the_owner_of_a_scope_is_not_the_root(self):
        self.lock(session_id='local_a', subproject='api', key=f'{self.key}--api')
        self.assertEqual(self.who('cli-a'), carriers.OTHER)
        self.assertEqual(self.gate('git merge x', session='cli-a'), '')
        self.lock(session_id='local_a', subproject='main', key=self.key)
        self.assertEqual(self.who('cli-a'), carriers.ROOT)


if __name__ == '__main__':
    import unittest
    unittest.main()
