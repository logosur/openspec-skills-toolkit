"""Approval checks for unattended scheduled tasks."""
from __future__ import annotations

import html
import re
import unicodedata

import yaml

from .model import Report

APPROVAL_FILE = 'scripts/approval-tools.yaml'
SCHEDULED_TASKS_GLOB = 'global/scheduled-tasks/*/SKILL.md'
# Rule scheduled-task-approval (OpenSpec change revive-task-never-prompts, design D2). The check is structural, not a
# reading of the wording: in a scheduled task a listed tool (`name` or `mcp__<server>__name`) may appear only as an
# item of a forbidden block. The block is a line that is exactly FORBIDDEN_BLOCK_MARKER, followed by one item per line,
# `- name` or `- mcp__<server>__name` (optionally in backticks), and ends at the first blank line or the end of the
# file. Any other line inside a block, a block in the frontmatter, or a mention anywhere else is an error.
FORBIDDEN_BLOCK_MARKER = 'Prohibido en esta tarea (piden permiso al desarrollador en una sesión programada):'


ENTITY_RE = re.compile(r'&(?:#[0-9]{1,7}|#[xX][0-9a-fA-F]{1,6}|[A-Za-z][A-Za-z0-9]{1,31});')


def fold_for_search(text: str) -> tuple[str, list[int]]:
    """(folded, origin): `text` without backslashes (markdown escapes `set\\_remote\\_control`), with HTML character
    references read as the character (`&#95;`, `&lowbar;`), without invisible format characters (zero width, soft hyphen)
    and without combining marks (an accent over a letter), in compatibility form (full-width letters are the letters, a
    no-break space is a space), in lower case, with every dash read as `_`, and for each character of it the index it has
    in `text`. The names of the approval list are searched in the folded text, so a spelling variant of a name is the
    name. The method only sees names: an order that describes the tool without naming it is out of its reach (the text a
    task follows is checked at its source, design D2)."""
    chars, origin = [], []
    index = 0
    while index < len(text):
        char, step = text[index], 1
        if char == '&':
            reference = ENTITY_RE.match(text, index)
            if reference and html.unescape(reference.group()) != reference.group():
                char, step = html.unescape(reference.group()), len(reference.group())
        for part in unicodedata.normalize('NFKD', char):
            if part == '\\' or unicodedata.category(part) in ('Cf', 'Mn', 'Me'):
                continue
            if unicodedata.category(part) == 'Pd' or part in '-\u2212':
                chars.append('_')
                origin.append(index)
                continue
            for low in part.lower():
                chars.append(low)
                origin.append(index)
        index += step
    return ''.join(chars), origin


# Between two words of a name: nothing (a camel-case name), an underscore with blanks beside it, and perhaps a line break
# (a name a text editor wrapped), or a line break next to an underscore.
NAME_SEPARATOR = r'(?:[ \t]*_[ \t]*(?:\n[ \t>]*)?|[ \t]*\n[ \t>]*_[ \t]*)?'


def name_pattern(name: str) -> 're.Pattern[str]':
    """The folded spelling of a tool name: its words in any separator style (`set_remote_control`, `set-remote-control`,
    `setRemoteControl`, `SetRemoteControl`), optionally behind `mcp__<server>__`."""
    words = re.sub(r'(?<=[a-z0-9])(?=[A-Z])', '_', name).lower().replace('-', '_').split('_')
    return re.compile(r'(?:mcp__[a-z0-9_]+?__)?' + NAME_SEPARATOR.join(re.escape(w) for w in words))


def joins_a_longer_word(text: str, folded: str, origin: list[int], start: int, end: int) -> bool:
    """True when the match `folded[start:end]` is the tail or the head of a longer word. Underscores written in the text
    around it do not make a word of it (`_set_remote_control_` is the name); a letter or a digit behind them does."""
    before = start - 1
    while before >= 0 and folded[before] == '_' and text[origin[before]] == '_':
        before -= 1
    if before >= 0 and folded[before].isalnum():
        return True
    after = end
    while after < len(folded) and folded[after] == '_' and text[origin[after]] == '_':
        after += 1
    return after < len(folded) and folded[after].isalnum()


FORBIDDEN_ITEM_RE = re.compile(r'- (`?)(?:mcp__[A-Za-z0-9_-]+?__)?[A-Za-z][A-Za-z0-9_]*\1')


class ScheduledTasks:
    def __init__(self, report: Report):
        self.report = report
        self.root = report.root

    def load_approval_tools(self) -> list[tuple[str, str]] | None:
        """[(tool, why)] from scripts/approval-tools.yaml; None (and an ERROR) when it is missing or malformed."""
        path = self.root / APPROVAL_FILE
        if not path.is_file():
            self.report.error(APPROVAL_FILE, 'scheduled-task-approval',
                       'missing: the list of tools that ask for approval in a scheduled session')
            return None
        try:
            data = yaml.safe_load(path.read_text(encoding='utf-8')) or {}
        except yaml.YAMLError as exc:
            self.report.error(APPROVAL_FILE, 'scheduled-task-approval', f'invalid YAML: {exc}')
            return None
        tools = data.get('tools') if isinstance(data, dict) else None
        out = []
        for entry in tools if isinstance(tools, list) else []:
            name = entry.get('name') if isinstance(entry, dict) else None
            why = entry.get('why') if isinstance(entry, dict) else None
            if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*', name) or not why:
                self.report.error(APPROVAL_FILE, 'scheduled-task-approval', f'entry {entry!r} needs a tool name and its why')
                continue
            out.append((name, str(why)))
        if not out:
            self.report.error(APPROVAL_FILE, 'scheduled-task-approval', 'needs a non-empty list `tools`')
            return None
        return out

    def forbidden_spans(self, rel: str, text: str) -> list[tuple[int, int]]:
        """[(start, end)] of the items of the forbidden blocks of a scheduled task (FORBIDDEN_BLOCK_MARKER); an ERROR for
        every other line inside a block and for a block in the frontmatter."""
        spans, inside, offset, body_from = [], False, 0, 0
        lines = text.splitlines(keepends=True)
        if lines and lines[0].strip() == '---':
            for number, line in enumerate(lines[1:], start=1):
                if line.strip() == '---':
                    body_from = number + 1
                    break
        for number, line in enumerate(lines):
            stripped = line.rstrip('\n').rstrip()
            if stripped == FORBIDDEN_BLOCK_MARKER:
                if number < body_from or inside:
                    self.report.error(f'{rel}:{number + 1}', 'scheduled-task-approval',
                               'a forbidden block opens in the frontmatter or inside another block')
                inside = number >= body_from
            elif inside and not stripped:
                inside = False
            elif inside:
                if FORBIDDEN_ITEM_RE.fullmatch(stripped):
                    spans.append((offset, offset + len(line)))
                else:
                    self.report.error(f'{rel}:{number + 1}', 'scheduled-task-approval',
                               'a forbidden block holds only items `- <tool>`, one per line, up to a blank line')
            offset += len(line)
        return spans

    def check_scheduled_task_approval(self) -> None:
        """Rule scheduled-task-approval: a scheduled task of global/ names a tool that asks the developer for approval in a
        session started by a schedule (scripts/approval-tools.yaml) only as an item of a forbidden block."""
        paths = sorted(self.root.glob(SCHEDULED_TASKS_GLOB))
        if not paths:
            return
        tools = self.load_approval_tools()
        if tools is None:
            return
        for path in paths:
            rel = self.report.rel(path)
            text = path.read_text(encoding='utf-8', errors='replace')
            spans = self.forbidden_spans(rel, text)
            folded, origin = fold_for_search(text)
            for name, why in tools:
                for match in name_pattern(name).finditer(folded):
                    first, last = match.start(), match.end() - 1
                    if joins_a_longer_word(text, folded, origin, match.start(), match.end()):
                        continue   # the name is the tail or the head of a longer word
                    start, end = origin[first], origin[last] + 1
                    line = text.count('\n', 0, start) + 1
                    if any(a <= start < b for a, b in spans):
                        # inside the block only the exact form of the list is an item: not a folded variant
                        if re.fullmatch(r'(?:mcp__[A-Za-z0-9_-]+?__)?' + re.escape(name), text[start:end]):
                            continue
                        self.report.error(f'{rel}:{line}', 'scheduled-task-approval',
                                   f'{text[start:end]!r} in a forbidden block is not the exact name of the list: write '
                                   f'`- {name}`')
                        continue
                    self.report.error(f'{rel}:{line}', 'scheduled-task-approval',
                               f'names {name} outside a forbidden block: it asks the developer for approval in a '
                               f'scheduled session ({why}); list it only under the line «{FORBIDDEN_BLOCK_MARKER}» as '
                               f'`- {name}`')
