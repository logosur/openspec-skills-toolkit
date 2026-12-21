"""The report a supervisor owes the developer from time to time."""
import os
import re
import time
import traceback

from . import backlog, language, providers, settings, util


# ---------------------------------------------------------------- periodic report
# The skill asks for a status report («parte», reference/vigilancia.md) every so often; text alone did not get it
# written, so the Stop hook asks for it when it is due.
REPORT_EVERY_S = int(settings.STATUS_REPORT_MIN * 60)     # `status_report_min` of the piece `supervision`
REPORT_EVERY_GUARD_S = max(2 * 60 * 60, REPORT_EVERY_S)   # on guard never more often than at work
REPORT_MIN_CHARS = 350
REPORT_MIN_PROOFS = 2
_RE_PROOF = re.compile(r'`[^`\n]{3,}`')


def looks_report(text):
    """True when a closing message is a status report: enough prose and at least two commands or data quoted as proof."""
    text = text or ''
    prose = language._RE_CODE.sub(' ', text)
    return len(prose.strip()) >= REPORT_MIN_CHARS and len(_RE_PROOF.findall(text)) >= REPORT_MIN_PROOFS


def report_stamp(owner):
    return os.path.join(util.home(), 'backlog', (owner.get('key') or 'lock') + '.last-report')


def record_report(owner, payload, session, now=None, text=None):
    """Write the report stamp when the closing message is a report and return True; False otherwise. The Stop hook calls
    it on every stop of a lock owner, before any block of the chain, so a report written on a retry
    (`stop_hook_active`), on a turn another block fired or without a watcher still resets the report clock. Does nothing
    while the self-test switch is set or the project is paused. Never raises."""
    try:
        if os.environ.get('SUPERVISOR_SELFTEST_NO_REPORT') or providers.pause_of(owner.get('checkout')) or providers.fallback_of(project=owner.get('checkout')):
            return False  # the variable is set only by the self-test, around the checks of the other Stop blocks
        if not looks_report(language.final_text(payload, session) if text is None else text):
            return False
        now = time.time() if now is None else now
        stamp = report_stamp(owner)
        os.makedirs(os.path.dirname(stamp), exist_ok=True)
        with open(stamp, 'w') as fh:
            fh.write(str(int(now)))
        os.utime(stamp, (now, now))
        return True
    except Exception:
        try:
            util.hook_log('hook-errors.log', 'stop-report-stamp\n' + traceback.format_exc().rstrip())
        except Exception:
            pass
        return False


def report_block(owner, local, payload, session, now=None):
    """Stop-hook reason for a supervisor whose last status report to the developer is older than REPORT_EVERY_S (two
    hours on guard) and whose closing message is not one; '' otherwise. A closing message that is a report resets the
    clock. Never raises."""
    try:
        if os.environ.get('SUPERVISOR_SELFTEST_NO_REPORT') or providers.pause_of(owner.get('checkout')) or providers.fallback_of(project=owner.get('checkout')):
            return ''  # the variable is set only by the self-test, around the checks of the other Stop blocks
        now = time.time() if now is None else now
        stamp = report_stamp(owner)
        text = language.final_text(payload, session)
        if looks_report(text):
            record_report(owner, payload, session, now=now, text=text)  # the hook stamped already; this keeps the
            return ''  # function whole for its own callers, and a report is never blocked even if the write failed
        every = REPORT_EVERY_GUARD_S if backlog.on_guard(owner) else REPORT_EVERY_S
        age = now - util.file_mtime(stamp)
        if age < every:
            return ''
        since = 'nunca' if util.file_mtime(stamp) <= 0 else f'hace {int(age // 60)} min'
        util.hook_log('hook.log', f'{owner.get("key")} {local} stop-report block (last report {since})')
        return (f'Antes de terminar el turno: toca parte de estado para el desarrollador (el último, {since}; toca cada '
                f'{every // 60} min): sin él, el desarrollador no sabe en qué está la supervisión. Escríbelo como '
                f'mensaje final, en español y en prosa llana, según «Parte» de reference/vigilancia.md: qué está pasando '
                f'(qué hace cada sesión o subagente, qué se espera, de quién y desde cuándo), qué has comprobado ahora mismo '
                f'con su comando y su dato entre comillas invertidas (al menos dos: heavy-job status, supervisor-lock '
                f'sessions, git log -1, cloud-tests status…), qué has lanzado mientras y qué harás si falla. Sin pregunta '
                f'al final. El hook lo reconoce por su longitud y sus pruebas; un «todo bien» corto no cuenta.')
    except Exception:
        try:
            util.hook_log('hook-errors.log', 'stop-report\n' + traceback.format_exc().rstrip())
        except Exception:
            pass
        return ''
