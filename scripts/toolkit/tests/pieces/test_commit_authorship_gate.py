"""Tests for global/hooks/commit-authorship-gate (PreToolUse gate: commits and PRs carry only the developer's name).

The hook runs as a subprocess with synthetic JSON on stdin. HOME points into a temp dir, and the repository used to
reuse messages is a throwaway `git init` created by the test itself; the hook only reads the command text (and, for a
reused message, runs `git log -1` in that repository).
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from scripts.toolkit.paths import REPO_ROOT

HOOK = str(REPO_ROOT / 'global/hooks/commit-authorship-gate')
TERMINAL = 'mcp__terminal__run_in_terminal'
ATTRIBUTION = 'Co-Authored-By: Some Tool <noreply@example.test>'


class GateCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix='authorship-gate-')
        cls.home = os.path.join(cls.tmp, 'home')
        os.makedirs(os.path.join(cls.home, '.claude', 'rules'))
        cls.env = dict(os.environ, HOME=cls.home, COMMIT_AUTHORSHIP_GATE_STATE=os.path.join(cls.tmp, 'state'),
                       GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)
        cls.repo = os.path.join(cls.tmp, 'repo')
        os.makedirs(cls.repo)
        ident = dict(cls.env, GIT_AUTHOR_NAME='T', GIT_AUTHOR_EMAIL='t@example.test', GIT_COMMITTER_NAME='T',
                     GIT_COMMITTER_EMAIL='t@example.test')
        subprocess.run(['git', 'init', '-q', cls.repo], check=True, env=ident)
        for message in ('clean message', 'with a trailer\n\n' + ATTRIBUTION):
            subprocess.run(['git', '-C', cls.repo, 'commit', '-q', '--allow-empty', '-m', message], check=True, env=ident)
        subprocess.run(['git', '-C', cls.repo, 'tag', 'tagged', 'HEAD'], check=True, env=ident)
        subprocess.run(['git', '-C', cls.repo, 'tag', 'clean', 'HEAD~1'], check=True, env=ident)
        cls.clean_file = os.path.join(cls.tmp, 'clean.txt')
        cls.dirty_file = os.path.join(cls.tmp, 'dirty.txt')
        with open(cls.clean_file, 'w') as handle:
            handle.write('fix the thing\n')
        with open(cls.dirty_file, 'w') as handle:
            handle.write('fix the thing\n\n' + ATTRIBUTION + '\n')

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_hook(self, command=None, tool='Bash', cwd=None, raw=None, tool_input=None):
        if raw is None:
            raw = json.dumps({'tool_name': tool, 'cwd': cwd or self.tmp,
                              'tool_input': tool_input if tool_input is not None else {'command': command}})
        proc = subprocess.run([sys.executable, HOOK], input=raw, capture_output=True, text=True, env=self.env,
                              timeout=30)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout) if proc.stdout.strip() else None

    def denied(self, command=None, **kw):
        out = self.run_hook(command, **kw)
        self.assertIsNotNone(out, 'not denied: %r' % command)
        self.assertEqual(out['hookSpecificOutput']['permissionDecision'], 'deny')
        return out['hookSpecificOutput']['permissionDecisionReason']

    def passes(self, command=None, **kw):
        out = self.run_hook(command, **kw)
        self.assertIsNone(out, 'denied: %r -> %s' % (command, out and out['hookSpecificOutput']['permissionDecisionReason']))

    def each_denied(self, commands, **kw):
        for command in commands:
            with self.subTest(command=command):
                self.denied(command, **kw)

    def each_passes(self, commands, **kw):
        for command in commands:
            with self.subTest(command=command):
                self.passes(command, **kw)


class TestTools(GateCase):
    def test_every_shell_tool_is_checked(self):
        for tool in ('Bash', 'Monitor', TERMINAL, 'mcp__other__run_in_terminal'):
            with self.subTest(tool=tool):
                self.denied('git commit --no-verify -m x', tool=tool)

    def test_other_tools_are_not_shell_calls(self):
        for tool in ('Read', 'mcp__terminal__read_terminal', 'Agent', 'mcp__mailsrv__get_message'):
            with self.subTest(tool=tool):
                self.passes('git commit --no-verify -m x', tool=tool)

    def test_payloads_that_cannot_be_parsed_fail_open(self):
        for raw in ('{not json', '[1]', 'null', '"x"', '{"tool_name": "Bash"}', '{"tool_name": "Bash", "tool_input": "x"}',
                    '{"tool_name": "Monitor", "tool_input": {"ws": {"url": "wss://example.test"}}}',
                    '{"tool_name": "Bash", "tool_input": {"command": ["git"]}}', '{"tool_name": 7}',
                    '{"tool_name": "Bash", "cwd": 5, "tool_input": {"command": "ls"}}'):
            with self.subTest(raw=raw):
                self.passes(None, raw=raw)

    def test_an_unbalanced_command_does_not_break_the_gate(self):
        for command in ('git commit -m "unterminated', "git commit -m 'x", 'git commit -m $(', 'git commit -m `',
                        'git commit <<', 'git commit -m "$(cat <<\'EOF\'\nbody'):
            with self.subTest(command=command):
                self.run_hook(command)


class TestHooksAndIdentity(GateCase):
    def test_skipping_the_hooks(self):
        self.each_denied((
            'git commit --no-verify -m x', 'git commit -n -m x', 'git commit -nm x', 'git commit -an -m x',
            'git commit -m x -n', 'git push --no-verify', 'git merge --no-verify topic', 'git -C . commit --no-verify',
            'sudo git commit --no-verify', 'command git commit -n -m x', 'timeout 5 git commit --no-verify',
        ))

    def test_hooks_path_overrides(self):
        self.each_denied((
            'git -c core.hooksPath=/dev/null commit -m x', 'git -c core.hookspath=/tmp/h commit -m x',
            'git -c core.hooksPath=.githooks commit -m x', 'git --config-env=core.hooksPath=HOOKS commit -m x',
            'git --config-env core.hooksPath=HOOKS commit -m x', 'git config core.hooksPath /dev/null',
            'git config --local core.hooksPath ""', 'git config --unset core.hooksPath',
            'git config --global --unset-all core.hooksPath',
        ))

    def test_git_config_environment_that_can_carry_either(self):
        self.each_denied((
            'GIT_CONFIG_COUNT=1 GIT_CONFIG_KEY_0=core.hooksPath GIT_CONFIG_VALUE_0=/dev/null git commit -m x',
            'GIT_CONFIG_COUNT=1 git commit -m x', 'GIT_CONFIG_PARAMETERS="\'core.hooksPath=/dev/null\'" git commit -m x',
            'export GIT_CONFIG_COUNT=1', 'env GIT_CONFIG_KEY_0=user.name git commit -m x',
            'GIT_CONFIG_COUNT=1 make release',
        ))

    def test_committing_as_someone_else(self):
        self.each_denied((
            'GIT_AUTHOR_NAME=x git commit -m m', 'GIT_AUTHOR_EMAIL=x@example.test git commit -m m',
            'GIT_COMMITTER_NAME=x git commit -m m', 'export GIT_COMMITTER_EMAIL=x@example.test',
            'export A=1 GIT_AUTHOR_NAME=x', 'declare -x GIT_AUTHOR_NAME=x', 'env GIT_AUTHOR_NAME=x git commit -m m',
            'env -i GIT_AUTHOR_NAME=x git commit -m m', 'sudo GIT_AUTHOR_NAME=x git commit -m m',
            'GIT_AUTHOR_NAME=x make release', 'GIT_AUTHOR_NAME=x npm run release', 'FOO=1 GIT_COMMITTER_NAME=x ./release.sh',
            'cd x && GIT_AUTHOR_NAME=x git commit -m m', 'bash -c "GIT_AUTHOR_NAME=x git commit -m m"',
            "sh -lc 'export GIT_AUTHOR_NAME=x; git commit -m m'", 'eval "GIT_AUTHOR_NAME=x git commit -m m"',
            'echo $(GIT_AUTHOR_NAME=x git commit -m m)', 'xargs env GIT_AUTHOR_NAME=x git commit -m m',
            'git commit --author="X <x@example.test>" -m m', 'git commit --author "X <x@example.test>" -m m',
            'git -c user.name=x commit -m m', 'git -c user.email=x@example.test commit -m m',
            'git -c USER.NAME=x commit -m m', 'git config user.name x', 'git config --global user.email x@example.test',
            'git config --add user.name x', 'git config --unset user.name', 'git config set user.name x',
        ))

    def test_wrappers_that_run_git(self):
        self.each_denied((
            'heavy-job run --kind test --label x -- git commit --no-verify -m m',
            'port-lease exec -- env GIT_AUTHOR_NAME=x git commit -m m', 'find . -exec git commit --no-verify -m m ;',
            'echo m | xargs -I{} git commit --no-verify -m {}',
        ))

    def test_reading_or_using_the_normal_settings_passes(self):
        self.each_passes((
            'git commit -m "normal message"', 'git config user.name', 'git config --get user.email',
            'git config --global --get user.name', 'git config --list', 'git config core.hooksPath',
            'git config --get core.hooksPath', 'git config core.hooksPath .githooks', 'git push -n',
            'git push --dry-run', 'git log --author=someone', 'git log --author "Some One" --oneline',
            'git shortlog -sn --author=x', 'GIT_CONFIG_GLOBAL=/dev/null git init demo',
            'GIT_CONFIG_NOSYSTEM=1 git status', 'GIT_DIR=.git git status', 'GIT_AUTHOR_DATE=2026-01-01 git status',
            'git -c core.editor=true commit -m x', 'git -c commit.gpgsign=false commit -m x',
        ))


class TestMentionsAreNotExecution(GateCase):
    DOC = 'Set GIT_AUTHOR_NAME=x or GIT_COMMITTER_EMAIL=y, then git commit --no-verify, git -c core.hooksPath=/dev/null.'

    def test_heredoc_that_only_writes_text(self):
        self.each_passes((
            "cat >> note.md <<'EOF'\n%s\nEOF" % self.DOC,
            "cat > notes/rule.md <<EOF\n# Rule\n%s\nCo-Authored-By is never allowed.\nEOF" % self.DOC,
            "tee docs/authorship.md <<'EOF'\n%s\nEOF\ngit add docs/authorship.md" % self.DOC,
            "python3 - <<'EOF'\nprint('GIT_AUTHOR_NAME=x git commit --no-verify')\nEOF",
            "cat <<'EOF'\n%s\nEOF" % self.DOC,
        ))

    def test_quoted_text_of_harmless_commands(self):
        self.each_passes((
            'echo "GIT_AUTHOR_NAME=x git commit --no-verify"', "printf '%s\\n' 'GIT_COMMITTER_EMAIL=x git commit -n'",
            'echo "git -c core.hooksPath=/dev/null commit"', "echo 'git config user.name x' >> notes.txt",
            'grep -rn "GIT_AUTHOR_NAME=" docs/', "grep -rn -- '--no-verify' .", 'rg "GIT_CONFIG_COUNT" src',
            "sed -n '1,5p' <<'EOF'\n%s\nEOF" % self.DOC,
            'git commit -m "docs: GIT_AUTHOR_NAME=x and --no-verify are denied by the gate"',
            'git commit -m "explain git -c core.hooksPath=/dev/null and git config user.name x"',
            'git log --grep="GIT_AUTHOR_NAME=" --oneline', "git log --grep='--no-verify'",
            'python3 -c "print(\'GIT_AUTHOR_NAME=x git commit --no-verify\')"',
        ))

    def test_a_shell_reading_the_heredoc_is_still_checked(self):
        self.denied("bash <<'EOF'\nGIT_AUTHOR_NAME=x git commit -m m\nEOF")
        self.denied("sh <<EOF\ngit commit --no-verify -m m\nEOF")

    def test_attribution_words_in_files_that_nobody_commits(self):
        self.each_passes((
            "cat >> note.md <<'EOF'\nNever write Co-Authored-By trailers.\nEOF",
            "cat > rules.md <<'EOF'\nCo-Authored-By is forbidden.\nEOF\ngit add rules.md",
            'echo "Co-Authored-By" | grep -c authored', 'git log --grep "Co-authored-by" --oneline',
            'git show HEAD | grep -i co-authored-by', 'grep -rn "noreply@anthropic.com" docs/',
        ))


class TestAttributionInTexts(GateCase):
    def test_inline_texts(self):
        self.each_denied((
            'git commit -m "x" -m "%s"' % ATTRIBUTION, 'git commit -m "feat: a\n\nCo-authored-by: A <a@example.test>"',
            "git commit -m 'Generated with Claude Code'", 'git commit -m "fix 🤖"',
            'git tag -a v1 -m "Co-Authored-By: x"', 'git notes add -m "Assisted-by: x"',
            'gh pr create --title t --body "Co-Authored-By: x"', 'gh pr create --body "Generated with [Claude Code]"',
            'gh issue comment 3 --body "Claude-Session: abc"', 'gh release create v1 --notes "noreply@anthropic.com"',
            'gh api repos/o/r/issues -X POST -f body="Co-Authored-By: x"',
            'gh api repos/o/r/issues -XPOST --raw-field body="Co-Authored-By: x"',
            'git merge topic -m "Co-Authored-By: x"', 'git revert HEAD -m 1 --no-edit -m "Co-Authored-By: x"',
        ))

    def test_heredoc_texts(self):
        self.each_denied((
            "git commit -F - <<'EOF'\nfix\n\n%s\nEOF" % ATTRIBUTION,
            "git commit -m \"$(cat <<'EOF'\nfix\n\n%s\nEOF\n)\"" % ATTRIBUTION,
            "gh pr create --title t --body-file - <<'EOF'\nbody\n%s\nEOF" % ATTRIBUTION,
            "cat > /tmp/msg.txt <<'EOF'\nfix\n%s\nEOF\ngit commit -F /tmp/msg.txt" % ATTRIBUTION,
            "cat > msg.txt <<'EOF'\nfix\n%s\nEOF\ngit commit -F msg.txt" % ATTRIBUTION,
        ))

    def test_piped_texts(self):
        self.denied('echo "fix\n%s" | git commit -F -' % ATTRIBUTION)
        self.denied('printf "%%s" "Co-Authored-By: x" | gh pr create --body-file -')

    def test_message_files(self):
        self.denied('git commit -F %s' % self.dirty_file)
        self.denied('git commit --file=%s' % self.dirty_file)
        self.denied('gh pr create --title t --body-file %s' % self.dirty_file)
        self.denied('git tag -a v1 -F %s' % self.dirty_file)
        self.denied('git commit -F dirty.txt', cwd=self.tmp)
        self.denied('cd %s && git commit -F dirty.txt' % self.tmp, cwd='/')
        self.passes('git commit -F %s' % self.clean_file)
        self.passes('gh pr create --title t --body-file %s' % self.clean_file)

    def test_message_read_through_a_substitution(self):
        self.denied('git commit -m "$(cat %s)"' % self.dirty_file)
        self.denied('git commit -m "$(cat -- %s)"' % self.dirty_file)
        self.denied('git commit -m "$(< %s)"' % self.dirty_file)
        self.denied('git commit -m `cat %s`' % self.dirty_file)
        self.denied('git commit -m "$(cat dirty.txt)"', cwd=self.tmp)
        self.denied('gh pr create --body "$(cat %s)"' % self.dirty_file)
        self.passes('git commit -m "$(cat %s)"' % self.clean_file)

    def test_clean_texts_pass(self):
        self.each_passes((
            'git commit -m "fix: handle the empty case"', "git commit -F - <<'EOF'\nfix: x\n\nbody\nEOF",
            "git commit -m \"$(cat <<'EOF'\nfix: x\nEOF\n)\"", 'gh pr create --title t --body "Adds a gate"',
            'git tag -a v1 -m "release"', 'gh api repos/o/r/issues -X POST -f body="plain"',
            'gh pr view 3 --json body', 'gh api repos/o/r/pulls', 'git log --format=%B -1',
        ))


class TestHardenedForms(GateCase):
    """Other forms of attribution, and the usual ones written so that a plain pattern does not see them. Invisible and
    look-alike characters are written as escapes so that this file shows what each test hides."""

    def test_sign_off_written_by_and_authored_by_an_ai(self):
        self.each_denied((
            'git commit -m "fix" -m "Signed-off-by: Claude"', 'git commit -m "fix" -m "Signed-off-by: Claude <c@example.test>"',
            'git commit -m "fix" -m "Signed-off-by: Anthropic Bot"', 'git commit -m "fix" -m "Signed-off-by: an AI"',
            'git commit -m "fix" -m "signed off by: claude"', 'git commit -m "Written by Claude"',
            'git commit -m "Written by Claude Code."', 'git commit -m "fix\n\nWritten by: Claude Opus 4"',
            'git commit -m "Authored by Claude"', 'git commit -m "fix" -m "Authored-by: Claude <c@example.test>"',
            'git commit -m "Written by an AI"', 'git commit -m "Written by AI."', 'git commit -m "Authored by Anthropic"',
            'git commit -m "Written by Claude and reviewed by me"', 'gh pr create --title t --body "Written by Claude"',
            "git commit -F - <<'EOF'\nfix\n\nSigned-off-by: Claude\nEOF",
        ))

    def test_generated_with_any_run_of_whitespace(self):
        self.each_denied((
            'git commit -m "Generated  with Claude Code"', 'git commit -m "Generated\twith Claude Code"',
            'git commit -m "Generated with Claude Code"', 'git commit -m "Generated by　Claude"',
            'git commit -m "Generated with  [Claude Code]"', 'git commit -m "Generated with Claude"',
            'gh pr create --body "Generated by Anthropic tooling"',
        ))

    def test_invisible_characters_inside_the_words(self):
        self.each_denied((
            'git commit -m "Co​-Authored-By: x"', 'git commit -m "Co-Auth‌ored-By: x"',
            'git commit -m "Co-Authored‍-By: x"', 'git commit -m "Co⁠Authored-By: x"',
            'git commit -m "Co-Author﻿ed-By: x"', 'git commit -m "Co­-Authored-By: x"',
            'git commit -m "Co-Authored‮-By: x"', 'git commit -m "Assisted‎-by: x"',
            'git commit -m "Generated​with Claude"', 'git commit -m "Signed-off-by: Cl⁣aude"',
            'git commit -m "x@ noreply@anthrop​ic.com"', 'git commit -m "Claude⁦-Session: abc"',
            'git commit -m "CoㅤAuthored-By: x"', 'git commit -m "Co-Authored‑By: x"',
        ))

    def test_look_alike_letters_and_compatibility_forms(self):
        self.each_denied((
            'git commit -m "Сo-Authored-By: x"',            # Cyrillic capital Es
            'git commit -m "Co-Аuthored-By: x"',            # Cyrillic capital A
            'git commit -m "Co-Authоred-By: x"',            # Cyrillic small o
            'git commit -m "Cο-Authored-By: x"',            # Greek small omicron
            'git commit -m "Ｃｏ-Ａuthored-By: x"',  # fullwidth letters
            'git commit -m "\U0001d402o-Authored-By: x"',        # mathematical bold capital C
            'git commit -m "Signed-off-by: Сlаude"',   # Cyrillic Es and a
            'git commit -m "Generated with Сlaude Code"', 'git commit -m "Written by Clаude"',
            'git commit -m "Generated with Cʟaude"',        # Latin small capital L
            'git commit -m "Co-Authored-By: x" -m "noreply@аnthropic.com"',
            'git commit -m "Co‐Authored-By: x"',            # Unicode hyphen
            'git commit -m "Signed-off-by: CIaude"',             # capital I for l
        ))

    def test_shell_quoting_inside_the_words(self):
        self.each_denied((
            'git commit -m "Co""-Authored-By: x"', "git commit -m 'Co'\"-Authored\"'-By: x'",
            'git commit -m Co\\-Authored-By:\\ x',
        ))

    def test_hidden_forms_in_files_and_reused_messages(self):
        path = os.path.join(self.tmp, 'hidden.txt')
        with open(path, 'w', encoding='utf-8') as handle:
            handle.write('fix\n\nSigned-off-by: Clаude\n')
        self.denied('git commit -F %s' % path)
        self.denied("cat > m.txt <<'EOF'\nfix\n\nWritten by Claude.\nEOF\ngit commit -F m.txt", cwd=self.tmp)

    def test_topic_mentions_and_own_sign_off_pass(self):
        self.each_passes((
            'git commit -m "Add the Claude API client"', 'git commit -m "Explain how Claude reviews pull requests"',
            'git commit -m "Clean up worktrees created by Claude Code sessions"',
            'git commit -m "Parse files written by Claude sessions"', 'git commit -m "fix" -m "Written by hand"',
            'git commit -m "Authored by the developer"', 'git commit -s -m "fix: handle the empty case"',
            'git commit -m "fix" -m "Signed-off-by: Some One <some.one@example.test>"',
            'git commit -m "fix" -m "Signed-off-by: Ai Weiwei Fan <fan@example.test>" -m "Reviewed-by: Kai"',
            'git commit -m "fix" -m "Signed-off-by: Claude Shannon <cs@example.test>"',
            'git commit -m "docs: the authorship gate folds look-alike letters"',
            'git commit -m "Generated the fixtures with a script"', 'gh pr create --title t --body "Adds Anthropic SDK pins"',
            'git commit -m "Исправить ошибку"',
            'git commit -m "Διόρθωση σφάλματος"',
            'git commit -m "Corrige la importación de López"',
            'git commit -m "Add the robot emoji parser for Claude outputs"',
        ))

    def test_mentions_outside_a_published_text_still_pass(self):
        self.each_passes((
            'echo "Signed-off-by: Claude"', "cat > note.md <<'EOF'\nWritten by Claude is denied by the gate.\nEOF",
            'grep -rn "Generated  with" docs/',
        ))


class TestReusedMessages(GateCase):
    def test_reusing_a_message_with_attribution_is_denied(self):
        for command in ('git commit -C HEAD', 'git commit -c HEAD', 'git commit -C tagged', 'git commit --reuse-message=HEAD',
                        'git commit --reuse-message HEAD', 'git commit --reedit-message=tagged', 'git commit -aC HEAD',
                        'git commit --amend --no-edit', 'git commit --amend --no-edit --reset-author',
                        'git commit --no-edit --amend', 'git -C %s commit -C HEAD' % self.repo):
            with self.subTest(command=command):
                reason = self.denied(command, cwd=self.repo if 'git -C' not in command else self.tmp)
                self.assertIn('reuses the message', reason)

    def test_reusing_a_clean_message_passes(self):
        for command in ('git commit -C clean', 'git commit -c clean', 'git commit --reuse-message=clean',
                        'git commit -C HEAD~1', 'git commit --amend -m "new message"', 'git commit --amend -F %s' % self.clean_file):
            with self.subTest(command=command):
                self.passes(command, cwd=self.repo)

    def test_the_lookup_fails_open(self):
        self.passes('git commit -C nosuchrev', cwd=self.repo)
        self.passes('git commit -C HEAD', cwd=self.tmp)  # not a repository
        self.passes('git commit -C "$REV"', cwd=self.repo)
        self.passes('git commit --amend --no-edit', cwd=self.tmp)

    def test_amend_with_a_message_of_its_own_does_not_read_the_old_one(self):
        self.passes('git commit --amend --no-edit -m "own message"', cwd=self.repo)


class TestFileTools(GateCase):
    def test_settings_that_turn_attribution_on(self):
        path = os.path.join(self.tmp, 'proj', '.claude', 'settings.json')
        self.denied(tool='Write', tool_input={'file_path': path, 'content': json.dumps({'includeCoAuthoredBy': True})})
        self.denied(tool='Write', tool_input={'file_path': path, 'content': json.dumps({'attribution': {'commit': 'x'}})})
        self.denied(tool='Write', tool_input={'file_path': path, 'content': '{broken'})
        self.passes(tool='Write', tool_input={'file_path': path, 'content': json.dumps({'attribution': {'commit': '', 'pr': ''}})})
        self.passes(tool='Write', tool_input={'file_path': os.path.join(self.tmp, 'notes.md'), 'content': 'x'})

    def test_the_gate_and_its_rule_are_not_edited(self):
        self.denied(tool='Edit', tool_input={'file_path': HOOK, 'old_string': 'a', 'new_string': 'b'})
        rule = os.path.join(self.home, '.claude', 'rules', 'autoria-commits.md')
        self.denied(tool='Write', tool_input={'file_path': rule, 'content': 'x'})

    def test_the_user_settings_keep_the_attribution_empty(self):
        path = os.path.join(self.home, '.claude', 'settings.json')
        self.denied(tool='Write', tool_input={'file_path': path, 'content': '{}'})

    def test_shell_writes_to_the_gate_are_denied(self):
        self.denied('echo x >> ~/.claude/hooks/commit-authorship-gate')
        self.denied('sed -i s/a/b/ ~/.claude/rules/autoria-commits.md')


if __name__ == '__main__':
    unittest.main()
