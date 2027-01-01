"""When the developer may be interrupted: the reasons, the proof each one needs, and what a question lacks.

Pure functions. `missing(item, read)` judges an item of `ask-queue`; `judge_dialog(event, queue)` judges a question about to
be opened by the items it names. What only the machine knows comes through two callables: `read(kind, *args)` (the files and
the conversation, see `missing`) and `queue(ids)`, which answers {id: item} or raises when the store cannot be read.

No list of phrases and no likeness of two texts decides here. A question is the one of an item when it has its text; a default
is of a kind; and what has no mechanical proof (`datum`, `asked`, a text written again) is signed by another agent, which
reads it (`unsigned`, and signing.py for who may).

What no code here can tell: whether the rule quoted is the one that applies, whether the same matter was settled before, or
what a panel meant when its words are not the usual ones. Those pass."""
import hashlib
import json
import re
import time
from datetime import datetime, timezone

from . import answered, meanwhile, util

REASONS = ('authorization', 'datum', 'asked', 'radical', 'undetermined', 'cost')
UNANSWERED = ('open', 'asked')
MIN_WORDS = 3                   # shorter than this says nothing: «looked», «a rule»
PANEL_MIN = 2                   # members of the smallest panel
PROOF_H = 24                    # a proof older than this is checked again before he is asked
# These only decide towards the safe side: a text with one of them is not taken for a yes
PLAIN_NO = frozenset(('no', 'not', 'never', 'nunca', 'jamas', 'tampoco', 'don', 'dont', 'cannot'))
STOPS = ('stop', 'wait', 'hold', 'cancel', 'cancela', 'cancelala', 'cancelalo', 'espera', 'parad', 'paralo', 'parala')
AGAINST = re.compile(r'(?:no|ni|nunca|jamas|tampoco|nadie|ningun\w*|sin|salvo|excepto|menos|pero|aunque|solo|para|parad|par[ae]l[oa]|espera\w*'
                     r'|cancel\w*|anul\w*|rechaz\w*|nieg\w*|deten\w*|quita\w*|retira\w*|not|never|nobody|none|neither|nor|cannot|without'
                     r'|except|unless|but|only|stop\w*|wait|hold|reject\w*|refus\w*|den(?:y|ie[sd])|undo|dont|don|doesn|didn|won|isn|can)$')
NOTHING = ('nada', 'nothing', 'none', 'ninguno', 'ninguna', 'ningun', 'no', 'n', 'na')
RECOMMENDED = re.compile(r'\((?:\w+ )?(?:recomendad[oa]s?|recommended)\)|[-–—:,]\s*(?:la |el )?(?:recomendad[oa]|recommended)\b'
                         r'|^\W*(?:recomendad[oa]|recommended)\b|\b(?:recomiendo|i recommend)\b', re.I)
UNDETERMINED_VOTE = re.compile(r'^(?:undetermined|indeterminad[oa]|no se puede (?:saber|determinar)|cannot (?:tell|determine))\b')
# what a default does, in a closed list: none of them goes on or accepts, because whoever can do that decides it
KINDS = ('not-done', 'gap', 'as-is-without-publishing', 'provisional')
PREFERENCE = ('datum', 'asked')     # only a preference takes a provisional value
# the exact defaults that the rules and the commands in force write, letter by letter
NAMES = {'not-done': ('No hacerlo', 'Not done'), 'gap': ('Dejar el hueco', 'Leave the gap')}
# what a signature covers
SEALED = ('question', 'default', 'default_kind', 'reason', 'words', 'looked', 'options', 'rule', 'denied', 'cost', 'sources')
LATER = 'Preguntarme más tarde'     # the option that is no answer
# which job of a queue goes first: three signs, the last one in a sentence that asks
QUEUE = re.compile(r'\b(?:colas?|queue\w*|huecos?|slots?)\b')
JOB = re.compile(r'\b(?:trabajos?|jobs?|tests?|pruebas?|suites?|builds?|compila\w*|deploy\w*|despliegues?|emulado\w*|emulators?'
                 r'|renders?|ejecuci\w*)\b')
ORDER = re.compile(r'\b(?:primer[oa]?|adelant\w*|delante|priori\w*|que orden|first|ahead|(?:which|what) order|jump)\b')
# money is his whatever else the question mentions
EXPENSE = re.compile(r'\b(?:autoriz\w+|authori[sz]\w+|gast\w+|pag(?:o|ar|amos)|spend\w*|pay|dolares|dollars?|euros?|usd|eur)\b|[$€]')
ID = r'q\d{8,}-[0-9a-z]+'
CARD_ID = re.compile(rf'\[({ID}(?:\s*,\s*{ID})*)\]')


def words(text):
    """The words of a text, without accents, case nor punctuation: how a quote is compared with its source."""
    return re.findall(r'\w+', util.fold_text(str(text or '')))


def says(text, quote):
    """True when `quote` is in `text`, whatever the line breaks, the marks and the case."""
    return f' {" ".join(words(quote))} ' in f' {" ".join(words(text))} '


def clauses(text):
    """The words of each clause of a text: cut at every mark that ends or opens one."""
    return [found for found in map(words, re.split(r'[.,!?;:\n«»"“”()—–]+|\s-\s', str(text or ''))) if found]


def refuses(text):
    """True for a text whose first word refuses or stops, or that has a plain «no»."""
    found = words(text)
    return bool(found) and (found == ['para'] or found[0] in STOPS or not PLAIN_NO.isdisjoint(found))


def gives(text, answer):
    """True when a recorded text gives this answer of his and no other: the same words, or whole clauses of it with nothing
    against them in the rest. «Publish it» is in «do not publish it», and is not what it says."""
    said, parts = words(answer), clauses(text)
    if said == words(text):
        return True
    for start in range(len(parts)):
        for end in range(start + 1, len(parts) + 1):
            if said and sum(parts[start:end], []) == said:
                return not any(AGAINST.match(one) for one in sum(parts[:start] + parts[end:], []))
    return False


def said_something(text):
    """True when a field tells something: not empty, not «nothing», and of MIN_WORDS words."""
    found = words(text)
    return len(found) >= MIN_WORDS and found[0] not in NOTHING


def same_text(one, other):
    """True for two texts that are the same, letter by letter: only the spaces, the line breaks and the line that says what goes
    on meanwhile may change."""
    one, other = (' '.join(meanwhile.strip_line(str(text or '')).split()) for text in (one, other))
    return bool(one) and one == other


def default_kind(item):
    """The kind of the default of an item: the one it says, or the one whose exact name it has; else ''."""
    said = item.get('default_kind')
    if said:
        return said if said in KINDS else ''
    named = ' '.join(str(item.get('default') or '').split()).rstrip('.').casefold()
    return next((kind for kind, names in NAMES.items() if named in [one.casefold() for one in names]), '')


def seal(item):
    """What a signature covers, in short: when any of it changes, the signature falls."""
    return hashlib.sha1(json.dumps([item.get(k) for k in SEALED], ensure_ascii=False).encode()).hexdigest()[:16]


def unsigned(item):
    """True for an item that another agent has to sign before he sees it, and has not. One that blocks an order of his waits one
    round and no more (I19)."""
    return one_reader(item) and not (item.get('order_proved') and item.get('sign_told'))


def one_reader(item):
    """True when nobody but who added an item read it as it is now. The batch of resumes that a program wrote, by his order, needs
    no reader."""
    if item.get('resume') and not item.get('batch'):
        return False
    return (item.get('signed') or {}).get('seal') != seal(item)


def is_no_answer(item, text):
    """True for words of his that who signed this item read and says that are no answer (I21)."""
    return words(text) in [words(one) for one in item.get('no_answers') or []] and bool(words(text))


def _asking(question):
    """(the folded text of a question without what goes on meanwhile, its sentences that ask)."""
    text = util.fold_text(re.split(r'\n\s*mientras tanto:', str(question or ''), flags=re.I)[0])
    return text, [one.strip(' ¿?') for one in re.findall(r'[^.?!\n]*\?', text)]


def asks_queue_order(question):
    """True for a question about which job of a queue goes first. Its last paragraph, what goes on meanwhile, is not read."""
    text, asking = _asking(question)
    asking = ' '.join(asking)
    return bool(QUEUE.search(text) and JOB.search(text) and ORDER.search(asking)) and not EXPENSE.search(asking)


def out_of_date(stamp, now):
    """Why a proof of that date has to be checked again: 'day' when it is older than PROOF_H or has no date that can be read,
    'period' when a month began since (limits and budgets start again at 00:00 UTC of day 1), else ''."""
    try:
        proved = datetime.fromisoformat(stamp).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return 'day'
    current = datetime.fromtimestamp(now, timezone.utc)
    if (current - proved).total_seconds() > PROOF_H * 3600:
        return 'day'
    return 'period' if (proved.year, proved.month) < (current.year, current.month) else ''


def proof_to_check(item, now):
    """Like `out_of_date` for an admitted item. The batch of an expensive resume is read again each time: never old."""
    return '' if item.get('resume') else out_of_date(item.get('proved_ts') or item.get('ts'), now)


def _authorization(item, read):
    rule, denied = item.get('rule') or {}, item.get('denied')
    if denied:
        if len(words(denied)) < MIN_WORDS:
            return ['denied']
        return [] if any(says(text, denied) for text in read('denials')) else ['denied-unseen']
    if not rule.get('file') or len(words(rule.get('says'))) < MIN_WORDS:
        return ['rule']
    text = read('file', rule['file'])
    if text is None and item.get('rule_proved') == rule:
        return []               # it was read there, and the folder it was in is gone
    return [] if says(text, rule['says']) else ['rule-unsaid']


def _datum(item, read):
    """Where it was looked for: each source a path that is there, or a command that this session ran."""
    looked = item.get('looked') or []
    return [] if looked and all(read('looked', one) for one in looked) else ['looked']


def _asked(item, read):
    """His words, in the conversation. Whether they ask to be asked is for who signs."""
    quote, typed = words(item.get('words')), read('words')
    if not quote or len(quote) < MIN_WORDS and quote not in [words(text) for text in typed]:
        return ['words']
    return [] if any(says(text, item['words']) for text in typed) else ['words-unsaid']


def _panel(item, read, least):
    """([what is missing], the votes) of the panel an item declares. The launches are counted in the conversation."""
    votes = [' '.join(words(v)) for v in item.get('votes') or []]
    if len(votes) < least or read('panel') < len(votes):
        return ['panel'], votes
    return ([] if read('panel', votes) >= len(votes) else ['votes-unsaid']), votes


def _radical(item, read):
    lacks, votes = _panel(item, read, 3)
    if not lacks and any(not v.startswith('radical') for v in votes):
        lacks = ['unanimous']
    return lacks + ([] if said_something(item.get('cost')) else ['cost'])


def _undetermined(item, read):
    lacks = [] if said_something(item.get('sources')) else ['sources']
    if any(RECOMMENDED.search(str(o)) for o in item.get('options') or []):
        return lacks + ['recommended']
    panel, votes = _panel(item, read, PANEL_MIN)
    if not panel and sum(bool(UNDETERMINED_VOTE.match(v)) for v in votes) * 2 <= len(votes):
        panel = ['voted']
    return lacks + panel


def _cost(item, read):
    """A batch of resumes: the figures and the sessions are those of `resume-approval`."""
    batch = read('batch', item.get('batch') or '')
    if not batch:
        return ['batch']
    return [f'{state} {target}' for target in dict.fromkeys([*(item.get('targets') or []), *(batch.get('targets') or [])])
            for state in [read('target', target)] if state]


PROOFS = {'authorization': _authorization, 'datum': _datum, 'asked': _asked, 'radical': _radical,
          'undetermined': _undetermined, 'cost': _cost}


def missing(item, read):
    """What an item lacks to be admitted, as the names that `EXPLAIN` tells; empty when its reason is proved.

    `read` answers: 'file', path -> the text of a rule that was there before, '' when it was not, None when its folder is gone;
    'looked', one -> whether that path is there or that command was run; 'words' -> the texts he typed in this session; 'denials' -> what the controls denied in it; 'panel' -> how many members of a
    panel it launched, and with the votes declared, how many of those can be theirs; 'batch', id -> the live batch of
    `resume-approval`, or None; 'target', id -> 'asleep', 'paused', 'approved' or '' for a session to wake."""
    reason = item.get('reason')
    if reason not in REASONS:
        return ['reason']
    kind = default_kind(item)
    lacks = ['default-kind'] if not kind else ['provisional'] if kind == 'provisional' and reason not in PREFERENCE else []
    if reason != 'asked' and asks_queue_order(item.get('question')):
        lacks.append('queue-order')
    if not said_something(item.get('tried')) and reason != 'cost':
        lacks.append('tried')
    return lacks + PROOFS[reason](item, read)


RECORD = '~/.claude/scripts/ask-queue decide --project "$PWD" --decision … --reason … --undo … --undo-cost none|low|high'
# the field that completes each one, and why. What needs no field of its own is a refusal: the question is not for him
EXPLAIN = {
    'reason': ('--reason', 'uno de ' + ', '.join(REASONS)),
    'default-kind': ('--default-kind', f'qué pasa si no contesta, uno de {", ".join(KINDS)}; el texto de --default lo explica. Si lo '
                                       f'que pasaría es seguir, aceptar o dar algo por bueno, no se pregunta: se decide y se '
                                       f'anota con `{RECORD}`'),
    'provisional': ('--default-kind', 'un valor provisional solo vale para una preferencia (datum, asked); aquí, not-done o gap'),
    'tried': ('--tried', 'lo que esta sesión y sus subagentes ya han probado o leído, en una frase'),
    'looked': ('--looked', 'cada sitio donde se ha buscado el dato, uno por opción: una ruta que existe o una orden que se ha '
                           'ejecutado en esta sesión'),
    'as-of': ('--as-of', 'la prueba tiene más de un día, es de antes de este mes o no tiene una fecha que se pueda leer: '
                         'compruébala ahora y di qué has encontrado'),
    'rule': ('--rule y --says', 'el fichero de la regla que se lo reserva y su frase, o --denied con las palabras del control que '
                                'lo denegó aquí'),
    'rule-unsaid': ('--says', 'esa frase no está en el fichero de --rule, o el fichero no cuenta: lo ha escrito esta sesión o nadie '
                              'lo ha confirmado en git. Una regla que le reserva algo ya estaba'),
    'denied': ('--denied', 'las palabras del control que lo denegó, tres por lo menos'),
    'denied-unseen': ('--denied', 'ningún control ha denegado eso en esta sesión'),
    'words': ('--words', 'sus palabras literales: una frase de tres palabras o más, o su mensaje entero'),
    'words-unsaid': ('--words', 'esas palabras no están en ningún mensaje suyo de esta sesión'),
    'panel': ('--vote', 'uno por miembro, y el panel lanzado en esta sesión (agentes cuya descripción empieza por «Panel»; skill '
                        'panel-de-decision). Sin panel, la duda no es indeterminada'),
    'votes-unsaid': ('--vote', 'lo que contestó cada miembro: son menos los que dijeron que no se puede determinar, o que es '
                               'radical'),
    'sources': ('--sources', 'las fuentes escritas que se han leído y no lo resuelven'),
    'cost': ('--cost', 'lo que se tira si se elige mal, en cifras'),
    'batch': ('--batch', 'la tanda abierta de `resume-approval` que lo estima (`resume-approval list`)'),
}
REFUSED = {
    'queue-order': 'qué trabajo de una cola va primero no lo contesta él: la cola tiene su orden y el trabajo acabaría antes que '
                   'su respuesta. Déjalo en su sitio y sigue con lo demás',
    'unanimous': f'el panel no fue unánime en que sea radical: aplica lo que votó y anótalo con `{RECORD}`',
    'voted': f'el panel sí pudo determinarlo: aplica la opción que votó (en un empate, la que mejor se deshace) y anótalo con '
             f'`{RECORD}`',
    'recommended': f'quien puede recomendar, decide: aplica la opción recomendada y anótalo con `{RECORD}`',
    'asleep': 'duerme por orden suya: nadie ofrece despertarla',
    'paused': 'es de un proyecto en pausa: solo lo reanuda él',
    'approved': 'ya tiene su sí: envíala otra vez, no se le pregunta dos veces',
}


def refusals(lacks):
    """Those of `missing` that no field completes: the question is not for him as it is."""
    return [name for name in lacks if name.split()[0] in REFUSED]


def explain(lacks):
    """One line for each name of `missing`."""
    lines = []
    for name in lacks:
        kind, _, target = name.partition(' ')
        if kind in REFUSED:
            lines.append(f'no se le pregunta ({kind}): {target + " " if target else ""}{REFUSED[kind]}')
        else:
            lines.append('falta {}: {}'.format(*EXPLAIN[kind]))
    return lines


# ---------------------------------------------------------------- the dialog

def admitted(item):
    """The reason an item was admitted for, or ''. An item stored before reasons existed has none."""
    reason = item.get('admitted') if isinstance(item, dict) else None
    return reason if reason in REASONS else ''


def named_ids(event):
    """The items a question names: in `metadata.source` of a dialog, in brackets in the text of a closing card."""
    args = event.get('tool_input') if isinstance(event.get('tool_input'), dict) else {}
    ids = answered.ask_source_ids(args)
    if event.get('tool_name') != 'AskUserQuestion':
        for group in CARD_ID.findall(str(args.get('ask') or '')):
            ids += [i for i in re.findall(ID, group) if i not in ids]
    return ids


def asked_texts(event):
    """The questions of a dialog, or what a closing card asks: its request, and the questions of its buttons and its summary."""
    args = event.get('tool_input') if isinstance(event.get('tool_input'), dict) else {}
    if event.get('tool_name') == 'AskUserQuestion':
        return answered.ask_questions(args)
    ask = CARD_ID.sub(' ', str(args.get('ask') or '')).strip()
    labels = [str(a.get('label') or '') for a in args.get('actions') or [] if isinstance(a, dict)]
    asking = labels if not ask else [one for one in labels if '?' in one]
    recap = [one for one in recap_questions(args.get('recap')) if not says(ask, one)]
    return [one for one in [ask, *asking, *recap] if one.strip()]


def recap_questions(recap):
    """The questions of the summary of a closing card: he reads it too. What is quoted or is code asks him nothing."""
    text = re.sub(r'«[^»]*»|`[^`]*`|"[^"\n]*"|“[^”]*”', ' ', recap if isinstance(recap, str) else '')
    return [one.strip() for one in re.findall(r'[^.?!\n]*\?(?=\W|$)', text) if words(one)]


def uncovered(questions, items):
    """See `_uncovered`; the dialog of a batch of resumes may also have the texts that `resume-approval` printed for it."""
    printed = [text for item in items for text in item.get('printed') or []]
    return _uncovered([q for q in questions if not any(same_text(q, one) for one in printed)], items)


def _uncovered(questions, items):
    """The questions that are not the text of an item, letter by letter. Each item stands for one. A card that shows several items
    has their texts one after another."""
    left = list(questions)
    for item in items:
        own = next((q for q in left if same_text(q, item.get('question'))), None)
        if own is not None:
            left.remove(own)
    if len(items) > 1 and len(questions) == 1 and left:
        rest = ' '.join(meanwhile.strip_line(left[0]).split())
        for item in items:
            rest = rest.replace(' '.join(str(item.get('question') or '').split()), ' ', 1)
        left = left if words(rest) else []
    return left


def is_later(text):
    """True for the fixed option that is no answer."""
    return ' '.join(str(text or '').split()).casefold() == LATER.casefold()


def _marked(event):
    args = event.get('tool_input') if isinstance(event.get('tool_input'), dict) else {}
    return [q.get('question') for q in args.get('questions') or [] if isinstance(q, dict)
            for o in q.get('options') or [] if isinstance(o, dict)
            and any(RECOMMENDED.search(str(o.get(part) or '')) for part in ('label', 'description'))]


def other_options(event, items):
    """What the options of a dialog have that nobody signed, or lack, '' when they are those of its items: the signed ones, all
    of them, and besides only the default and «ask me later». A card has none."""
    def plain(text):
        return ' '.join(str(text or '').split()).casefold()
    args = event.get('tool_input') if isinstance(event.get('tool_input'), dict) else {}
    wrong = []
    for one in args.get('questions') or [] if event.get('tool_name') == 'AskUserQuestion' else []:
        given = [o for o in one.get('options') or [] if isinstance(o, dict)] if isinstance(one, dict) else []
        item = next((i for i in items if same_text(one.get('question'), i.get('question'))), None) if given else None
        if item is None or item.get('resume'):
            continue
        signed, shown, other = {plain(o): o for o in item.get('options') or []}, set(), []
        for option in given:
            label, more = plain(option.get('label')), plain(option.get('description'))
            whole = [label] if more in ('', label) else [f'{label}{mark}{more}' for mark in (': ', ' — ', ' - ', '. ')]
            found = next((text for text in whole if text in signed), None)
            if found:
                shown.add(found)
            elif plain(item.get('default')) not in whole and not is_later(option.get('label')):
                other.append(f'{option.get("label")}{": " + str(option["description"]) if more else ""}')
        lacks = [text for key, text in signed.items() if key not in shown]
        if other or lacks:
            wrong.append('; '.join(filter(None, (
                f'las opciones firmadas de {item["id"]} son {quoted(item.get("options") or [item.get("default")])}',
                other and f'no está firmado {quoted(other)}', lacks and f'falta {quoted(lacks)}'))))
    return '; '.join(wrong)


def judge(event, queue, now=None):
    """(code, what is wrong in Spanish) of a question that may not be opened, or None. Raises what `queue` raises."""
    ids, questions = named_ids(event), asked_texts(event)
    card = event.get('tool_name') != 'AskUserQuestion'
    if not ids:
        return 'unnamed', 'no nombra ninguna pregunta de la cola: ' + quoted(questions)
    found, now = queue(ids), time.time() if now is None else now
    items, wrong, unsigned_ids = [], [], []
    for one in ids:
        item = found.get(one)
        if item is None:
            wrong.append(f'{one} no está en la cola')
        elif item.get('status') not in UNANSWERED:
            wrong.append(f'{one} ya está {"contestada" if item.get("status") == "answered" else "cerrada"}')
        elif not admitted(item):
            wrong.append(f'{one} no tiene un motivo admitido')
        elif unsigned(item):
            unsigned_ids.append(one)
        elif item.get('stale'):
            wrong.append(f'{one}: ' + '; '.join(explain(item['stale'])))
        elif proof_to_check(item, now):
            since = 'de antes de este mes' if proof_to_check(item, now) == 'period' else f'de hace más de {PROOF_H} horas'
            wrong.append(f'la prueba de {one} es {since}: compruébala otra vez y, si sigue valiendo, '
                         f'`~/.claude/scripts/ask-queue recheck {one} --tried …`')
        elif item.get('put_off'):
            wrong.append(f'él dejó {one} para más tarde: no se le enseña antes de las {item["put_off"][11:16]}')
        elif card and item.get('card_shown'):
            return 'card-repeated', f'{one} ya se le enseñó así al final de un turno y no la ha contestado; sigue abierta en la cola'
        else:
            items.append(item)
    if not wrong:
        ordering = [q for q in questions if asks_queue_order(q)]
        if ordering and any(admitted(i) != 'asked' for i in items):
            return 'queue-order', (f'pregunta qué trabajo de la cola va primero ({quoted(ordering)}): la cola ya tiene su orden y '
                                   'el trabajo acabaría antes que su respuesta')
    if unsigned_ids and not wrong:
        return 'unsigned', ', '.join(unsigned_ids)
    if not wrong and not unsigned_ids:
        other = other_options(event, items)
        if other:
            return 'options', other
    left = uncovered(questions, items)
    if wrong or left:
        if left and items and len(left) == len(questions):
            wrong.append(f'el diálogo no lleva el texto de su entrada, sino {quoted(left)}. El suyo es '
                         + quoted([i.get('question') for i in items]))
        elif left:
            wrong.append(f'sin una entrada admitida: {quoted(left)}')
        return 'unlike' if items and not unsigned_ids and len(items) == len(ids) else 'unadmitted', '; '.join(wrong)
    if _marked(event) and any(admitted(i) == 'undetermined' for i in items):
        return 'recommended', f'recomienda una opción en {quoted(_marked(event))}: quien puede recomendar, decide'
    return None


def quoted(questions):
    return ', '.join(f'«{util.clip(q, 140)}»' for q in questions) or 'un diálogo sin texto'


def judge_dialog(event, queue):
    """What is wrong with a question about to be opened, or None when every one of its questions is admitted."""
    wrong = judge(event, queue)
    return wrong[1] if wrong else None
