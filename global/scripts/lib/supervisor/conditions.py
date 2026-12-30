"""Job: say what each condition of a session reads as.

A condition holds until someone fixes it; each function answers for one, with its line or None. When a line is printed, and
how often, is decided by the watcher."""
import os

from . import detectors, human_turns, providers, transcripts, util


def mode_line(sid, r):
    """A session the developer opened by hand is born in their default mode and stops at permission prompts while nobody
    watches; the supervisor learns it (whether a mode may be raised is the developer's choice). plan is a mode picked on
    purpose, so it is left alone."""
    if r['live'] and r.get('mode') and r['mode'] not in ('bypassPermissions', 'plan'):
        return f'MODE {sid} {r["mode"]}'
    return None


def driving(r, now, away_s):
    """True while the developer has written in this session within `away_s` s (unknown counts as away, like the ask
    gate: a dialog there was only allowed after a successful scan)."""
    if away_s <= 0:
        return False
    try:
        return human_turns.human_seen_since(r['transcript'], now - away_s) is not None
    except TimeoutError:
        return False


def waiting_line(sid, r, hit, now, after_s, away_s):
    """A dialog in a session the developer is driving is for them, and they are in front of it; it becomes WAITING once
    they have not written there for `away_s` s."""
    if hit and hit[1] > after_s and not driving(r, now, away_s):
        return f'WAITING {sid} {hit[0]} {hit[1]}s'
    return None


def stall_line(sid, r, recs, now, after_s):
    stall = transcripts.model_stall_age(recs, now) if r['status'] == 'busy' else None
    if stall is None or stall <= after_s:
        return None
    subs = transcripts.session_files(r['cli'], r['cwd'])[1]
    if all(now - util.file_mtime(path) > after_s for path in subs):
        return f'MODELSTALL {sid} {stall}s'
    return None


def handed_back(recs):
    """The words of a closing message that hands work back to the developer («cuando me confirmes, sigo»). It leaves a
    session idle, and prose is no WAITING."""
    closing = transcripts.closing_text(recs)
    return providers.handoff_fragment(closing) if closing else None


def handoff_line(sid, r, fragment, now, away_s):
    """Fires once the developer has not written there for `away_s` s, so a session they are driving is left alone while
    they are in front of it."""
    try:
        seen_input = human_turns.human_seen_since(r['transcript'], now - away_s)
    except TimeoutError:
        seen_input = now  # unknown: counted as present, so nothing fires on a guess
    return f'HANDOFF {sid} «{fragment}»' if seen_input is None else None


def idle_line(sid, r, away_s):
    """On guard TURN is filtered out, so a hand-back the patterns miss, or a session that simply stopped, would stay
    invisible until TIMEOUT. Once per idle stretch, without any pattern: idle_s counts the developer's messages too, so
    this is also `away_s` s without their input."""
    if not r.get('awaiting') and (r.get('idle_s') or 0) >= away_s:
        return f'IDLE {sid} {int(r["idle_s"])}s'
    return None


def silent_helpers(owner_row, now, after_s):
    """{('SUBAGENT_SILENT', path): line} for the helpers of the supervisor that stopped writing."""
    out = {}
    if not owner_row or not owner_row.get('cli'):
        return out
    from . import reviews
    for path in transcripts.session_files(owner_row['cli'], owner_row['cwd'])[1]:
        silent = transcripts.subagent_silent_age(path, now)
        if silent is not None and silent > after_s \
                and not reviews.covers(owner_row['cli'], os.path.basename(path)[:-len('.jsonl')], now):
            out[('SUBAGENT_SILENT', path)] = f'SUBAGENT_SILENT {os.path.basename(path)} {silent}s'
    return out


def hung_line(sid, r):
    """For a session already quiet past the threshold of the wait."""
    if r['live'] and r['status'] == 'busy':
        return f'HUNG {sid} idle_s={r["idle_s"]}'
    return None


def closable_line(entry):
    return f'CLOSABLE {entry["id"]} {util.hours(entry["idle_s"])}'


def nowake_line(sid, r, found, now, quiet_s):
    """`NOWAKE <id> <idle>` for a live session that is idle and has been silent for `quiet_s` s with nothing that would
    wake the supervisor: not busy, no dialog (WAITING), no hand-back (HANDOFF) or on-guard IDLE already reported for it,
    and no subagent transcript written to inside that window. Such a session stopped waiting for something that may
    never come (a job that died, a watcher nobody armed), and no other event is due for it."""
    if not r['live'] or not r.get('transcript') or r['status'] == 'busy' or (r.get('idle_s') or 0) < quiet_s:
        return None
    if any((kind, sid) in found for kind in ('WAITING', 'HANDOFF', 'IDLE')):
        return None
    if r.get('awaiting'):
        return None
    try:
        recs = transcripts.conv_records(r['transcript'])
        if transcripts.waiting_on_human(recs, now) or (transcripts.closing_text(recs) and providers.handoff_fragment(
                transcripts.closing_text(recs))):
            return None
        if any(now - util.file_mtime(path) < quiet_s for path in transcripts.session_files(r['cli'], r['cwd'])[1]):
            return None
    except Exception:
        detectors.raise_or_log('conditions.nowake_line')
        return None
    return f'NOWAKE {sid} {int(r["idle_s"])}s'
