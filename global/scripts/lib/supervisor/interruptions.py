"""When the developer may be interrupted: the reasons, the proof each one needs, and what a question lacks.

Pure functions. `missing(item, read)` judges an item of `ask-queue`; `judge_dialog(event, queue)` judges a question about to
be opened by the items it names. What only the machine knows comes through two callables: `read(kind, *args)` (the files and
the conversation, see `missing`) and `queue(ids)`, which answers {id: item} or raises when the store cannot be read.

What no code here can tell: whether the rule quoted is the one that applies, whether the datum could still be found, or
whether the same matter was settled before. Those pass."""
import re
import time
from datetime import datetime, timezone

from . import answered, util

REASONS = ('authorization', 'datum', 'asked', 'radical', 'undetermined', 'cost')
UNANSWERED = ('open', 'asked')
MIN_WORDS = 3                   # shorter than this says nothing: «looked», «a rule»
PANEL_MIN = 2                   # members of the smallest panel
PROOF_H = 24                    # a proof older than this is checked again before he is asked
NOTHING = ('nada', 'nothing', 'none', 'ninguno', 'ninguna', 'ningun', 'no', 'n', 'na')
RECOMMENDED = re.compile(r'\((?:recomendad[oa]|recommended)\)', re.I)
UNDETERMINED_VOTE = re.compile(r'^(?:undetermined|indeterminad[oa]|no se puede (?:saber|determinar)|cannot (?:tell|determine))\b')
# a default that only confirms what is already done
CONFIRMS = re.compile(r'^(?:confirm(?:ar|arlo|arla|ado|ada|ed|o|)\b|(?:esta|is|it is|its) (?:bien|all right|right|fine|ok)\b'
                      r'|dejarl[oa] como esta$|ok$)')
# his words ask to be asked or to choose; an invitation to discuss is none of these
ASKS = re.compile(r'\b(?:pregunt\w*|consult\w*|el(?:egir|ijo|ijamos|ige)\w*|escog\w+|escoj\w+|decid(?:o|ir|ire|irlo|irla)\b|opciones'
                  r'|dialogo\w*|visto bueno|aprob\w+|apruebo|confirm\w+|dame a|ensena\w*|antes de (?:hacer|seguir|publicar|enviar)'
                  r'|ask(?:ing)?|choose|choice|decide|pick|options?|approv\w+|dialogs?|let me|show me)\b')
# which job of a queue goes first: three signs, the last one in a sentence that asks
QUEUE = re.compile(r'\b(?:colas?|queue\w*|huecos?|slots?)\b')
JOB = re.compile(r'\b(?:trabajos?|jobs?|tests?|pruebas?|suites?|builds?|compila\w*|deploy\w*|despliegues?|emulado\w*|emulators?'
                 r'|renders?|ejecuci\w*)\b')
ORDER = re.compile(r'\b(?:primer[oa]?|adelant\w*|delante|priori\w*|que orden|first|ahead|(?:which|what) order|jump)\b')
ID = r'q\d{8,}-[0-9a-z]+'
CARD_ID = re.compile(rf'\[({ID}(?:\s*,\s*{ID})*)\]')


def words(text):
    """The words of a text, without accents, case nor punctuation: how a quote is compared with its source."""
    return re.findall(r'\w+', util.fold_text(str(text or '')))


def says(text, quote):
    """True when `quote` is in `text`, whatever the line breaks, the marks and the case."""
    return f' {" ".join(words(quote))} ' in f' {" ".join(words(text))} '


def said_something(text):
    """True when a field tells something: not empty, not «nothing», and of MIN_WORDS words."""
    found = words(text)
    return len(found) >= MIN_WORDS and found[0] not in NOTHING


def confirms_what_is_done(default):
    return bool(CONFIRMS.match(' '.join(words(default))))


def asks_queue_order(question):
    """True for a question about which job of a queue goes first. Its last paragraph, what goes on meanwhile, is not read."""
    text = util.fold_text(re.split(r'\n\s*mientras tanto:', str(question or ''), flags=re.I)[0])
    asking = ' '.join(re.findall(r'[^.?!\n]*\?', text))
    return bool(QUEUE.search(text) and JOB.search(text) and ORDER.search(asking))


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
    return [] if says(read('file', rule['file']), rule['says']) else ['rule-unsaid']


def _asked(item, read):
    quote = item.get('words')
    if len(words(quote)) < MIN_WORDS:
        return ['words']
    if not any(says(text, quote) for text in read('words')):
        return ['words-unsaid']
    return [] if ASKS.search(' '.join(words(quote))) else ['discussion']


def _panel(item, read, least):
    """([what is missing], the votes) of the panel an item declares. The launches are counted in the conversation."""
    votes = [' '.join(words(v)) for v in item.get('votes') or []]
    if len(votes) < least or read('panel') < len(votes):
        return ['panel'], votes
    return [], votes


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
    batch = read('batch', item.get('batch') or '')
    if not batch:
        return ['batch']
    return [f'{state} {target}' for target in dict.fromkeys([*(item.get('targets') or []), *(batch.get('targets') or [])])
            for state in [read('target', target)] if state]


PROOFS = {'authorization': _authorization, 'datum': lambda item, read: [], 'asked': _asked, 'radical': _radical,
          'undetermined': _undetermined, 'cost': _cost}


def missing(item, read):
    """What an item lacks to be admitted, as the names that `EXPLAIN` tells; empty when its reason is proved.

    `read` answers: 'file', path -> its text; 'words' -> the texts he typed in this session; 'denials' -> what the controls
    denied in it; 'panel' -> how many members of a panel it launched; 'batch', id -> the live batch of `resume-approval`, or
    None; 'target', id -> 'asleep', 'paused', 'approved' or '' for a session to wake."""
    lacks = ['confirmation'] if confirms_what_is_done(item.get('default')) else []
    reason = item.get('reason')
    if reason not in REASONS:
        return lacks + ['reason']
    if reason != 'asked' and asks_queue_order(item.get('question')):
        lacks.append('queue-order')
    if not said_something(item.get('tried')) and reason != 'cost':
        lacks.append('tried')
    return lacks + PROOFS[reason](item, read)


RECORD = '~/.claude/scripts/ask-queue decide --project "$PWD" --decision … --reason … --undo … --undo-cost none|low|high'
# the field that completes each one, and why. What needs no field of its own is a refusal: the question is not for him
EXPLAIN = {
    'reason': ('--reason', 'one of ' + ', '.join(REASONS)),
    'tried': ('--tried', 'what this session and its subagents already tried or read, in a sentence (for `datum`, where it was '
                         'looked for)'),
    'as-of': ('--as-of', 'the proof is older than a day, from before this month, or has no date that can be read: check it again '
                         'now and say what you found'),
    'rule': ('--rule and --says', 'the file of the rule that reserves it to him and its sentence, or --denied with the words '
                                  'of the control that denied it here'),
    'rule-unsaid': ('--says', 'that sentence is not in the file --rule names'),
    'denied': ('--denied', 'the words of the control that denied it, three at least'),
    'denied-unseen': ('--denied', 'no control denied that in this session'),
    'words': ('--words', 'his words asking to be asked or to choose, quoted'),
    'words-unsaid': ('--words', 'those words are in no message of his in this session'),
    'panel': ('--vote', 'one for each member, and the panel launched in this session (agents whose description begins with '
                        '«Panel»; skill panel-de-decision). Without a panel the doubt is not undetermined'),
    'sources': ('--sources', 'the written sources that were read and do not settle it'),
    'cost': ('--cost', 'what choosing wrong throws away, in figures'),
    'batch': ('--batch', 'the open batch of `resume-approval` that estimates it (`resume-approval list`)'),
}
REFUSED = {
    'confirmation': f'its default confirms something already done. That is told, not asked: record it with `{RECORD}`',
    'discussion': 'those words invite to discuss, and do not ask to be asked. Say in the conversation the reading you take, '
                  'and go on',
    'queue-order': 'which job of a queue goes first is not his to answer: the queue has its order, and the job would end before '
                   'his answer. Leave it in its place, and the work goes on',
    'unanimous': 'the panel was not unanimous that it is radical: apply what it voted and record it with `' + RECORD + '`',
    'voted': 'the panel could determine it: apply the option it voted (in a tie, the easiest to undo) and record it with `'
             + RECORD + '`',
    'recommended': 'whoever can recommend, decides: apply the option marked as recommended and record it with `' + RECORD + '`',
    'asleep': 'sleeps by his order: nobody offers to wake it',
    'paused': 'belongs to a paused project: only he resumes it',
    'approved': 'already has his yes: send it again, he is not asked twice',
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
            lines.append(f'refused ({kind}): {target + " " if target else ""}{REFUSED[kind]}')
        else:
            lines.append('missing {}: {}'.format(*EXPLAIN[kind]))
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
    """The questions of a dialog, or the request of a closing card."""
    args = event.get('tool_input') if isinstance(event.get('tool_input'), dict) else {}
    if event.get('tool_name') == 'AskUserQuestion':
        return answered.ask_questions(args)
    labels = [str(a.get('label') or '') for a in args.get('actions') or [] if isinstance(a, dict)]
    return [' / '.join(t for t in [str(args.get('ask') or '').strip(), *labels] if t)]


def _likeness(question, item):
    a, b = set(words(question)), set(words(item.get('question')))
    return len(a & b) / (len(a | b) or 1)


def uncovered(questions, items):
    """The questions that no item stands for, one item for each: the least alike of those left over. The dialog of a batch of
    resumes asks about its sessions in several questions, and its one item stands for all."""
    if items and all(admitted(i) == 'cost' for i in items):
        return []
    left = list(questions)
    for item in items:
        if left:
            left.remove(max(left, key=lambda q: _likeness(q, item)))
    return left


def unlike(event, items):
    """The ids of the items that share hardly a word with any question of the event. Only told: nobody can say by words alone
    that two texts ask the same, and a dialog explains more than its item."""
    texts = asked_texts(event)
    return [i.get('id') for i in items if max((_likeness(t, i) for t in texts), default=0) < 0.05]


def _marked(event):
    args = event.get('tool_input') if isinstance(event.get('tool_input'), dict) else {}
    return [q.get('question') for q in args.get('questions') or [] if isinstance(q, dict)
            for o in q.get('options') or [] if isinstance(o, dict) and RECOMMENDED.search(str(o.get('label') or ''))]


def judge(event, queue, now=None):
    """(code, what is wrong in Spanish) of a question that may not be opened, or None. Raises what `queue` raises."""
    ids, questions = named_ids(event), asked_texts(event)
    card = event.get('tool_name') != 'AskUserQuestion'
    if not ids:
        return 'unnamed', 'no nombra ninguna pregunta de la cola: ' + quoted(questions)
    found, now = queue(ids), time.time() if now is None else now
    items, wrong = [], []
    for one in ids:
        item = found.get(one)
        if item is None:
            wrong.append(f'{one} no está en la cola')
        elif item.get('status') not in UNANSWERED:
            wrong.append(f'{one} ya está {"contestada" if item.get("status") == "answered" else "cerrada"}')
        elif not admitted(item):
            wrong.append(f'{one} no tiene un motivo admitido')
        elif item.get('stale'):
            wrong.append(f'{one}: ' + '; '.join(explain(item['stale'])))
        elif proof_to_check(item, now):
            since = 'de antes de este mes' if proof_to_check(item, now) == 'period' else f'de hace más de {PROOF_H} horas'
            wrong.append(f'la prueba de {one} es {since}: compruébala otra vez y, si sigue valiendo, '
                         f'`~/.claude/scripts/ask-queue recheck {one} --tried …`')
        elif card and item.get('card_shown'):
            return 'card-repeated', f'{one} ya se le enseñó así al final de un turno y no la ha contestado; sigue abierta en la cola'
        else:
            items.append(item)
    left = uncovered(questions, items)
    if wrong or left:
        return 'unadmitted', '; '.join(wrong + ([f'sin una entrada admitida: {quoted(left)}'] if left else []))
    ordering = [q for q in questions if asks_queue_order(q)]
    if ordering and any(admitted(i) != 'asked' for i in items):
        return 'queue-order', (f'pregunta qué trabajo de la cola va primero ({quoted(ordering)}): la cola ya tiene su orden y el '
                               'trabajo acabaría antes que su respuesta')
    if _marked(event) and any(admitted(i) == 'undetermined' for i in items):
        return 'recommended', f'recomienda una opción en {quoted(_marked(event))}: quien puede recomendar, decide'
    return None


def quoted(questions):
    return ', '.join(f'«{util.clip(q, 140)}»' for q in questions) or 'un diálogo sin texto'


def judge_dialog(event, queue):
    """What is wrong with a question about to be opened, or None when every one of its questions is admitted."""
    wrong = judge(event, queue)
    return wrong[1] if wrong else None
