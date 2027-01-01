"""The question gate: may this session ask the developer this now.

Two tests, in this order. The reason (`interruptions.judge`): every question names an item that `ask-queue` admitted, in
every session, whoever is present. Then the place: whether he is here decides only where an admitted one is shown. An error
of this control denies the question and keeps it in the log; not knowing whether he is here denies nothing."""
import json
import math
import os
import re
import time
import traceback
from datetime import datetime

from . import answered, census, deny, human_turns, interruptions, meanwhile, providers, session_roles, settings, transcripts, util


ASK_TOOL = 'AskUserQuestion'
WRAP_UP_TOOL = 'mcp__ccd_turn__wrap_up'
PLAN_TOOL = 'ExitPlanMode'
OFFER_TOOL = 'mcp__ccd_session__start_session'


def parked_tool_kind(payload):
    """'plan' for ExitPlanMode, 'offer' for start_session with initiation "offer" (a card the developer must press),
    else None. Both park the session until the developer answers, like a question."""
    tool = payload.get('tool_name')
    if tool == PLAN_TOOL:
        return 'plan'
    if tool == OFFER_TOOL:
        tool_input = payload.get('tool_input')
        if isinstance(tool_input, dict) and str(tool_input.get('initiation') or '').strip().lower() == 'offer':
            return 'offer'
    return None


def asks_developer(payload):
    """True when a PreToolUse payload is a question for the developer: AskUserQuestion, wrap_up with ask/actions or
    a question in its recap, or a tool that waits for the developer's approval (ExitPlanMode outside the plan mode he chose, start_session with
    initiation "offer")."""
    tool = payload.get('tool_name')
    if tool == ASK_TOOL:
        return True
    kind = parked_tool_kind(payload)
    if kind == 'plan' and chose_plan_mode(payload):
        ask_gate_log(payload.get('session_id'), 'allow-plan', tool, 'he put this session in plan mode')
        return False
    if kind:
        return True
    if tool == WRAP_UP_TOOL:
        tool_input = payload.get('tool_input')
        if not isinstance(tool_input, dict):
            return False
        ask, actions = tool_input.get('ask'), tool_input.get('actions')
        return (bool(isinstance(ask, str) and ask.strip()) or bool(actions)
                or bool(interruptions.recap_questions(tool_input.get('recap'))))     # he reads the summary too
    return False


def question_tool(payload):
    """True for the tools that can ask him something: the hook also fires for the ones that archive or clear a session."""
    return payload.get('tool_name') in (ASK_TOOL, WRAP_UP_TOOL, PLAN_TOOL, OFFER_TOOL)


def chose_plan_mode(payload):
    """True when the developer put this session in plan mode: it is in it, and no `EnterPlanMode` of the session itself
    explains it. Not being able to read that far counts as no."""
    if payload.get('permission_mode') != 'plan':
        return False
    path = session_transcript(payload, payload.get('session_id'))
    if not path:
        return True
    deadline = time.monotonic() + ASK_GATE_BUDGET_S
    try:
        for line in human_turns.iter_lines_reverse(path):
            if time.monotonic() > deadline:
                return False
            if b'"EnterPlanMode"' in line and b'"tool_use"' in line:
                return False
            if b'"permissionMode"' in line and b'"user"' in line:
                rec = json.loads(line)
                if isinstance(rec, dict) and human_turns.human_input(rec) and rec.get('permissionMode') != 'plan':
                    return True     # he wrote in another mode and changed it afterwards
    except (OSError, ValueError):
        return False
    return True


# ---------------------------------------------------------------- ask gate

ASK_GATE_PRESENCE_MIN = settings.PRESENCE_MIN  # minutes of genuine input that count as "present" (env ASK_GATE_PRESENCE_MIN)
ASK_GATE_FRESH_MIN = settings.FRESH_MIN  # the last message must be this recent for presence alone to allow a question (env ASK_GATE_FRESH_MIN)
ASK_GATE_DIALOG_MIN = 10         # minutes a cross-project `deny-dialog` entry lets the session ask once
ASK_GATE_BUDGET_S = 1.2          # time budget of the transcript scan; past it nobody knows that he is here, and that is «away»
ASK_GATE_MAX_BYTES = 96 << 20


def ask_gate_dir():
    return os.path.expanduser(os.environ.get('ASK_GATE_DIR', '~/.claude/state/ask-gate'))


def ask_gate_xproject_log():
    return os.path.expanduser(os.environ.get('ASK_GATE_XPROJECT_LOG',
                                             '~/.claude/state/cross-project-message-gate/decisions.log'))


def ask_gate_append(name, line):
    os.makedirs(ask_gate_dir(), exist_ok=True)
    with open(os.path.join(ask_gate_dir(), name), 'a') as fh:
        fh.write(line.rstrip('\n') + '\n')


def ask_gate_log(session, decision, tool, reason, folder=None):
    """One line in decisions.log; one that says that the control itself failed ends with the project of its
    `folder`, for the round of its root (see `control_failures`). Letting a question through also prints its receipt when the wrapper asks for one: without
    it `supervisor-stop-gate` cannot tell a healthy silence from a gate that died, and denies."""
    if decision.startswith('allow') and os.environ.get('ASK_GATE_RECEIPT'):
        print('ask-gate: allowed')
    try:
        clean = re.sub(r'\s+', ' ', str(reason))
        ask_gate_append('decisions.log', '\t'.join((
            datetime.now().strftime('%Y-%m-%d %H:%M:%S'), str(session or '')[:8], decision, str(tool or ''), clean,
            *([project_of(folder or os.getcwd())] if decision in CONTROL_FAILED else ()))))
    except Exception:
        pass


def project_of(folder):
    """The project of a folder as the queue names it, or the folder when nobody can tell."""
    try:
        return providers.ask_queue_module().project_root(folder)
    except (Exception, SystemExit):
        return os.path.realpath(folder)


def ask_gate_error(text):
    try:
        ask_gate_append('errors.log', f'{util.now_iso()} {text}')
    except Exception:
        pass


def ask_gate_presence_minutes():
    try:
        value = float(os.environ.get('ASK_GATE_PRESENCE_MIN', ''))
        if value > 0:
            return value
    except ValueError:
        pass
    return float(ASK_GATE_PRESENCE_MIN)


def ask_gate_dialog_minutes():
    """Minutes during which a dialog the developer answered in this session counts as their presence: 0 = off (the
    default), math.inf = `no-limit` (it never expires). Env ASK_GATE_DIALOG_PRESENCE_MIN wins over the config and takes
    the same values (a number or `no-limit`); an env value that is neither is ignored."""
    raw = os.environ.get('ASK_GATE_DIALOG_PRESENCE_MIN', '').strip()
    if raw == 'no-limit':
        return math.inf
    try:
        value = float(raw)
        if math.isfinite(value) and value >= 0:
            return value
    except ValueError:
        pass
    return float(settings.DIALOG_PRESENCE_MIN)


def dialog_clause():
    """The sentence fragment the deny texts add about the dialog window; empty while the option is off."""
    minutes = ask_gate_dialog_minutes()
    if minutes <= 0:
        return ''
    return ' ni ha contestado ningún diálogo en esta sesión' if math.isinf(minutes) \
        else f' ni ha contestado un diálogo en esta sesión hace menos de {minutes:g} min'


def session_transcript(payload, session):
    """The transcript file of this session, from the payload or from the session files, else None."""
    path = payload.get('transcript_path')
    if not (isinstance(path, str) and os.path.isfile(path)):
        path = transcripts.session_files(session, payload.get('cwd'))[0]
    return path or None


def dialog_answer_age(path, now):
    """Seconds since the developer answered a dialog of this session inside the dialog window, else None. Always None
    while `dialog_presence_min` is off (nothing is read). A search that runs out of time extends nothing: None, logged."""
    minutes = ask_gate_dialog_minutes()
    if minutes <= 0 or not path:
        return None
    try:
        when = human_turns.last_dialog_answer(path, now - minutes * 60)
    except TimeoutError:
        ask_gate_error(f'{os.path.basename(path)[:8]} dialog scan over budget: it extends nothing')
        return None
    return None if when is None else now - when


def ask_gate_fresh_minutes():
    try:
        value = float(os.environ.get('ASK_GATE_FRESH_MIN', ''))
        if value > 0:
            return value
    except ValueError:
        pass
    return float(ASK_GATE_FRESH_MIN)


# The developer's last message, inside the presence window, explicitly asks to be asked (accents and case are folded away first).
_RE_ASK_ME = re.compile(r'\b(?:pregunt[ae]me|pregunta(?:me)?\s+antes|consultame|dame\s+opciones|dejame\s+elegir|elijo\s+yo'
                        r'|quiero\s+(?:elegir|decidir)|ask\s+me)\b')


def asks_to_be_asked(text):
    """True when a developer message explicitly requests to be asked (pregúntame, dame opciones, ask me...)."""
    return bool(_RE_ASK_ME.search(util.fold_text(text)))


def ask_gate_disabled():
    return os.environ.get('ASK_GATE', '').strip().lower() == 'off' \
        or os.path.exists(os.path.join(ask_gate_dir(), 'disabled'))


def recent_deny_dialog(session, now):
    """True when the cross-project gate sent this session to a dialog (`deny-dialog`) within the last minutes."""
    try:
        with open(ask_gate_xproject_log(), 'rb') as fh:
            fh.seek(0, 2)
            fh.seek(max(0, fh.tell() - 262144))
            lines = fh.read().decode('utf-8', 'replace').splitlines()
    except OSError:
        return False
    for line in reversed(lines):
        cols = line.split('\t')
        if len(cols) < 3 or cols[1] != session[:8] or cols[2] != 'deny-dialog':
            continue
        try:
            when = time.mktime(time.strptime(cols[0], '%Y-%m-%d %H:%M:%S'))
        except ValueError:
            continue
        if -60 <= now - when <= ASK_GATE_DIALOG_MIN * 60:
            return True
    return False


QUESTION_TOOLS = (ASK_TOOL, WRAP_UP_TOOL)
_last_judged = (None, None)     # the payload judged last in this process and its judgement: one hook run asks twice


def judged(payload):
    """(code, text, items) of the reason test of a question: code None when every question is admitted, with its items.
    Never raises: what cannot be judged is the code `error`, which is denied like the others."""
    global _last_judged
    if _last_judged[0] is payload:
        return _last_judged[1]
    found = {}

    def queue(ids):
        found.update(providers.ask_queue_module().items_for_gate(ids))
        for item in found.values():
            item['card_shown'] = card_shown(item, payload)
        return found
    try:
        wrong = interruptions.judge(payload, queue)
        result = (*wrong, []) if wrong else (None, '', [found[i] for i in interruptions.named_ids(payload)])
    except Exception as exc:
        ask_gate_error(f'{str(payload.get("session_id") or "")[:8]} {payload.get("tool_name")} question not judged: '
                       f'{asked(payload)}\n' + traceback.format_exc().rstrip())
        result = 'error', f'{type(exc).__name__}: {util.clip(exc, 160)}', []
    _last_judged = payload, result
    return result


def asked(payload):
    """The questions of a payload, as the log keeps them."""
    try:
        return interruptions.quoted(interruptions.asked_texts(payload))
    except Exception:
        return 'unreadable question'


def admitted_for(payload):
    """What the log says of the items of an admitted question: reason and id, and who signed it."""
    return ' '.join(f'{i["admitted"]} {i["id"]}{" signed" if i.get("signed") else ""}' for i in judged(payload)[2])


def reason_denial(payload, session):
    """The deny json of a question without an admitted reason, logged with its text, else ''."""
    code, wrong, _ = judged(payload)
    if not code:
        return ''
    ask_gate_log(session, f'deny-{code}', payload.get('tool_name'), f'{asked(payload)}: {wrong}', payload.get('cwd'))
    role, lock = session_roles.session_role(session, payload.get('cwd'))
    if code == 'unsigned' and role != 'owner':
        lock = root_that_signs(payload.get('cwd'))      # it signs, whoever asks: its questions session is not «supervised»
    elif role != 'supervised':
        lock = None
    return deny.deny_reason(code, wrong, payload.get('tool_name') == WRAP_UP_TOOL, lock)


def root_that_signs(directory):
    """The live lock of the root that signs the questions of the project of a folder, or None."""
    try:
        from . import signing
        return signing.root_of(providers.ask_queue_module().project_root(directory))[0]
    except (Exception, SystemExit):
        return None


CONTROL_FAILED = 'deny-error', 'deny-timeout'


def control_failures(checkout, since):
    """[(when, the question and why)] of the dialogs of a project that were denied since an epoch because the control itself
    failed, oldest first. A row without its project, from before, is nobody's."""
    found, ours, mine = [], {}, project_of(checkout)
    try:
        with open(os.path.join(ask_gate_dir(), 'decisions.log'), encoding='utf-8', errors='replace') as fh:
            for line in fh:
                cols = line.rstrip('\n').split('\t')
                if len(cols) != 6 or cols[2] not in CONTROL_FAILED:
                    continue
                when = util.parse_ts(cols[0]) or 0
                if when < since:
                    continue
                if cols[5] not in ours:         # the wrapper, which loads nothing, writes the folder alone
                    ours[cols[5]] = project_of(cols[5]) == mine
                if ours[cols[5]]:
                    found.append((when, cols[4]))
    except OSError:
        pass
    return found


def card_marker(item_id):
    return os.path.join(ask_gate_dir(), 'card-shown', os.path.basename(item_id))


def card_shown(item, payload):
    """True when this item was already shown in a closing card, by another call than this one, in a session that can still
    answer it."""
    try:
        with open(card_marker(item['id'])) as fh:
            shown, _, where = fh.read().strip().partition(' ')
    except OSError:
        return False
    if where and providers.ask_queue_module().session_gone(where, item.get('project')) is True:
        return False
    call = str(payload.get('tool_use_id') or '')
    return not call or shown != call


def mark_card(payload, session):
    """Remember that the items of an allowed closing card were shown: each one is shown that way once."""
    if payload.get('tool_name') != WRAP_UP_TOOL:
        return
    try:
        for item in judged(payload)[2]:
            os.makedirs(os.path.dirname(card_marker(item['id'])), exist_ok=True)
            with open(card_marker(item['id']), 'w') as fh:
                fh.write(f'{payload.get("tool_use_id") or "-"} {session}\n')
    except OSError:
        ask_gate_error(f'{session[:8]} card marker\n' + traceback.format_exc().rstrip())


def dialog_result(payload, session, opened):
    """Tell the queue whether the dialog of this question opens, so that an item marked as asked counts only when he sees it.
    Never raises: the verdict does not depend on it."""
    if payload.get('tool_name') != ASK_TOOL:
        return
    try:
        ids = interruptions.named_ids(payload)
        if ids:
            providers.ask_queue_module().dialog_result(set(ids), opened)
    except Exception:
        ask_gate_error(f'{session[:8]} {ASK_TOOL} its mark as asked was not settled\n' + traceback.format_exc().rstrip())


def ask_gate_backstop(payload, session):
    """The deny json of a question of the lock owner that repeats an answered decision or has no admitted reason, else ''.
    The owner reaches it with nothing but the «Mientras tanto» line left to check. Never raises."""
    stopped = repeated(payload, session) or reason_denial(payload, session)
    if not stopped:
        mark_card(payload, session)
    return stopped


def repeated(payload, session):
    """The deny json when an AskUserQuestion repeats a decision already answered, else ''. Never raises."""
    tool_input = payload.get('tool_input')
    if payload.get('tool_name') != ASK_TOOL or not isinstance(tool_input, dict):
        return ''
    try:
        ids = answered.ask_source_ids(tool_input)
        if ids:
            found = providers.ask_queue_module().find_items(set(ids))
            done = [(i, found[i]) for i in ids if i in found and found[i].get('status') in ('answered', 'closed')]
            if done:
                ask_gate_log(session, 'deny-answered', ASK_TOOL, ', '.join(i for i, _ in done))
                return answered.deny_answered(done)
            waiting = list(found.values())
        else:
            waiting = []
        mine = [(q, answered.norm_question(q)) for q in answered.ask_questions(tool_input)]
        path = payload.get('transcript_path')
        if not (isinstance(path, str) and os.path.isfile(path)):
            path = transcripts.session_files(session, payload.get('cwd'))[0]
        if mine and path:
            for stamp, question, answer in answered.answered_questions(path, time.time() - answered.ASK_GATE_DUP_HOURS * 3600):
                later = interruptions.is_later(answer)
                if later and time.time() - stamp >= answered.LATER_S or any(interruptions.is_no_answer(one, answer) for one in waiting):
                    continue
                old = answered.norm_question(question)
                if any(answered.similar_questions(new, old) for _, new in mine):
                    if later:
                        ask_gate_log(session, 'deny-later', ASK_TOOL, f'he put it off {int(time.time() - stamp)} s ago')
                        return answered.deny_later(question, stamp)
                    ask_gate_log(session, 'deny-duplicate', ASK_TOOL,
                                 f'same question answered {int(time.time() - stamp)} s ago')
                    return answered.deny_duplicate(question, stamp, answer)
    except Exception:
        ask_gate_error(f'{session[:8]} {ASK_TOOL} backstop\n' + traceback.format_exc().rstrip())
    return ''


def his_yes(items, session):
    """True when every item is the authorization of something he ordered in this session: a control denied it here, or it
    carries his order."""
    return bool(items) and all(
        i.get('admitted') == 'authorization' and (i.get('denied') or i.get('order'))
        and {i.get('session'), i.get('host_session')} & {session, *census.session_aliases(session)} for i in items)


def belongs_here(items, session):
    """True when an admitted question is shown where he is present: he asked to choose, or it is his yes to what he ordered
    here. Every other one is shown in the questions session."""
    return all(i.get('admitted') == 'asked' or his_yes([i], session) for i in items)


def present_verdict(payload, session, now, minutes, proven=False):
    """(what, why) when the developer is driving this session in person, else None: the place of an admitted question in a
    supervised session and in the supervisor. For a tool that asks nothing (the message control) it is only his presence.
    A caller that grants something on it passes `proven`: then a record that only may be his does not count.

    A question that has no admitted reason answers too: the caller's next check, `ask_gate_backstop`, denies it by name. For a
    question, a search of his last message that runs out of time is raised (TimeoutError): not known is not here."""
    if payload.get('tool_name') not in QUESTION_TOOLS:
        try:
            return presence(payload, session, now, minutes, proven=proven)
        except TimeoutError:
            ask_gate_error(f'{str(session)[:8]} presence scan over budget: counted as away')
            return None
    code, wrong, items = judged(payload)
    if code:
        return code, wrong
    if not belongs_here(items, session):
        return None
    here = presence(payload, session, now, minutes, his_yes(items, session), proven)
    return here and (here[0], f'{admitted_for(payload)}: {here[1]}')


def presence(payload, session, now, minutes, ordered=False, proven=False):
    """('dialog' | 'present', reason) when the developer is driving this session in person, else None. That is
    when their genuine message here is less than ASK_GATE_FRESH_MIN old, or inside the presence window and asks to be
    asked, or inside the presence window while another gate (cross-project) sent this session to a dialog for an order
    given here. With `dialog_presence_min` on, a dialog they answered here inside that window counts like a fresh
    message, and with `ordered` (what waits is his yes to an order of this session) any message inside the presence window is
    enough. Raises TimeoutError when the transcript is too big to scan in budget: not known."""
    path = session_transcript(payload, session)
    answered_age = None
    last = human_turns.last_proven_human_input if proven else human_turns.last_human_input
    seen = last(path, now - minutes * 60, True) if path else None
    if ask_gate_dialog_minutes() > 0 and not (seen and now - seen[0] < ask_gate_fresh_minutes() * 60):
        answered_age = dialog_answer_age(path, now)  # a stale typed message newer than the dialog must not hide it
    if seen is None and answered_age is None:
        return None
    age, said = (now - seen[0], seen[1]) if seen is not None else (answered_age, '')
    if answered_age is not None:
        age = min(age, answered_age)
    if recent_deny_dialog(session, now):
        return 'dialog', f'cross-project dialog, developer input {int(age)} s ago'
    if seen is not None and (ordered or now - seen[0] < ask_gate_fresh_minutes() * 60 or asks_to_be_asked(said)):
        return 'present', f'developer input {int(now - seen[0])} s ago'
    if answered_age is not None:
        return 'present', f'developer answered a dialog {int(answered_age)} s ago'
    return None


DETACH_MARKER_KEEP_DAYS = 30   # a deny-once marker older than this is pruned when a new one is written


def detach_marker_dir():
    return os.path.join(ask_gate_dir(), 'detach-asked')


def prune_detach_markers(now):
    """Remove the deny-once markers older than DETACH_MARKER_KEEP_DAYS. Never raises."""
    try:
        for name in os.listdir(detach_marker_dir()):
            path = os.path.join(detach_marker_dir(), name)
            try:
                if now - os.path.getmtime(path) > DETACH_MARKER_KEEP_DAYS * 86400:
                    os.remove(path)
            except OSError:
                pass
    except OSError:
        pass


def mailbox_lineage_decision(session, tool, what='question mailbox'):
    """'' (allow) or the deny json for the questions session. A questions session that still hangs from another session
    in the app's sidebar shows its dialogs in that session's window: it is denied once, told to detach itself and retry;
    every later question of the same session is not denied for that (the app may refuse the detach). Only the marker's existence
    counts, whatever it holds. Fail open: no record, an unreadable one, or a marker that cannot be written allows."""
    try:
        record = session_roles.app_record_of_cli(session)
        parent = session_roles.hangs_from(record)
    except Exception:
        ask_gate_error(f'{session[:8]} {tool} lineage\n' + traceback.format_exc().rstrip())
        record, parent = None, None
    if parent is None:
        ask_gate_log(session, 'allow-mailbox', tool, what)
        return ''
    local = record.get('sessionId') if isinstance(record.get('sessionId'), str) and record.get('sessionId') else session
    marker = os.path.join(detach_marker_dir(), os.path.basename(local))
    if os.path.lexists(marker):
        ask_gate_log(session, 'allow-mailbox-attached', tool, f'{what}: still hangs from {parent}; denied once already')
        return ''
    try:
        now = time.time()
        os.makedirs(detach_marker_dir(), exist_ok=True)
        prune_detach_markers(now)
        with open(marker, 'w') as fh:
            json.dump({'parent': parent, 'at': int(now)}, fh)
    except Exception:
        ask_gate_error(f'{session[:8]} {tool} detach marker\n' + traceback.format_exc().rstrip())
        ask_gate_log(session, 'allow-mailbox-attached', tool, f'{what}: hangs from {parent}; marker not written, failing open')
        return ''
    ask_gate_log(session, 'deny-mailbox-attached', tool, f'hangs from {parent}')
    return deny.deny_attached_mailbox(parent)


def allow(payload, session, decision, reason):
    """'' (allow, logged as `decision`) for a question the gate lets through, unless its dialog does not say what goes on
    while it waits (see meanwhile.verdict): then that deny json."""
    stopped = meanwhile.verdict(payload, session)
    if not stopped:
        ask_gate_log(session, decision, payload.get('tool_name'), f'{admitted_for(payload)}: {reason}')
    return stopped


def ask_gate_decide(payload, locks):
    """'' (allow) or the deny json for a developer question from a session that owns no supervisor lock."""
    session, tool = str(payload.get('session_id') or ''), payload.get('tool_name')
    try:
        if ask_gate_disabled():
            ask_gate_log(session, 'allow-off', tool, 'kill switch')
            return ''
        stopped = _decide(payload, locks, session, tool)
        if not stopped:
            mark_card(payload, session)
        dialog_result(payload, session, not stopped)
        return stopped
    except TimeoutError:        # an error never opens a dialog, and not knowing that he is here is one (I11)
        return presence_unread(payload, session)
    except Exception as exc:
        ask_gate_error(f'{session[:8]} {tool} {asked(payload)}\n' + traceback.format_exc().rstrip())
        ask_gate_log(session, 'deny-error', tool, f'{asked(payload)}: {type(exc).__name__}: {exc}', payload.get('cwd'))
        return deny.deny_reason('error', f'{type(exc).__name__}: {util.clip(exc, 160)}', tool == WRAP_UP_TOOL)


def presence_unread(payload, session):
    """The deny json when the search of his last message ran out of time: the item stays in the queue, with its clock."""
    ask_gate_log(session, 'deny-timeout', payload.get('tool_name'), f'{admitted_for(payload)}: the search of his last message ran out '
                 'of time; counted as away', payload.get('cwd'))
    dialog_result(payload, session, False)
    return deny.deny_unread()


def _decide(payload, locks, session, tool):
    role, lock = session_roles.session_role(session, payload.get('cwd'))
    parked = parked_tool_kind(payload)
    if parked:
        ask_gate_log(session, f'deny-{parked}', tool, f'{role}: a {parked} waits for the developer')
        return deny.deny_parked_tool(parked, lock if role in ('supervised', 'owner') else None)
    stopped = repeated(payload, session) or reason_denial(payload, session)
    if stopped:
        return stopped
    # From here on every question is admitted, and only the place is decided
    now, minutes = time.time(), ask_gate_presence_minutes()
    if role == 'mailbox' or role == 'free' and session_roles.is_mailbox_session(session, locks, payload.get('cwd')):
        return mailbox_lineage_decision(session, tool, admitted_for(payload))
    if role == 'supervised':
        # While a supervision of the project is alive, the rest is shown in the questions session
        verdict = present_verdict(payload, session, now, minutes)
        if verdict:
            return allow(payload, session, f'allow-{verdict[0]}-supervised', verdict[1])
        ask_gate_log(session, 'deny-supervised', tool, f'{admitted_for(payload)}: live lock {(lock or {}).get("key") or "?"}')
        return deny.deny_supervised(lock, minutes)
    if tool == WRAP_UP_TOOL:        # a closing card stops nothing: it waits for him in the session, shown once
        return allow(payload, session, 'allow-card', 'the closing card of a session without a supervisor')
    if recent_deny_dialog(session, now):
        return allow(payload, session, 'allow-dialog', 'the cross-project gate sent this session to a dialog')
    path = session_transcript(payload, session)
    if not path:
        return allow(payload, session, 'allow-no-transcript', 'no transcript to judge presence from')
    fresh = ask_gate_fresh_minutes()
    seen = human_turns.last_human_input(path, now - minutes * 60, True)
    answered_age = dialog_answer_age(path, now)
    age = now - seen[0] if seen else None
    if seen and age < fresh * 60:
        return allow(payload, session, 'allow-fresh', f'developer input {int(age)} s ago')
    if seen and asks_to_be_asked(seen[1]):
        return allow(payload, session, 'allow-requested', f'developer asked to be asked, {int(age)} s ago')
    if seen and his_yes(judged(payload)[2], session):
        return allow(payload, session, 'allow-ordered', f'his yes to an order of this session, {int(age)} s ago')
    if answered_age is not None:
        return allow(payload, session, 'allow-dialog-answered', f'developer answered a dialog {int(answered_age)} s ago')
    if seen:
        ask_gate_log(session, 'deny-stale-presence', tool, f'{admitted_for(payload)}: last developer input {int(age)} s ago '
                     f'(fresh window {fresh:g} min), no request to be asked')
        return deny.deny_absent(minutes, age, fresh, cwd=payload.get('cwd'))
    ask_gate_log(session, 'deny-absent', tool, f'{admitted_for(payload)}: no developer input in {minutes:g} min')
    return deny.deny_absent(minutes, cwd=payload.get('cwd'))
