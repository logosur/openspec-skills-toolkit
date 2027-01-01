"""The entry of `supervisor-lock hook`, and the whole path of a question to the developer.

The hook has four seconds for everything and runs before every question of every session. Most of them went in loading the
modules of the end of a turn and of the start of a session, which decide nothing about a question: a question is answered
here, and only the other events load `hook.py` and what it brings."""
import json
import sys
import time
import traceback

from . import appindex, ask_gate, census, deny, lock as lock_mod, meanwhile, session_roles, util


def main():
    """`supervisor-lock hook`: one event on the standard input, and a decision, a context or nothing on the output."""
    raw = sys.stdin.read()
    try:
        payload = json.loads(raw)
        question = payload['hook_event_name'] == 'PreToolUse' and ask_gate.question_tool(payload)
    except Exception:
        question = False            # `hook.py` logs what is wrong with it
    if not question:
        from . import hook
        return hook.answer(raw)
    try:
        out = answer(payload) if ask_gate.asks_developer(payload) else ''
    except Exception:
        ask_gate.ask_gate_error(traceback.format_exc().rstrip())      # nothing printed: the wrapper denies
        return 0
    if out:
        print(out)
    return 0


def answer(payload):
    """'' or the json of the decision, with one reading of the roles and of the app records for the whole run."""
    session_roles.MEMO = {}
    try:
        with appindex.one_run():
            return decide(payload, lock_mod.read_locks())
    finally:
        session_roles.MEMO = None


def decide(payload, locks):
    """'' (the question opens) or the deny json, for the session that owns a lock and for every other one."""
    session = payload.get('session_id')
    local = census.local_owner_of(session, locks) if locks else None
    denied = (ask_gate.ask_gate_decide(payload, locks) if local is None
              else _of_the_owner(payload, locks[local], local, session))
    return deny.told(denied, session)


def _of_the_owner(payload, owner, local, session):
    tool = payload.get('tool_name')
    if ask_gate.ask_gate_disabled():    # the switch frees the supervisor too, as in ask_gate_decide
        ask_gate.ask_gate_log(session, 'allow-off', tool, 'kill switch, owner')
        return ''
    # An owner the developer is driving in person (writing in it right now, or asking to be asked, or giving an
    # order another gate wants confirmed in a dialog) may ask exactly as a supervised session may
    # (present_verdict); otherwise every question is denied, and a plan or an offer card still waits for nobody.
    if not ask_gate.parked_tool_kind(payload):
        try:
            verdict = ask_gate.present_verdict(payload, session, time.time(), ask_gate.ask_gate_presence_minutes())
        except TimeoutError:
            return ask_gate.presence_unread(payload, str(session))
        except Exception:
            ask_gate.ask_gate_error(f'{str(session)[:8]} owner presence\n' + traceback.format_exc().rstrip())
            verdict = None
        if verdict:
            repeated = ask_gate.ask_gate_backstop(payload, session)  # never raises; an answered question is not asked again
            repeated = repeated or meanwhile.verdict(payload, str(session), owner=True)   # never raises either
            ask_gate.dialog_result(payload, str(session), not repeated)
            if repeated:
                return repeated
            ask_gate.ask_gate_log(session, f'allow-{verdict[0]}-owner', tool, verdict[1])
            return ''
    ask_gate.dialog_result(payload, str(session), False)
    ask_gate.ask_gate_log(session, 'owner-deny', tool, f'lock owner {local}')
    if ask_gate.parked_tool_kind(payload):
        return deny.deny_parked_tool(ask_gate.parked_tool_kind(payload), owner)
    return deny.deny_question(owner, local)
