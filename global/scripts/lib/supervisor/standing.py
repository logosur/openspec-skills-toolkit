"""Job: decide which standing condition is due to be told.

A standing condition lasts until somebody fixes it. It is told when it is first seen, then by its own repetition. What
repeats every GROUP_S shares one clock: when one of them is due again, all that still hold are told with it, so they cost
one wake instead of one each."""

GROUP_S = 120 * 60


def due(marks, items, now):
    """The marks of `items`, [(mark, repeat_s, held)], to tell now. `marks` is {mark: when it was told}."""
    again = any(repeat == GROUP_S and not held and mark in marks and now - marks[mark] >= repeat
                for mark, repeat, held in items)
    chosen = []
    for mark, repeat, held in items:
        when = marks.get(mark)
        if when is None:
            chosen.append(mark)
        elif not held and (again if repeat == GROUP_S else now - when >= repeat):
            chosen.append(mark)
    return chosen
