"""Read the OpenSpec run gate without loading project files into the conversation."""
import json
import re
import sys
from pathlib import Path

PENDING = re.compile(r'(\*{0,2})Gaps pending \(mejora \+ apply\): ([0-9]{1,9})\1')
TASK = re.compile(r'(?:[-*+]|\d+[.)])\s+\[([ xX])\]\s+(.+)')


def markdown_lines(path):
    fence = None
    for raw in path.read_text(encoding='utf-8-sig').splitlines():
        line = raw.strip()
        if fence:
            if re.fullmatch(fence, line):
                fence = None
        elif match := re.match(r'`{3,}|~{3,}', line):
            fence = match[0][0] + '{' + str(len(match[0])) + ',}'
        else:
            yield line
    if fence:
        raise ValueError(f'unclosed fence in {path.name}')


def read_gate(change):
    try:
        counts = []
        for line in markdown_lines(change / 'GAPS.md'):
            if match := PENDING.fullmatch(line):
                counts.append(int(match[2]))
            elif line.lstrip('*').lower().startswith('gaps pending'):
                raise ValueError('malformed pending count in GAPS.md')
        if len(counts) != 1:
            raise ValueError('expected one pending count in GAPS.md')
        tasks = []
        for line in markdown_lines(change / 'tasks.md'):
            if match := TASK.fullmatch(line):
                tasks.append(match)
            elif re.match(r'(?:[-*+]|\d+[.)])\s+\[[^\]]?\]', line):
                raise ValueError('malformed task checkbox in tasks.md')
        if not tasks:
            raise ValueError('no task checkboxes in tasks.md')
    except (OSError, ValueError) as exc:
        return {'gate': 'UNKNOWN', 'reason': str(exc)}

    pending = [m[2] for m in tasks if m[1] == ' ']
    production = sum('[prod-verify]' in task for task in pending)
    unchecked = len(pending) - production
    return {'gate': 'FAIL' if counts[0] or unchecked else 'PASS', 'gaps_pending': counts[0],
            'tasks_unchecked': unchecked, 'tasks_prod_verify': production}


if __name__ == '__main__':
    if len(sys.argv) != 2:
        sys.exit('usage: python3 gate.py CHANGE_DIRECTORY')
    result = read_gate(Path(sys.argv[1]))
    print(json.dumps(result))
    sys.exit({'PASS': 0, 'FAIL': 1, 'UNKNOWN': 2}[result['gate']])
