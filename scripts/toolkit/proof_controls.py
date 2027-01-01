"""Pure comparisons for the merge and install gates. No model, network or session state."""
import ast
import hashlib
import re

SOURCE = re.compile(r'(?:docs|openspec)/(?:[\w-]+/)*[\w-]+\.md')


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def source_section(tree, ref, bid):
    """Bind a public requirement to one unambiguous Markdown section, never a private path."""
    if not isinstance(ref, str):
        return None
    path, _, anchor = ref.partition('#')
    if not SOURCE.fullmatch(path) or anchor != bid:
        return None
    if tree.rev is None:
        try:
            if (tree.root / path).resolve() != tree.root.resolve() / path:
                return None
        except (OSError, RuntimeError):
            return None
    lines = (tree.read(path) or '').splitlines()
    heading = '## ' + bid
    if lines.count(heading) != 1:
        return None
    start = lines.index(heading) + 1
    end = next((i for i in range(start, len(lines)) if lines[i].startswith(('# ', '## '))), len(lines))
    text = '\n'.join(lines[start:end]).strip()
    return digest(text) if text else None


def witness(module, cls, method):
    """Compare executable test code without pinning formatting or unrelated tests."""
    if not module:
        return None
    bodies = [fn for node in module.body if isinstance(node, ast.ClassDef) and node.name == cls
              for fn in node.body if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)) and fn.name == method]
    if len(bodies) == 1:
        return digest(ast.dump(bodies[0]))
    return None


def drift(old, current):
    """Old snapshots have only the statement and test counts. All new snapshots include provenance."""
    for key in ('statement', 'since', 'source', 'section', 'savings'):
        if key in old and old[key] != current.get(key):
            yield f'protected {"source" if key == "section" else key} changed; give a revised requirement a new id'
            break
    for test, previous in old.get('witnesses', {}).items():
        if test in current['tests'] and current.get('witnesses', {}).get(test) != previous:
            yield f'{test}: changed acceptance witness; keep it and add a separate case'


def valid_snapshot(data):
    """Accept legacy snapshots but never silently discard an unreadable baseline."""
    if not isinstance(data, dict) or not isinstance(data.get('contracts'), dict) or 'toolkit_version' not in data:
        return False
    if not data['contracts']:
        return False
    for contract in data['contracts'].values():
        if not isinstance(contract, dict) or not isinstance(contract.get('behaviors'), dict) or not contract['behaviors']:
            return False
        paths = contract.get('paths', [])
        if not isinstance(paths, list) or not all(isinstance(p, str) for p in paths):
            return False
        for item in contract['behaviors'].values():
            if not isinstance(item, dict) or not isinstance(item.get('statement'), str):
                return False
            tests = item.get('tests')
            if not isinstance(tests, dict) or not tests or not all(type(v) is int and v >= 0 for v in tests.values()):
                return False
            if 'source' in item and (not item.get('section') or not isinstance(item.get('witnesses'), dict)
                                     or set(item['witnesses']) != set(tests)):
                return False
    if 'suite' not in data:
        return True
    suite = data['suite']
    return (isinstance(suite, dict) and isinstance(suite.get('tests'), dict)
            and isinstance(suite.get('broken', []), list) and all(isinstance(x, str) for x in suite.get('broken', []))
            and all(isinstance(v, list) and len(v) == 2 and type(v[0]) is int and v[0] >= 0
                    and isinstance(v[1], str) for v in suite['tests'].values()))
