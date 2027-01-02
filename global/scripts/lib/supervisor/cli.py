"""The command line."""
import argparse
import sys

from . import (
    actions, backlog, baton, brief, census, closable, closing, cloud, coordination, fairness, helper_switch, hook as hook_mod, integration,
    lint, lock as lock_mod, mission_cmd, own_sessions, projects, rc, recycle, reports, reviews, revival, root_gate, settings, subprojects, titles, unshown, usage_role,
    wake_next, watch, waits, watchdog, work_role_cmd, workmode,
)
from .bounded import check as bounded_check
from .recovery import run as recover_run


# ---------------------------------------------------------------- cli

def cmd_sessions(args):
    """The listing of census, plus the sessions that one of the project launched in another folder."""
    code = census.cmd_sessions(args)
    if not args.json:
        project = projects.resolve_supervision(args.dir, getattr(args, 'subproject', None))
        ports = own_sessions.Ports(census, lock_mod, projects, closing)
        for row in own_sessions.with_children(ports, project, census.collect_sessions(project, False, {}, all_scopes=True)):
            if row.get('child_of'):
                print(f'{census.session_line(row)} | child of {row["child_of"]}: look and close only')
    return code


def add_session_commands(add):
    from . import handoff
    p = add('coordinate', coordination.cmd_coordinate, scoped=True)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--send', metavar='TEXT', help='leave one short note for this scope’s current supervisor')
    mode.add_argument('--reply', metavar='ID', help='answer a note delivered by beat')
    mode.add_argument('--read', metavar='ID', help='read delivery status and any answer')
    p.add_argument('--session', help='expected supervisor local ID, required to reply')
    p.add_argument('--text', help='plain text reply')
    p = add('handoff', handoff.cmd_handoff, session=True, directory=False)
    mode = p.add_mutually_exclusive_group(required=True)
    mode.add_argument('--accept', metavar='TICKET', help='one-use ticket for a fresh Desktop Sonnet session')
    mode.add_argument('--questions', action='store_true', help='for a supervisor: the ticket and the order to open now a fresh '
                      'questions session in place of its registered one, stopped with a thread no notice may reopen')
    p = add('project', projects.cmd_project, json_out=True, scoped=True)
    p.add_argument('--session', help='resolve the subproject this session belongs to (D3) when none is named')
    p = add('brief', brief.cmd_brief, scoped=True)
    p.add_argument('--session', help='resolve the supervision scope of this session')
    p.add_argument('--notes', help='explicit project notes directory, for the latest Estado.md heading only')
    p.add_argument('--since', help='previous summary token, to skip unchanged input')
    add('registry-dir', projects.cmd_registry_dir, scoped=True)


def build_parser():
    parser = argparse.ArgumentParser(prog='supervisor-lock', description='One session supervisor per project.')
    sub = parser.add_subparsers(dest='cmd', required=True)

    def add(name, func, session=False, json_out=False, directory=True, scoped=False):
        p = sub.add_parser(name)
        if directory:
            p.add_argument('--dir', default=None)
        if session:
            p.add_argument('--session', required=True)
        if json_out:
            p.add_argument('--json', action='store_true')
        if scoped:
            p.add_argument('--subproject', metavar='ID', help='a declared subproject id, or main')
        p.set_defaults(func=func)
        return p

    add_session_commands(add)
    add_inventory_command(add)
    for name, func in (('acquire', lock_mod.cmd_acquire), ('reclaim', lock_mod.cmd_reclaim)):
        p = add(name, func, session=True, scoped=True)
        p.add_argument('--title', help='defaults to the supervisor title of the project (config `supervisor_session_title`)')
        p.add_argument('--registry')
        if name == 'reclaim':
            p.add_argument('--from', dest='from_id', required=True)
    p = add('beat', lock_mod.cmd_beat, session=True, scoped=True)
    p.set_defaults(beat_notice=coordination.offer)
    p.add_argument('--state', choices=['running', 'paused'],
                   help='paused only with --third-party, or for the usage limit while the account has no usage; a paused '
                        'beat without --third-party while the account has usage is refused (exit 9) and the state stays')
    p.add_argument('--third-party', metavar='WHAT', help='with --state paused: what is left waits on a third party: what and on whom')
    p.add_argument('--phase')
    p.add_argument('--round', type=int)
    p.add_argument('--saw', metavar='LINE', help='of the root, with --round: what it saw that fits no list, or «nada». '
                   'Without it the round is not counted as done')
    p.add_argument('--mailbox', metavar='LOCAL_ID', help='local id of the question mailbox session')
    p.add_argument('--skill-seen', action='store_true', help='record that the current skill file has been read; refused (exit 8) unless the session\'s own '
                   'transcript shows a load of the skill (Skill tool or slash command) after the newest update')
    p.add_argument('--closer', metavar='LOCAL_ID', help='local id of the closing session (verifies, closes and archives), or '
                   '`none` to unregister it; an id is refused (exit 10) where closing sessions are off (see `closer`)')
    p.add_argument('--reports', metavar='LOCAL_ID', help='local id of the reports session (it replaces the one registered, '
                   'which moves to reports_previous), or `none` to unregister it; an id is refused (exit 10) where the '
                   'reports session is off (see `reports-session`)')
    p.add_argument('--reports-declined', metavar='WHY', help='what the app answered when the reports session could not be '
                   'opened; a claim, kept in the lock for the report, never taken for the refusal itself')
    p.add_argument('--title', help="change the lock's title (the owner's); refused when it looks like supervisor-lock output")
    p.add_argument('--no-work', metavar='WHY', help="on guard: a message of the developer's neither asks for nor implies work, and why")
    p = add('release', lock_mod.cmd_release, session=True, scoped=True)
    p.add_argument('--verdict')
    p.add_argument('--handover', action='store_true', help='its questions, parked work, holds and cloud sessions pass to '
                   'the root (of the root: to the next one), its sessions keep working, and all of it is printed')
    p.add_argument('--force-close', metavar='REASON')
    p.add_argument('--open-ok', metavar='REASON', help='release although other sessions of the project are still open')
    p = add('assign', subprojects.cmd_assign, session=True)
    p.add_argument('--subproject', metavar='ID', required=True, help='a declared subproject id, or main')
    p = add('open', lock_mod.cmd_open, json_out=True, scoped=True)
    p.add_argument('--session', help='the session that asks, as `status` takes it; the list is the same, because '
                   'the supervisor, its questions session and its closing session are always left out')
    add('closable', closable.cmd_closable, json_out=True, scoped=True)
    p = add('unshown', unshown.cmd_unshown, json_out=True, scoped=True)
    p.add_argument('--project', dest='dir', metavar='DIR', help='alias of --dir')
    p.add_argument('--waive', metavar='PATH', help='record that this file or folder is not for the developer (needs --why)')
    p.add_argument('--why', help=f'with --waive: the concrete reason, at least {unshown.MIN_WHY} characters')
    p.add_argument('--session', help='with --waive: the session that records it')
    p.add_argument('--budget', type=float, default=0, metavar='SECONDS', help='stop reading transcripts after this long '
                   '(0: read everything; the cache keeps the progress)')
    p = add('waits', waits.cmd_waits, json_out=True, scoped=True)
    p.add_argument('--session', help='only the waits of this session (its local id)')
    p.add_argument('--agents', action='store_true', help='instead: every live agent (and main thread) of the sessions, with '
                   'its newest progress and how long it has only waited; look here before saying something is running')
    p.add_argument('--text', metavar='ID', help='print the message to send to this session about its dead waits')
    p.add_argument('--sent', metavar='ID', help='record that the message about a dead wait of this session was sent')
    p.add_argument('--pid', type=int, help='with --sent: the pid of the wait the message named')
    p.add_argument('--delivery', help='with --sent: delivered, queued or error (what the send returned)')
    p = add('queue-exit', fairness.cmd_queue_exit, session=True, scoped=True)
    p.add_argument('--job', required=True, metavar='PID_OR_ID', help='the queued job: its pid or detached id')
    p.add_argument('--exit', required=True, metavar='WAY', help=f'one of {", ".join(fairness.QUEUE_EXITS)}')
    p.add_argument('--run', help='with cloud: the cloud-tests run id the suite was requested under')
    p.add_argument('--reason', help=f'what is done meanwhile, or why it is parked (at least {fairness.MIN_REASON} characters)')
    p.add_argument('--by', metavar='SESSION', help='with other-work or park: the session that works meanwhile, when it '
                   'is not the one that launched the job')
    p = add('slot-decision', fairness.cmd_slot_decision, session=True, scoped=True)
    p.add_argument('--job', required=True, metavar='PID_OR_ID', help='the job of this project that holds the slot')
    p.add_argument('--decision', required=True, metavar='WHAT', help=f'one of {", ".join(fairness.DECISIONS)}')
    p.add_argument('--run', help='with cloud: the cloud-tests run id the suite was requested under')
    p.add_argument('--reason', required=True, help=f'why (at least {fairness.MIN_REASON} characters)')
    p = add('hold', closable.cmd_hold, session=True, scoped=True)
    p.add_argument('--target', required=True, metavar='LOCAL_ID', help='the finished session to leave open for now')
    p.add_argument('--reason', help='the written rule or fact that forbids closing it now')
    p.add_argument('--hours', type=float, default=closable.HOLD_DEFAULT_H, help=f'expiry, at most {closable.HOLD_MAX_H}')
    p.add_argument('--clear', action='store_true', help='drop the hold')
    add('cloud', cloud.cmd_cloud, json_out=True, scoped=True)
    p = add('cloud-archive', cloud.cmd_cloud_archive, session=True, scoped=True)
    p.add_argument('--target', required=True, metavar='CLOUD_ID', help='cse_… or session_… of a cloud session of the project')
    p.add_argument('--reason', help='what was checked: its branch pushed or merged, the project no longer needs it')
    p.add_argument('--force-working', action='store_true', help='archive although it is working (with a written reason)')
    p = add('cloud-send', cloud.cmd_cloud_send, session=True, scoped=True)
    p.add_argument('--target', required=True, metavar='CLOUD_ID')
    p.add_argument('--text', required=True)
    p = add('status', lock_mod.cmd_status, json_out=True, scoped=True)
    p.add_argument('--session', help='the session that asks: its own live lock reads MINE instead of HELD')
    p = add('backlog', backlog.cmd_backlog, json_out=True, scoped=True)
    p.add_argument('--session', help='local id of the supervisor (required with --park / --unpark)')
    p.add_argument('--park', metavar='CHANGE', help='a change with open tasks that no session can finish now')
    p.add_argument('--as', dest='kind', choices=backlog.BACKLOG_KINDS)
    p.add_argument('--why', help='what is missing, who it depends on and what was checked')
    p.add_argument('--hours', type=float, default=None,
                   help=f'expiry: {backlog.BACKLOG_PARK_H} by default, {backlog.BACKLOG_PARK_MAX_H} for limite-duro and protegido (the maximum)')
    p.add_argument('--unpark', metavar='CHANGE')
    p = add('integrate', integration.cmd_integrate, session=True, scoped=True)
    p.add_argument('--timeout', type=float, default=integration.INTEGRATE_TIMEOUT_S,
                   help='seconds to wait for the repository integration lock (exit %d if it stays busy)' % integration.TIMED_OUT)
    p.add_argument('command', nargs=argparse.REMAINDER,
                   help='after `--`: the already authorized command, run from --dir (the invocation worktree, which '
                        'must belong to your subproject) under the integration lock shared by the repository; its exit '
                        'status is returned. Holding the lock authorizes nothing. Exit codes 2, 5, 10 and 127 can be the '
                        "command's own as well as the wrapper's: a failure of the wrapper itself (wrong scope, not the "
                        'owner, mutex timeout, command not startable, or a signal that stopped the command) always '
                        'prints one stderr line that starts with `supervisor-lock integrate:`; without that line the '
                        'code is the command\'s. SIGTERM, SIGHUP and SIGINT sent to the wrapper are forwarded to the '
                        "command's process group, the mutex is released only after it is gone, and the exit is "
                        '128 plus the signal')
    add('skill-lint', lint.cmd_skill_lint, directory=False)
    p = add('wait-closer', closing.cmd_wait_closer, session=True, scoped=True)
    p.add_argument('--timeout', type=float, default=1800)
    p.add_argument('--interval', type=float, default=closing.CLOSER_POLL_S)
    for name, func, what in (('closer', helper_switch.cmd_closer, 'closing'),
                             ('reports-session', helper_switch.cmd_reports_session, 'reports')):
        p = add(name, func, scoped=True)
        p.add_argument('what', nargs='?', choices=('status', 'on', 'off'), default='status',
                       help=f"does this supervision use a {what} session, and why; `on` and `off` only on the developer's order")
        p.add_argument('--order', help="the developer's words, quoted, that ask for it (required with on and off; refused, "
                       'exit 3, unless he typed in the calling session within `presence_min` minutes)')
        p.add_argument('--session', help='local id of the session that records it')
    p = add('role', work_role_cmd.cmd_role, json_out=True, directory=False)
    p.add_argument('role', nargs='?', choices=('feature', 'support'), help='declare it (without one: show the record)')
    p.add_argument('--slug', help='with feature: the OpenSpec change of this work, new or with an open task')
    p.add_argument('--why', help='with support: the concrete reason')
    p.add_argument('--session', metavar='ID', help="another session's role: only for the supervisor of its project")
    p.add_argument('--order', help="the developer's words, quoted, that name the role (apoyo, soporte or support); refused, "
                   'exit 3, unless he typed them in the calling session within `presence_min` minutes')
    mission_cmd.register(sub)
    p = add('root-gate', root_gate.cmd_root_gate)
    p.add_argument('--report', action='store_true', help='by class, what the root did itself: counted, denied or about to be')
    p.add_argument('--hours', type=float, default=24, help='the period of the report, back from now')
    p = add('steps', work_role_cmd.cmd_steps, json_out=True, directory=False)
    p.add_argument('--session', metavar='ID', help='the session to look at (default: this one). Exit 0 for support, or for '
                   'a feature with every step; 1 otherwise')
    p = add('review', reviews.cmd_review, json_out=True)
    p.add_argument('--session', help='CLI session id (default: the session this runs in)')
    p.add_argument('--task', metavar='ID', help='record the review of this background task (without it: list them)')
    p.add_argument('--doing', help='what the task is doing, in words that fit only this task')
    p.add_argument('--as-ordered', choices=('yes', 'no'), help='whether that is what it was asked to do')
    p.add_argument('--verdict', choices=reviews.VERDICTS)
    p.add_argument('--did', help='what you asked or read to know it, and what you did about it')
    p.add_argument('--expect-min', type=int, metavar='MIN', help='give work that advances more time: minutes in all')
    p.add_argument('--exit', choices=reviews.EXITS, help='park a queued task; `replaced` and `not-needed` close one that was cut')
    p.add_argument('--by', metavar='ID', help='with --exit replaced: the task or cloud run that replaces it')
    p.add_argument('--reason', help='with --exit not-needed: why nobody needs the work; with --decide, or for a loose process past its most: why it may go on')
    p.add_argument('--produced', metavar='TEXT', help='work at its limit: what it produced since the review before')
    p.add_argument('--time-in', metavar='TEXT', help='work at its limit: where its time goes and whom it waits for')
    p.add_argument('--until', metavar='HH:MM', help='work at its limit: the hour it ends, or until which --decide justifies it')
    p.add_argument('--order', metavar='ID', help='with --decide justified, once the work spent all the time that agents can give: the id of '
                   'the message of the owner, later than that, which orders that it goes on. Each message is good for one hour')
    p.add_argument('--position', type=int, metavar='N', help='its place in a queue that moves, instead of the hour')
    p.add_argument('--decide', choices=('justified', 'relieved', 'stopped'), help='the supervisor answers about work at its limit')
    p.add_argument('--watch', action='store_true', help='wait until a review is due and print it (run it in background)')
    p.add_argument('--hook', choices=('watch', 'gate'), help='for hooks/task-review: the payload comes on stdin')
    p = add('limits-check', bounded_check.cmd_limits_check, json_out=True)
    p.add_argument('--provoked', action='append', metavar='TASK', help='a hang provoked on purpose, which has to have its notice')
    p.add_argument('--replay', action='store_true', 
                   help='rebuild the records of the last days from the transcripts, the queue and the cloud ledger. By hand only, with a slot '
                        'of its own (`heavy-job run --kind other --need-memory 10`): with 20 GB of transcripts, 9 min of processor and 4 GB of memory')
    p = add('mode', workmode.cmd_mode)
    p.add_argument('--set', choices=workmode.WORK_MODES, help="switch the project work mode (only on the developer's order)")
    p.add_argument('--order', help="the developer's words, quoted, that ask for the mode (required with --set)")
    p.add_argument('--session', help='local id of the session that records it')
    p.add_argument('--get', action='store_true', help='print only the mode word')
    add('list', lock_mod.cmd_list, json_out=True, scoped=True)
    p = add('usage-role', usage_role.cmd_usage_role, session=True)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument('--claim', action='store_true', help='take the machine-wide usage role (RESUMED for the holder)')
    g.add_argument('--beat', action='store_true', help="refresh the holder's heartbeat")
    g.add_argument('--release', action='store_true', help='drop the role (the holder only)')
    p.add_argument('--from', dest='from_id', help='with --claim: the stale holder to take the role over from')
    p.add_argument('--title')
    p = add('sessions', cmd_sessions, json_out=True, scoped=True)
    p.add_argument('--all', action='store_true', help='also list CLI-only records whose process is dead')
    p.add_argument('--all-subprojects', action='store_true',
                   help='the sessions of every scope of the repository, each naming its subproject (a diagnostic view)')
    p = add('wait', watch.cmd_wait, scoped=True)
    p.add_argument('--owner', help='local id of the supervisor: excluded, and its lock heartbeat is refreshed')
    p.add_argument('--exclude', action='append', default=[])
    p.add_argument('--timeout', type=float, default=600)
    p.add_argument('--hung-after', type=float, default=1200)
    p.add_argument('--interval', type=float, default=15)
    p.add_argument('--waiting-after', type=float, default=180)
    p.add_argument('--model-stall-after', type=float, default=600)
    p.add_argument('--all-idle-after', type=float, default=900, help='0 disables ALLIDLE')
    p.add_argument('--subagent-silent-after', type=float, default=1200)
    p.add_argument('--away-after', '--handoff-after', dest='away_after', type=float, default=settings.PRESENCE_MIN * 60,
                   help="seconds without the developer's input after which a session they were driving counts as left: its dialog "
                        'becomes WAITING, a closing message that hands work back becomes HANDOFF and, on --guard, any '
                        'other stop becomes IDLE; 0 disables the three (WAITING then ignores presence)')
    p.add_argument('--guard', action='store_true',
                   help='guard after the final batch: report only ' + ' '.join(watch.GUARD_EVENTS) + ' (no TURN, STATUS, ALLIDLE)')
    p.add_argument('--refs', help='comma list of local branches whose commit is watched (workspace: subdir:branch)')
    # the registry is re-read after every compaction, and a supervisor in the desktop app keeps only ~10-25k tokens of
    # room after compacting: a registry over ~20 KB eats most of it
    p.add_argument('--registry-max', type=int, default=20000, help='bytes; --owner adds a REGISTRY_BIG line above it')
    p.add_argument('--beat-every', type=float, default=60, help=argparse.SUPPRESS)
    p = add('watchdog', watchdog.cmd_watchdog_with_nudge, directory=False)
    p.set_defaults(recovery=recover_run)
    p.add_argument('--notify', action='store_true')
    p.add_argument('--nudge', action='store_true', help='also wake stopped sessions (question unanswered, usage limit renewed)')
    p.add_argument('--dead-after', type=float, default=600)
    p.add_argument('--stalled-after', type=float, default=revival.STALLED_AFTER_S,
                   help='wake a live, idle supervisor (running, not on guard) silent this long, when the account has usage')
    p.add_argument('--stale-after', type=float, default=2700)
    p.add_argument('--realert-after', type=float, default=0)
    p.add_argument('--still', metavar='KIND:LOCK', help='only whether what was notified of a lock still holds (stopped, '
                   'no-questions): 0 yes, 1 no')
    p = add('titles', titles.cmd_titles, json_out=True, directory=False)
    p.add_argument('--fix', action='store_true', help="rewrite the locks' titles and rename the Remote Control copies "
                   '(the local sessions are renamed with the app tool set_session_title)')
    p.add_argument('--session', metavar='LOCAL_ID', help='only the project of this supervisor, questions or closing session')
    p.add_argument('--declined', metavar='LOCAL_ID', help='record that the app refused to rename this session: --json '
                   'leaves it out for 24 h (the Stop gate of its supervisor still applies)')
    add('workflows', actions.cmd_workflows, json_out=True)
    p = add('rc', rc.cmd_rc, json_out=True, directory=False)
    p.add_argument('--report', metavar='LOCAL_ID[=on|off]', nargs='+',
                   help='record what the app reported about the Remote Control of these sessions, in one call: '
                        'ID=on|off each, or bare ids with --state')
    p.add_argument('--state', choices=('on', 'off'), help='with --report: the state the app showed for the bare ids')
    p.add_argument('--wake', action='store_true', help='with --report --state off: the app answered that the session '
                   'needs an active process first')
    p.add_argument('--declined', metavar='LOCAL_ID', help='record that the app refused to turn it on: nobody insists for 24 h')
    p = add('recycle', recycle.cmd_recycle, json_out=True, scoped=True)
    p.add_argument('--session', help='local id of the session that asks (a busy session may recycle itself)')
    p.add_argument('--usage-pct', type=float, default=None, metavar='N',
                   help="the account's usage of the current window in percent, as the app's usage tool gave it (T2)")
    p.add_argument('--wait-timeout', type=float, default=None, metavar='SECONDS',
                   help='the timeout of the watcher the caller is about to arm: above cache_ttl_min it is T1')
    p.add_argument('--apply', action='store_true', help='re-check the blockers and the baton, write the marker, print the next step')
    p.add_argument('--target', metavar='ID|self', help='with --apply: the session to recycle')
    p.add_argument('--done', metavar='ID|self', help='record the app answer for this session (with --result)')
    p.add_argument('--result', choices=('queued', 'cleared', 'declined', 'error'), help='with --done')
    p.add_argument('--why', help='with --done declined|error: the reason')
    p.add_argument('--picked-up', action='store_true', help='confirm that --session picked up from its baton')
    p.add_argument('--wake-text', metavar='ID', help='print the role text of a recycled helper (starts the next message to it)')
    p.add_argument('--baton-path', action='store_true', help='print the absolute path of the baton of --session')
    p.add_argument('--report', action='store_true', help='list the recycles of the last --days days with what they saved (read only)')
    p.add_argument('--days', type=float, default=None, metavar='N', help='with --report: how many days back (default 7)')
    p = add('baton', baton.cmd_baton, json_out=True, scoped=True)
    p.add_argument('--lint', action='store_true', required=True, help='report every problem of the baton of --session')
    p.add_argument('--session', required=True)
    p = add('recover', recover_run.cmd_recover, directory=False)
    p.add_argument('id', nargs='?', help='an attempt of recovery of a hung supervisor')
    p.add_argument('--begin', action='store_true', help='save what is running, look again and say whether to stop it')
    p.add_argument('--answer', metavar='TEXT', help='what the application answered to the stop')
    p.add_argument('--prove', action='store_true', help='take the attempt on by what the machine shows')
    p.add_argument('--show', action='store_true', help='everything kept of the attempt')
    p.add_argument('--list', action='store_true', help='attempts, open notices and what was looked at and not acted on')
    p.add_argument('--keep', metavar='HELPER', help='a helper left behind by a recovery that may go on')
    p.add_argument('--ack', metavar='PROJECT', help='the developer has seen the notice; with --order')
    p.add_argument('--rearm', metavar='PROJECT', help='open the budget of the day again; with --order')
    p.add_argument('--order', metavar='WORDS', help='the words the developer has just written')
    p.add_argument('--probe', action='store_true', help='which ways of opening a turn the hold has been proven to stop')
    p.add_argument('--way', help='with --probe and --of: record what that session just showed for this way')
    p.add_argument('--of', metavar='CLI_ID', help='with --probe: the throwaway session; alone, holds it')
    p.add_argument('--release', metavar='SESSION', help='end the hold of that session, with --order (his words)')
    p.add_argument('--without-second', action='store_true', help='with --probe --of: hold it as if the second part of the hook were missing')
    p = add('revive', revival.cmd_revive, json_out=True, directory=False)
    p.set_defaults(recovery=recover_run)
    p.add_argument('--plan', action='store_true',
                   help='(default) for the task that sends, and nobody else: writes the plan and spends an attempt of each '
                        'supervisor, and of each session an API error cut, that it names')
    p.add_argument('--look', action='store_true',
                   help='list what the next pass would name, for anyone who only wants to see it: changes nothing, asks for '
                        'no admission and lets no message through')
    p.add_argument('--sent', metavar='LOCAL_ID', help='record the delivery of a revive message')
    p.add_argument('--delivery', help='delivered | queued | error, with --sent')
    p.add_argument('--text', metavar='LOCAL_ID',
                   help='print the wake-up text for one session an API error cut (watcher line APIERR <id>), for its '
                        'supervisor to send; counts as one wake')
    p.add_argument('--dead-after', type=float, default=600)
    p.add_argument('--stalled-after', type=float, default=revival.STALLED_AFTER_S,
                   help='wake a live, idle supervisor (running, not on guard) silent this long, when the account has usage')
    p.add_argument('--skill-after', type=float, default=None, metavar='MIN',
                   help='tell every supervisor (a paused project too) that has not reloaded the skill this long after a '
                        'change (default: skill_reload_after_min of the config piece supervision)')
    p = add('report', reports.cmd_report, json_out=True)
    p.add_argument('--session', metavar='LOCAL_ID', help='the supervision this session belongs to (supervisor, questions, '
                   'closing or reports session)')
    p.add_argument('--all', action='store_true', help='every supervision of the machine (the default of --ensure and --status)')
    p.add_argument('--ensure', action='store_true', help='write the slot that is due, if it is missing: GENERATED <key> <slot>')
    p.add_argument('--status', action='store_true', help='per supervision: OK | DUE | MISSED | NOREPORTS | FULL | PAUSED; OFF; '
                   'exit 1 when a report is late')
    p.add_argument('--show', metavar='SLOT', help='print a stored report (a slot id, its file stem or `latest`) and '
                   'record that it was shown; exit 3 when unknown')
    p.add_argument('--verify', metavar='SLOT', help='render the stored snapshot again and compare it with the stored '
                   'text: VERIFY-OK, or VERIFY-DIFF <first differing line> (exit 1)')
    p.add_argument('--lint', action='store_true', help='check the registry cells the report prints: REPORTLINT-OK or '
                   'REPORTLINT lines (exit 1)')
    p.add_argument('--now', metavar='ISO', help='tests only: the instant to use instead of the clock')
    p = add('wake-next', wake_next.cmd_wake_next, json_out=True, scoped=True)
    p.add_argument('--project', dest='dir', metavar='DIR', help='alias of --dir')
    p.add_argument('--wait', type=float, default=0, metavar='S',
                   help=f'while the budget says WAIT, ask again for at most S seconds (up to {wake_next.WAIT_MAX_S})')
    add('hook', hook_mod.cmd_hook, directory=False)
    add('self-test', run_self_test)
    return parser


def add_inventory_command(add):
    from .inventory import output
    p = add('inventory', output.cmd_inventory, json_out=True)
    p.add_argument('--project', metavar='DIR', help='all the sessions of one project')
    p.add_argument('--all', action='store_true', help='every project (the default without --project or --dir)')
    p.add_argument('--hung', action='store_true', help='only the supervisors that stopped advancing')
    p.add_argument('--would', action='store_true', help='who the passes in shadow would have told')
    p.add_argument('--pass', dest='maker', choices=['timer', 'watcher'], help='make one remembered pass')


def main():
    sys.exit(mission_cmd.run(build_parser().parse_args()))      # it also says what a mission record refuses


def run_self_test(args):
    from . import selftest  # only here: the hook must not pay for it

    return selftest.cmd_self_test(args)
