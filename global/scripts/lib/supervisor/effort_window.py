"""One hourly budget for the root and its workers. Never sum the same transcript twice."""
import os


def usage(groups, since, paths, read, count, exclude=()):
    seen = set(exclude)
    totals = []
    for group in groups:
        subtotal = 0
        for path in group:
            if not path or path in seen:
                continue
            seen.add(path)
            try:
                if os.path.getmtime(path) < since:
                    continue
            except OSError:
                if path not in paths:
                    continue
            cursor = paths.setdefault(path, {})
            read(path, cursor)
            subtotal += count(cursor, since)
        totals.append(subtotal)
    return totals


def reason(own, delegated, limit, active):
    if own > limit and not active:
        return 'no mission opened, ordered, replaced, signed or closed in it'
    if own >= limit * 2:
        return 'twice the root budget despite mission activity'
    if own + delegated >= limit * 2:
        return 'twice the shared budget including delegated work'
    return ''
