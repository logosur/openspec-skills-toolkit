"""His words that state the role of an order (MT27): a form of a written list, in a whole sentence of his, with no «not»
and no question."""
import re

from supervisor import util

from . import source

FORMS = {
    'direct': ('arreglo pequeno', 'pequeno arreglo', 'fix pequeno', 'pequeno fix', 'arreglo directo', 've directo',
               'hazlo directo', 'va directo', 'small fix', 'go direct', 'quick fix'),
    'feature': ('funcion nueva', 'nueva funcion', 'funcionalidad nueva', 'nueva funcionalidad', 'feature nueva',
                'nueva feature', 'new feature'),
}
_NEGATION = re.compile(r"\b(no|not|ni|nunca|never|tampoco|sin)\b|n't\b")
_SENTENCE = re.compile(r'[^.!?;\n]+[.!?;]?')


def sentences(text):
    return [one.strip() for one in _SENTENCE.findall(source.without_pasted(text)) if one.strip()]


def stated_in(sentence):
    """The role a sentence states, or None."""
    folded = ' '.join(util.fold_text(sentence).split())
    if '?' in folded or '¿' in folded or _NEGATION.search(folded):
        return None
    found = [role for role, forms in FORMS.items() if any(re.search(rf'\b{form}\b', folded) for form in forms)]
    return found[0] if len(found) == 1 else None


def said(data, message):
    """(role, his sentence) from the message of the order or a later one that is no order; (None, '') otherwise."""
    start = next(index for index, one in enumerate(data['messages']) if one['id'] == message['id'])
    for one in data['messages'][start:]:
        if one is not message and (one.get('order') or one.get('sender') == 'other'):
            continue
        for sentence in sentences(one.get('text') or ''):
            role = stated_in(sentence)
            if role:
                return role, sentence
    return None, ''


def quoted(data, message, quote):
    """The role that the sentence with `quote` states, when it is one of those sentences; else (None, '')."""
    wanted = ' '.join(str(quote).split()).casefold()
    start = next(index for index, one in enumerate(data['messages']) if one['id'] == message['id'])
    for one in data['messages'][start:]:
        if one is not message and (one.get('order') or one.get('sender') == 'other'):
            continue
        for sentence in sentences(one.get('text') or ''):
            if wanted and wanted in ' '.join(sentence.split()).casefold() and stated_in(sentence):
                return stated_in(sentence), sentence
    return None, ''
