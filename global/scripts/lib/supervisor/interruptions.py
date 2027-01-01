"""When the developer may be interrupted: the reasons, the proof each one needs, and what a question lacks.

Pure functions. `missing(item, read)` judges an item of `ask-queue`; `judge_dialog(event, queue)` judges a question about to
be opened by the items it names. What only the machine knows comes through two callables: `read(kind, *args)` (the files and
the conversation, see `missing`) and `queue(ids)`, which answers {id: item} or raises when the store cannot be read.

What no code here can tell: whether the rule quoted is the one that applies, whether the datum could still be found,
whether the same matter was settled before, or what a panel meant when its words are not the usual ones. Those pass."""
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
RECOMMENDED = re.compile(r'\((?:\w+ )?(?:recomendad[oa]s?|recommended)\)|[-–—:,]\s*(?:la |el )?(?:recomendad[oa]|recommended)\b'
                         r'|^\W*(?:recomendad[oa]|recommended)\b|\b(?:recomiendo|i recommend)\b', re.I)
UNDETERMINED_VOTE = re.compile(r'^(?:undetermined|indeterminad[oa]|no se puede (?:saber|determinar)|cannot (?:tell|determine))\b')
# a default that only confirms what is already done, unless it says that something waits or is not done
CONFIRMS = re.compile(r'^(?:(?:si|yes) )?(?:confirm(?:ar|arlo|arla|ado|ada|ed|o|)\b|valid(?:ar|arlo|arla|ado|ada|o|ate|ated)\b'
                      r'|(?:esta|is|it is|its|it s|todo) (?:bien|all right|right|fine|ok)\b'
                      r'|d(?:ar|arlo|arla|oy|alo|ala) (?:lo |la )?por (?:buen|hech|valid|cerrad|terminad)[oa]\b'
                      r'|(?:dejar(?:l[oa])?|se queda|manten(?:er|erlo|erla)) (?:lo )?(?:como (?:esta|estaba)|asi|hecho)\b'
                      r'|keep (?:it )?(?:as (?:it )?is|what (?:is|was) done)\b|ok$)')
WAITS = re.compile(r'\b(?:no (?:hac|envi|public|mand|despleg|compr|pag|gast|borr|sub|lanz|firm)\w*'
                   r'|not? (?:to )?(?:do|send|publish|pay|buy|deploy|delete|sign)|esperar|espera|wait|hold|sol[oa] (?:con|si|cuando)'
                   r'|only (?:with|if|when)|until|hasta|mientras|meanwhile)\b')
# his words ask to be asked, to see it first or to choose; an invitation to discuss is none of these
ASKS = re.compile(r'\b(?:pregunt\w*|consult\w*|el(?:egir|ijo|ijamos|ige)\w*|escog\w+|escoj\w+|decid(?:o|ir|ire|irlo|irla)\b|opciones'
                  r'|dialogo\w*|visto bueno|aprob\w+|apruebo|confirm\w+|dame a|ensena\w*'
                  r'|antes de (?:hacer|seguir|publicar|enviar)|(?:quiero|dejame|dejadme) ver\w*|avisa(?:me|dme|nos|rme)'
                  r'|(?:te|os) (?:digo|dire)|l[oa]s? (?!que )\w+ yo|no (?:quiero que )?(?:l[oa]s? )?(?:decidas|elijas|escojas)'
                  r'|ask(?:ing)?|choose|choice|decide|pick|options?|approv\w+|dialogs?|let me|show me|tell me before)\b')
# he leaves it to whoever works, which is the opposite; «no lo subas sin preguntarme» is not that
DELEGATES = re.compile(r'\b(?:sin (?:(?:hacer|pedir)(?:me|nos)? )?(?:mas )?'
                       r'(?:preguntas?|preguntar\w*|consult\w*|confirm\w*|dialogos?|avisar\w*)'
                       r'|no (?:me )?(?:pregunt|consult)\w+|no hace falta (?:que )?(?:me )?\w+'
                       r'|no (?:quiero|hagas|abras)(?: mas| ningun| ninguna)? (?:dialogos?|preguntas?|consultas?|opciones)'
                       r'|(?<!\bno )(?:elige|escoge|decide|elijas|decidas|escojas|confirma)(?:lo|la|los|las)? tu'
                       r'|(?:lo que|como) (?:tu )?(?:decidas|elijas|veas)|you (?:can )?(?:choose|decide|pick)'
                       r'|(?:do not|don.?t|no need to|without) ask\w*|no (?:more )?(?:questions?|dialogs?))\b')
NOT_WITHOUT = re.compile(r"\b(?:no|nada|nunca|never|nothing|not|don.?t)\b[^.,;:!?\n]{1,80}"
                         r'\b(?:sin (?:pregunt|consult|avis|confirm|que yo|mi )|without (?:ask|tell|check|my ))')
# which job of a queue goes first: three signs, the last one in a sentence that asks
QUEUE = re.compile(r'\b(?:colas?|queue\w*|huecos?|slots?)\b')
JOB = re.compile(r'\b(?:trabajos?|jobs?|tests?|pruebas?|suites?|builds?|compila\w*|deploy\w*|despliegues?|emulado\w*|emulators?'
                 r'|renders?|ejecuci\w*)\b')
ORDER = re.compile(r'\b(?:primer[oa]?|adelant\w*|delante|priori\w*|que orden|first|ahead|(?:which|what) order|jump)\b')
# money is his whatever else the question mentions
EXPENSE = re.compile(r'\b(?:autoriz\w+|authori[sz]\w+|gast\w+|pag(?:o|ar|amos)|spend\w*|pay|dolares|dollars?|euros?|usd|eur)\b|[$€]')
# whether to wait, to go on, or what to do first: whoever works knows it better than he does
GO_ON = re.compile(r'(?:^|[,;:¿]\s*)(?:y |o |entonces |and |so )?(?:sigo|seguimos|continuo|continuamos|prosigo|procedo)\b'
                   r'(?! (?!trabaj|hac|avanz)\w+ndo\b)'
                   r'|\b(?:shall|should|do|can|may) (?:i|we) (?:go on|carry on|continue|proceed|keep going)\b'
                   r'|\b(?:espero|esperamos)\b.*\bo\b|\bo\b.*\b(?:espero|esperamos)\b'
                   r'|\b(?:shall|should|do) (?:i|we)\b(?=.*\bor\b).*\bwait\b'
                   r'|\b(?:que|cual) (?:hago|lanzo|ejecuto|pruebo|corro|empiezo|compilo|arranco)\b.*\b(?:primero|antes)\b'
                   r'|\b(?:what|which) (?:do|should|shall) (?:i|we) (?:do|run|launch|start|build|test)\b.*\bfirst\b')
# the follow-up questions of a batch of resumes, whose one item stands for all of them
RESUMES = re.compile(r'\b(?:reanud\w*|despert\w*|despiert\w*|sesion(?:es)?|sessions?|wake\w*|resum(?:e|es|ing)|paradas?|sonnet'
                     r'|continuamos)\b|^\W*(?:and |y )?(?:est[ao]s|es[ao]s|these|those)\b')
COMMON = frozenset("""a al algo and ante antes are as at be but can como con cual cuales cuando de del desde do does donde
el ella en entre es esa ese eso esta este esto for from ha han has hasta hay how i if in is it la las le lo los mas me mi
mientras my nada no not o of on or para pero por que queda se si sin so sobre su sus tanto te that the this to todo tu un
una uno what when which who why will with y ya yo you your porque esta estan ser son""".split())
ALIKE = 1 / 3                   # of the words of the shorter one: less is another question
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
    said = ' '.join(words(default))
    return bool(CONFIRMS.match(said)) and not WAITS.search(said)


def asks_to_be_asked(quote):
    """True when his words ask to be asked, to see it first or to choose, once what he leaves to the others is taken out."""
    return bool(NOT_WITHOUT.search(util.fold_text(quote)) or ASKS.search(DELEGATES.sub(' ', ' '.join(words(quote)))))


def _asking(question):
    """(the folded text of a question without what goes on meanwhile, its sentences that ask)."""
    text = util.fold_text(re.split(r'\n\s*mientras tanto:', str(question or ''), flags=re.I)[0])
    return text, [one.strip(' ¿?') for one in re.findall(r'[^.?!\n]*\?', text)]


def asks_to_go_on(question):
    """True for a question about whether to wait or go on, or about what to do first."""
    asking = _asking(question)[1]
    return any(GO_ON.search(one) for one in asking) or any(
        re.search(r'\b(?:que|cual|cuales|which|what)\b', one) and re.search(r'\b(?:primero|first)\b', one) and JOB.search(one)
        for one in asking)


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


def _asked(item, read):
    quote = item.get('words')
    if len(words(quote)) < MIN_WORDS:
        return ['words']
    if not any(says(text, quote) for text in read('words')):
        return ['words-unsaid']
    return [] if asks_to_be_asked(quote) else ['discussion']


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
    batch = read('batch', item.get('batch') or '')
    if not batch:
        return ['batch']
    return [f'{state} {target}' for target in dict.fromkeys([*(item.get('targets') or []), *(batch.get('targets') or [])])
            for state in [read('target', target)] if state]


PROOFS = {'authorization': _authorization, 'datum': lambda item, read: [], 'asked': _asked, 'radical': _radical,
          'undetermined': _undetermined, 'cost': _cost}


def missing(item, read):
    """What an item lacks to be admitted, as the names that `EXPLAIN` tells; empty when its reason is proved.

    `read` answers: 'file', path -> the text of a rule that was there before, '' when it was not, None when its folder is gone;
    'words' -> the texts he typed in this session; 'denials' -> what the controls denied in it; 'panel' -> how many members of a
    panel it launched, and with the votes declared, how many of those can be theirs; 'batch', id -> the live batch of
    `resume-approval`, or None; 'target', id -> 'asleep', 'paused', 'approved' or '' for a session to wake."""
    lacks = ['confirmation'] if confirms_what_is_done(item.get('default')) else []
    reason = item.get('reason')
    if reason not in REASONS:
        return lacks + ['reason']
    if reason != 'asked' and asks_queue_order(item.get('question')):
        lacks.append('queue-order')
    elif reason == 'datum' and asks_to_go_on(item.get('question')):
        lacks.append('go-on')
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
    'rule-unsaid': ('--says', 'that sentence is not in the file --rule names, or the file does not count: this session wrote it, '
                              'or nobody committed it. A rule that reserves something to him was there before'),
    'denied': ('--denied', 'the words of the control that denied it, three at least'),
    'denied-unseen': ('--denied', 'no control denied that in this session'),
    'words': ('--words', 'his words asking to be asked or to choose, quoted'),
    'words-unsaid': ('--words', 'those words are in no message of his in this session'),
    'panel': ('--vote', 'one for each member, and the panel launched in this session (agents whose description begins with '
                        '«Panel»; skill panel-de-decision). Without a panel the doubt is not undetermined'),
    'votes-unsaid': ('--vote', 'what each member answered: fewer of them said that it cannot be determined, or that it is radical'),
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
    'go-on': 'whether to wait or go on, and what to do first, is not a datum he has: do first what depends on nothing, launch the '
             'rest in the background, and go on',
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
    asked = ' / '.join(t for t in [str(args.get('ask') or '').strip(), *labels] if t)
    recap = [one for one in recap_questions(args.get('recap')) if _shared(one, asked) < ALIKE]
    return [asked, *recap] if asked or not recap else recap


def recap_questions(recap):
    """The questions of the summary of a closing card: he reads it too. What is quoted or is code asks him nothing."""
    text = re.sub(r'«[^»]*»|`[^`]*`|"[^"\n]*"|“[^”]*”', ' ', recap if isinstance(recap, str) else '')
    return [one.strip() for one in re.findall(r'[^.?!\n]*\?(?=\W|$)', text) if words(one)]


def stems(text):
    """The words of a text that carry its matter, without their endings; all of them when it has no such word."""
    found = set(words(text))
    return {w[:5] for w in found - COMMON} or found


def _shared(one, other):
    """How much of the matter of the shorter of two texts is in the longer one, from 0 to 1."""
    a, b = stems(one), stems(other)
    return len(a & b) / (min(len(a), len(b)) or 1)


def amounts(text):
    """The amounts of money that a text names, as numbers."""
    found = re.findall(r'(\d[\d.,]*)\s*(?:[$€]|(?:d[oó]lares|dollars?|euros?|usd|eur)\b)|[$€]\s*(\d[\d.,]*)', str(text or ''), re.I)
    return {_number(one or two) for one, two in found}


def _number(text):
    """«1.000» and «1,000» are a thousand, and «3,50» is three and a half."""
    return float(re.sub(r'[.,](?=\d{3}(?:\D|$))', '', text.rstrip('.,')).replace(',', '.'))


def _likeness(question, item):
    a, b = set(words(question)), set(words(item.get('question')))
    return len(a & b) / (len(a | b) or 1)


def stands_for(item, question):
    """True when a question is the one of an item: it shares its matter and names the amounts of money of the item. That of a
    batch of resumes also stands for the questions about its sessions."""
    if admitted(item) == 'cost' and RESUMES.search(util.fold_text(question)):
        return True
    return _shared(question, item.get('question')) >= ALIKE and (
        admitted(item) == 'cost' or not amounts(question) or amounts(item.get('question')) <= amounts(question))


def uncovered(questions, items):
    """The questions that no item stands for: each item stands for one, the most alike. The dialog of a batch of resumes asks
    about its sessions in several questions, and its one item stands for those."""
    left = list(questions)
    for item in items:
        own = [q for q in left if stands_for(item, q)]
        if admitted(item) == 'cost':
            left = [q for q in left if q not in own]
        elif own:
            left.remove(max(own, key=lambda q: (_likeness(q, item), _shared(q, item.get('question')))))
    return left


def unlike(event, items):
    """The ids of the items that share hardly a word with any question of the event. Only told: nobody can say by words alone
    that two texts ask the same, and a dialog explains more than its item."""
    texts = asked_texts(event)
    return [i.get('id') for i in items if max((_likeness(t, i) for t in texts), default=0) < 0.05]


def _marked(event):
    args = event.get('tool_input') if isinstance(event.get('tool_input'), dict) else {}
    return [q.get('question') for q in args.get('questions') or [] if isinstance(q, dict)
            for o in q.get('options') or [] if isinstance(o, dict)
            and any(RECOMMENDED.search(str(o.get(part) or '')) for part in ('label', 'description'))]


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
    if not wrong:
        ordering = [q for q in questions if asks_queue_order(q)]
        if ordering and any(admitted(i) != 'asked' for i in items):
            return 'queue-order', (f'pregunta qué trabajo de la cola va primero ({quoted(ordering)}): la cola ya tiene su orden y '
                                   'el trabajo acabaría antes que su respuesta')
        going = [q for q in questions if asks_to_go_on(q)]
        if going and all(admitted(i) == 'datum' for i in items):
            return 'go-on', (f'pregunta si sigue, si espera o qué hace primero ({quoted(going)}): eso lo sabe quien hace el '
                             'trabajo')
    left = uncovered(questions, items)
    if wrong or left:
        if items and len(left) == len(questions):
            wrong.append(f'no es la pregunta de su entrada: {quoted(left)}. Lo admitido es '
                         + quoted([i.get('question') for i in items]))
        elif left:
            wrong.append(f'sin una entrada admitida: {quoted(left)}')
        return 'unadmitted', '; '.join(wrong)
    if _marked(event) and any(admitted(i) == 'undetermined' for i in items):
        return 'recommended', f'recomienda una opción en {quoted(_marked(event))}: quien puede recomendar, decide'
    return None


def quoted(questions):
    return ', '.join(f'«{util.clip(q, 140)}»' for q in questions) or 'un diálogo sin texto'


def judge_dialog(event, queue):
    """What is wrong with a question about to be opened, or None when every one of its questions is admitted."""
    wrong = judge(event, queue)
    return wrong[1] if wrong else None
