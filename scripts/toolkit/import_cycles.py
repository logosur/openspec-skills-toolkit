"""Static supervisor dependencies. Compare edges, so removing one cycle cannot pay for another."""
import ast

ROOT = 'global/scripts/lib/supervisor/'


def _targets(name, node):
    if isinstance(node, ast.Import):
        for alias in node.names:
            if alias.name.startswith('supervisor.'):
                yield alias.name.partition('.')[2]
    elif isinstance(node, ast.ImportFrom):
        parts = node.module.split('.') if node.module else []
        if node.level:
            parts = name.split('.')[:-node.level] + parts
        elif parts[:1] == ['supervisor']:
            parts = parts[1:]
        else:
            return
        if parts:
            yield '.'.join(parts)
        for alias in node.names:
            yield '.'.join([*parts, alias.name])


def _graphs(tree):
    paths = {p[len(ROOT):-3].replace('/', '.'): p for p in tree.files([ROOT]) if p.endswith('.py')}
    tree.prefetch(paths.values())
    graph = {name: set() for name in paths}
    direct = {name: set() for name in paths}
    for name, path in paths.items():
        source = tree.read(path)
        if source is None:
            raise ValueError(f'unreadable supervisor source {path}')
        parsed = ast.parse(source, filename=path)
        top = set(parsed.body)
        for node in ast.walk(parsed):
            for target in _targets(name, node):
                if target not in paths:
                    target += '.__init__'
                if target in paths and target != name:
                    graph[name].add(target)
                    if node in top:
                        direct[name].add(target)
    return graph, direct


def _cyclic(graph):
    edges = set()
    for name, neighbors in graph.items():
        seen, todo = set(), list(neighbors)
        while todo:
            other = todo.pop()
            if other not in seen:
                seen.add(other)
                todo.extend(graph[other] - seen)
                if name in graph[other]:
                    edges.add((other, name))
    return edges


def regressions(base, head):
    try:
        old, old_direct = _graphs(base)
        new, new_direct = _graphs(head)
    except (ValueError, SyntaxError) as exc:
        return [str(exc)]
    added = _cyclic(new) - _cyclic(old)
    early = _cyclic(new_direct) - _cyclic(old_direct)
    return [f'new {"top-level " if edge in early else ""}cyclic dependency {edge[0]} -> {edge[1]}'
            for edge in sorted(added | early)]
