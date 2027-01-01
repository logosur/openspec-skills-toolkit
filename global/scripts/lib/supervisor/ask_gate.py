"""The question gate: may this session open a dialog to the developer now."""
import json
import math
import os
import re
import time
import traceback
from datetime import datetime

from . import answered, deny, human_turns, meanwhile, providers, session_roles, settings, transcripts, util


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
    """True when a PreToolUse payload is a question for the developer: AskUserQuestion, wrap_up with ask/actions, or
    a tool that waits for the developer's approval (ExitPlanMode, start_session with initiation "offer")."""
    tool = payload.get('tool_name')
    if tool == ASK_TOOL:
        return True
    if parked_tool_kind(payload):
        return True
    if tool == WRAP_UP_TOOL:
        tool_input = payload.get('tool_input')
        if not isinstance(tool_input, dict):
            return False
        ask, actions = tool_input.get('ask'), tool_input.get('actions')
        return bool(isinstance(ask, str) and ask.strip()) or bool(actions)
    return False


# ---------------------------------------------------------------- ask gate
# A session that is NOT a lock owner may not ask the developer while they are away. The deny text sends it to
# the decision panel (hard limits go to ask-queue). Fail open: any error allows the question and is logged.

ASK_GATE_PRESENCE_MIN = settings.PRESENCE_MIN  # minutes of genuine input that count as "present" (env ASK_GATE_PRESENCE_MIN)
ASK_GATE_FRESH_MIN = settings.FRESH_MIN  # the last message must be this recent for presence alone to allow a question (env ASK_GATE_FRESH_MIN)
ASK_GATE_DIALOG_MIN = 10         # minutes a cross-project `deny-dialog` entry lets the session ask once
ASK_GATE_BUDGET_S = 1.2          # time budget of the transcript scan; past it the gate allows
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


def ask_gate_log(session, decision, tool, reason):
    try:
        clean = re.sub(r'\s+', ' ', str(reason))
        ask_gate_append('decisions.log', '\t'.join((
            datetime.now().strftime('%Y-%m-%d %H:%M:%S'), str(session or '')[:8], decision, str(tool or ''), clean)))
    except Exception:
        pass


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
    while `dialog_presence_min` is off (nothing is read). Raises TimeoutError like the presence scan."""
    minutes = ask_gate_dialog_minutes()
    if minutes <= 0 or not path:
        return None
    when = human_turns.last_dialog_answer(path, now - minutes * 60)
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


def ask_gate_backstop(payload, session):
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
        mine = [(q, answered.norm_question(q)) for q in answered.ask_questions(tool_input)]
        path = payload.get('transcript_path')
        if not (isinstance(path, str) and os.path.isfile(path)):
            path = transcripts.session_files(session, payload.get('cwd'))[0]
        if mine and path:
            for stamp, question, answer in answered.answered_questions(path, time.time() - answered.ASK_GATE_DUP_HOURS * 3600):
                old = answered.norm_question(question)
                if any(answered.similar_questions(new, old) for _, new in mine):
                    ask_gate_log(session, 'deny-duplicate', ASK_TOOL,
                                 f'same question answered {int(time.time() - stamp)} s ago')
                    return answered.deny_duplicate(question, stamp, answer)
    except Exception:
        ask_gate_error(f'{session[:8]} {ASK_TOOL} backstop\n' + traceback.format_exc().rstrip())
    return ''


def developer_present(payload, session, now=None, minutes=None):
    """Epoch of the developer's newest genuine input in this session within the presence window, else None (also when
    there is no transcript or its scan runs over budget: unknown counts as away)."""
    now = time.time() if now is None else now
    minutes = ask_gate_presence_minutes() if minutes is None else minutes
    path = session_transcript(payload, session)
    if not path:
        return None
    try:
        seen = human_turns.last_human_input(path, now - minutes * 60)
        if seen is None and ask_gate_dialog_minutes() > 0:   # the optional window of an answered dialog
            seen = human_turns.last_dialog_answer(path, now - ask_gate_dialog_minutes() * 60)
        return seen
    except TimeoutError:
        return None


def present_verdict(payload, session, now, minutes, proven=False):
    """('dialog' | 'present', reason) when the developer is driving this session in person, else None. That is
    when their genuine message here is less than ASK_GATE_FRESH_MIN old, or inside the presence window and asks to be
    asked, or inside the presence window while another gate (cross-project) sent this session to a dialog for an order
    given here. With `dialog_presence_min` on, a dialog they answered here inside that window counts like a fresh
    message. Used for supervised sessions and for the supervisor itself. A caller that grants something on it passes
    `proven`: then a record that only may be theirs does not count. Never raises TimeoutError: a transcript too big to
    scan in budget counts as away."""
    path = session_transcript(payload, session)
    answered_age = None
    try:
        last = human_turns.last_proven_human_input if proven else human_turns.last_human_input
        seen = last(path, now - minutes * 60, True) if path else None
        if ask_gate_dialog_minutes() > 0 and not (seen and now - seen[0] < ask_gate_fresh_minutes() * 60):
            answered_age = dialog_answer_age(path, now)  # a stale typed message newer than the dialog must not hide it
    except TimeoutError:
        ask_gate_error(f'{str(session)[:8]} presence scan over budget: counted as away')
        seen, answered_age = None, None  # unknown counts as away
    if seen is None and answered_age is None:
        return None
    age, said = (now - seen[0], seen[1]) if seen is not None else (answered_age, '')
    if answered_age is not None:
        age = min(age, answered_age)
    if recent_deny_dialog(session, now):
        return 'dialog', f'cross-project dialog, developer input {int(age)} s ago'
    if seen is not None and (now - seen[0] < ask_gate_fresh_minutes() * 60 or asks_to_be_asked(said)):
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


def mailbox_lineage_decision(session, tool):
    """'' (allow) or the deny json for the questions session. A questions session that still hangs from another session
    in the app's sidebar shows its dialogs in that session's window: it is denied once, told to detach itself and retry;
    every later question of the same session is allowed (the app may refuse the detach). Only the marker's existence
    counts, whatever it holds. Fail open: no record, an unreadable one, or a marker that cannot be written allows."""
    try:
        record = session_roles.app_record_of_cli(session)
        parent = session_roles.hangs_from(record)
    except Exception:
        ask_gate_error(f'{session[:8]} {tool} lineage\n' + traceback.format_exc().rstrip())
        record, parent = None, None
    if parent is None:
        ask_gate_log(session, 'allow-mailbox', tool, 'question mailbox')
        return ''
    local = record.get('sessionId') if isinstance(record.get('sessionId'), str) and record.get('sessionId') else session
    marker = os.path.join(detach_marker_dir(), os.path.basename(local))
    if os.path.lexists(marker):
        ask_gate_log(session, 'allow-mailbox-attached', tool, f'still hangs from {parent}; denied once already')
        return ''
    try:
        now = time.time()
        os.makedirs(detach_marker_dir(), exist_ok=True)
        prune_detach_markers(now)
        with open(marker, 'w') as fh:
            json.dump({'parent': parent, 'at': int(now)}, fh)
    except Exception:
        ask_gate_error(f'{session[:8]} {tool} detach marker\n' + traceback.format_exc().rstrip())
        ask_gate_log(session, 'allow-mailbox-attached', tool, f'hangs from {parent}; marker not written, failing open')
        return ''
    ask_gate_log(session, 'deny-mailbox-attached', tool, f'hangs from {parent}')
    return deny.deny_attached_mailbox(parent)


def free_dialog_age(path, now, session):
    """dialog_answer_age for a free session: a scan over budget counts as away (None) and is logged, never raised."""
    try:
        return dialog_answer_age(path, now)
    except TimeoutError:
        ask_gate_error(f'{str(session)[:8]} dialog scan over budget: counted as away')
        return None


def allow(payload, session, decision, reason):
    """'' (allow, logged as `decision`) for a question the gate lets through, unless its dialog does not say what goes on
    while it waits (see meanwhile.verdict): then that deny json."""
    stopped = meanwhile.verdict(payload, session)
    if not stopped:
        ask_gate_log(session, decision, payload.get('tool_name'), reason)
    return stopped


def ask_gate_decide(payload, locks):
    """'' (allow) or the deny json for a developer question from a session that owns no supervisor lock."""
    session, tool = str(payload.get('session_id') or ''), payload.get('tool_name')
    try:
        if ask_gate_disabled():
            ask_gate_log(session, 'allow-off', tool, 'kill switch')
            return ''
        repeated = ask_gate_backstop(payload, session)
        if repeated:
            return repeated
        now = time.time()
        minutes = ask_gate_presence_minutes()
        # While a supervision of the project is alive, a session under it asks the developer only when they are
        # driving it (see present_verdict); the rest is batched at the very end. Free sessions keep the logic below.
        role, lock = session_roles.session_role(session, payload.get('cwd'))
        parked = parked_tool_kind(payload)
        if parked:
            # A plan to approve or an offered session waits for the developer like a question, but a free session
            # (the developer in front of it) and the mailbox may use them; only supervised sessions and owners are denied
            if role in ('supervised', 'owner'):
                ask_gate_log(session, f'deny-{parked}', tool, f'{role}: a {parked} waits for the developer')
                return deny.deny_parked_tool(parked, lock)
            ask_gate_log(session, f'allow-{parked}', tool, f'{role} session')
            return ''
        if role == 'mailbox':
            return mailbox_lineage_decision(session, tool)
        if role == 'supervised':
            # A supervisor stays on guard after the final batch, so every session of the project stays supervised.
            # One the developer is driving in person may ask exactly as a free session may (no more): their message
            # less than ASK_GATE_FRESH_MIN old, or one inside the presence window that asks to be asked. The dialog the
            # cross-project gate offers for an order given there only needs presence.
            verdict = present_verdict(payload, session, now, minutes)
            if verdict:
                return allow(payload, session, f'allow-{verdict[0]}-supervised', verdict[1])
            ask_gate_log(session, 'deny-supervised', tool, f'live lock {(lock or {}).get("key") or "?"}')
            return deny.deny_supervised(lock, minutes)
        # Only a free session (the developer in front of it) may use the dialog the cross-project gate offered; a
        # supervised one was handled above, because a dialog there would park it waiting for the developer.
        if recent_deny_dialog(session, now):
            return allow(payload, session, 'allow-dialog', 'the cross-project gate sent this session to a dialog')
        path = payload.get('transcript_path')
        if not (isinstance(path, str) and os.path.isfile(path)):
            path = transcripts.session_files(session, payload.get('cwd'))[0]
        if not path:
            return allow(payload, session, 'allow-no-transcript', 'no transcript to judge presence from')
        fresh = ask_gate_fresh_minutes()
        try:
            seen = human_turns.last_human_input(path, now - minutes * 60, True)
        except TimeoutError:
            # A transcript too big to scan in budget is not proof of presence: treat it as absent
            if session_roles.is_mailbox_session(session, locks, payload.get('cwd')):
                ask_gate_log(session, 'allow-mailbox', tool, 'question mailbox')
                return ''
            ask_gate_log(session, 'deny-timeout', tool, 'transcript scan over budget; counted as absent')
            return deny.deny_absent(minutes, cwd=payload.get('cwd'))
        if seen is not None:
            when, said = seen
            age = now - when
            if age < fresh * 60:
                return allow(payload, session, 'allow-fresh', f'developer input {int(age)} s ago')
            if asks_to_be_asked(said):
                return allow(payload, session, 'allow-requested', f'developer asked to be asked, {int(age)} s ago')
            answered_age = free_dialog_age(path, now, session)
            if answered_age is not None:
                return allow(payload, session, 'allow-dialog-answered', f'developer answered a dialog {int(answered_age)} s ago')
            if session_roles.is_mailbox_session(session, locks, payload.get('cwd')):
                ask_gate_log(session, 'allow-mailbox', tool, 'question mailbox')
                return ''
            ask_gate_log(session, 'deny-stale-presence', tool,
                         f'last developer input {int(age)} s ago (fresh window {fresh:g} min), no request to be asked')
            return deny.deny_absent(minutes, age, fresh, cwd=payload.get('cwd'))
        answered_age = free_dialog_age(path, now, session)
        if answered_age is not None:
            return allow(payload, session, 'allow-dialog-answered', f'developer answered a dialog {int(answered_age)} s ago')
        if session_roles.is_mailbox_session(session, locks, payload.get('cwd')):
            ask_gate_log(session, 'allow-mailbox', tool, 'question mailbox')
            return ''
        ask_gate_log(session, 'deny-absent', tool, f'no developer input in {minutes:g} min')
        return deny.deny_absent(minutes, cwd=payload.get('cwd'))
    except Exception:
        ask_gate_error(f'{session[:8]} {tool}\n' + traceback.format_exc().rstrip())
        ask_gate_log(session, 'allow-error', tool, 'gate failed; failing open')
        return ''
