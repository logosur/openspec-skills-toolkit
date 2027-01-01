"""Command line of fallback-mode (design D3, D4, D11)."""
from __future__ import annotations

import argparse
import json
import os
import re
import signal
import stat
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

from . import chain
from . import config as C
from . import sandbox as B
from . import decide as D
from . import notify as N
from . import paths, plan, provider, reader, redact as R, runs
from . import state as S
from . import opencode as OC

OK, FAILED, USAGE, REFUSED = 0, 1, 2, 3
MAX_FORCE_S = 30 * 60
TIMER = 'fallback-mode.timer'
LAUNCHER = 'claude-fallback'


def stamp(epoch_s) -> str:
    if not isinstance(epoch_s, (int, float)) or isinstance(epoch_s, bool):
        return '?'
    return datetime.fromtimestamp(epoch_s, timezone.utc).strftime('%Y-%m-%dT%H:%MZ')


def runs_queued() -> bool:
    """Whether fallback runs wait in the queue. The provider is then probed in anthropic mode too, so a run added
    with --now finds it awake."""
    return runs.queued()


# ------------------------------------------------------------------ tick

def machine_standby() -> bool:
    """True when this machine's role is standby (config piece machine-role): no mode change, no provider switch."""
    try:
        import machine_role
        if not machine_role.is_standby():
            return False
        machine_role.notice('fallback-mode: this machine is on standby, the mode is not changed (machine-role status)',
                            os.path.join(paths.state_dir(), 'standby.stamp'))
        return True
    except Exception:
        return False


def has_service(cfg: dict) -> bool:
    """True when some provider of the chain names a user service the module can start."""
    return any((entry.get('service') or '').strip() for entry in C.chain(cfg))


def floored(stored, floor):
    """The stored state with its episode raised to `floor` (the counter that outlives the state file): whatever wiped
    or staled the state, the next episode is one past the highest ever recorded, so a number is never handed out twice
    (the per-session marks of an episode would read a repeated number as one whose signals were already admitted).
    Raising only the number, never the mode, cannot revive an old episode."""
    if floor <= D.number((stored or {}).get('episode'), 0):
        return stored
    return dict(stored or {}, episode=floor)


def cmd_tick(args, cfg, now):
    if machine_standby():
        return OK
    try:
        with S.locked():
            stored, _ = S.read_raw()
            floor = S.episode_floor()
            if not C.active(cfg):
                if not S.usable(stored, now, cfg['state_max_age_s']):
                    stored = None
                decision = D.decide({}, None, floored(stored, floor), cfg, now)
                reading = {}
            else:
                reading = reader.read(cfg, now, fresh=args.fresh)
                # A tick re-evaluates an old episode from a trusted reading; an unknown reading must not revive it.
                if (stored is not None and not S.usable(stored, now, cfg['state_max_age_s'])
                        and not reading.get('trusted')):
                    stored = None
                decision = D.decide(reading, reading.get('refusal'), floored(stored, floor), cfg, now)

            prev = stored or {}
            provider_ok = prev.get('provider_ok')
            notified = prev.get('provider_notified_episode')
            change = None
            # The latch and the failure streak belong to the provider, so they survive every tick of an episode and
            # go when the episode ends: the next one starts with a clean count. Each provider of the chain has its own.
            episode_over = decision['mode'] != 'fallback' and not S.forced_in_force(decision, now)
            watching = C.active(cfg) and (decision['mode'] == 'fallback' or S.forced_in_force(decision, now)
                                          or runs_queued())
            oks = dict(prev.get('provider_oks')) if isinstance(prev.get('provider_oks'), dict) else {}
            probed = False
            if watching:
                for entry in chain.states(cfg, prev, now):
                    # a provider waiting out a latch, or (in a `providers` chain) unconfigured or without its
                    # credential, is not asked
                    if entry['status'] == 'latched' or (C.explicit(cfg) and entry['status'] in (
                            'not_configured', 'no_credential', 'no_base_url', 'no_engine')):
                        continue
                    oks[entry['name']] = provider.check(C.for_provider(cfg, entry['name']))['ok']
                    probed = True
                if probed:
                    provider_ok = chain.summary_ok(cfg, oks, provider_ok) if C.explicit(cfg) else oks['default']
                change = provider.change(prev.get('provider_ok'), provider_ok, decision['episode'], notified) \
                    if probed else None
                if change == 'down':
                    notified = decision['episode']

            if decision['event'] == 'enter':
                S.note_episode(decision['episode'], now)
            # The version of each opencode client is read here (and by `doctor`), only when its file changed; `status`
            # shows what was kept and starts nothing.
            versions = provider.engine_versions(cfg, prev.get('engine_versions')) if C.active(cfg) \
                else prev.get('engine_versions')
            new = dict(decision, provider_ok=provider_ok, provider_notified_episode=notified,
                       provider_oks=(oks or None) if C.explicit(cfg) else None, engine_versions=versions)
            new.update(provider_latch=S.latch(prev), run_fail_streak=prev.get('run_fail_streak'),
                       provider_latches={name: value for name, value in S.latches(prev).items()
                                         if name != S.DEFAULT_PROVIDER} or None,
                       provider_streaks=prev.get('provider_streaks'))
            if episode_over:
                S.clear_latches(new)
                S.clear_streaks(new)
            for key in ('provider_oks', 'provider_latches', 'provider_streaks', 'engine_versions'):
                if not new.get(key):
                    new.pop(key, None)   # a single provider keeps the state exactly as it always was
            S.write(new, now)
            S.sync_flag(new, now)
    except OSError as exc:
        print(f'fallback-mode: cannot write the state: {exc}', file=sys.stderr)
        return FAILED
    if decision['event']:
        N.announce(decision['event'], now, decision['episode'], decision['reason'], decision.get('extra'))
    if change == 'down':
        N.announce('provider-down', now, decision['episode'], service=has_service(cfg))
    elif change == 'up':
        S.log_flip(now, 'provider-up', decision['episode'], 'the provider answers again')
        N.over(N.DOWN)
    if C.active(cfg) and decision['mode'] == 'anthropic' and not S.forced_in_force(decision, now):
        try:
            for run_id in runs.cancel_ordinary_pending(now):
                S.log_flip(now, 'run-cancelled', decision['episode'], f'{run_id}: mode_not_fallback')
        except Exception as exc:   # the tick goes on to report the state (review nine, major B)
            print(f'fallback-mode: cannot cancel pending runs: {exc}', file=sys.stderr)
            return FAILED
    if C.active(cfg):
        try:
            runs.dispatch(cfg, now, args.script)
        except Exception as exc:   # nothing a run left may stop every later tick (review nine, major B)
            print(f'fallback-mode: cannot dispatch runs: {exc}', file=sys.stderr)
            return FAILED
    print(status_line(status_data(cfg, now)))
    return OK


# ------------------------------------------------------------------ status

def provider_rows(cfg: dict, st: dict, now: float) -> list[dict]:
    """Every provider of the chain in order with its one state: `ok`, `out of credit since <time>, retry <time>`,
    `no credential (skipped)`, `no base URL (skipped)`, `not answering` or `not configured` (design D7), and `credential rejected` while a
    rejection of a chain's provider stands."""
    entries = chain.states(cfg, st, now)
    if C.explicit(cfg):
        entries = chain.mark_rejected(entries, chain.rejected_providers(cfg))
    rows = [{'name': entry['name'], 'status': entry['status'], 'state': chain.describe(entry, stamp),
             'since': (entry['latch'] or {}).get('since'), 'retry': (entry['latch'] or {}).get('until'),
             'why': entry['why']} for entry in entries]
    for row, entry in zip(rows, entries):
        if C.engine_of(entry['provider']) == 'opencode':
            row.update(engine_row(entry['provider'], st))
    return rows


def engine_row(entry: dict, st: dict) -> dict:
    """What `status` says of an opencode provider: the engine, the model(s), the binary and the version the tick read
    (None until it did, or when the file has changed since). Nothing is started here: the binary is only looked for and
    its file only examined."""
    path = C.opencode_binary(entry)[0]
    kept = (st.get('engine_versions') or {}).get(entry['name']) if isinstance(st.get('engine_versions'), dict) else None
    version = None
    if path and isinstance(kept, dict):
        try:
            info = os.stat(os.path.realpath(path))
            if (kept.get('path'), kept.get('size'), kept.get('mtime_ns')) == (
                    os.path.realpath(path), info.st_size, info.st_mtime_ns):
                version = kept.get('version')
        except OSError:
            pass
    return {'engine': 'opencode', 'model': entry.get('model') or None, 'model_small': entry.get('model_small') or None,
            'binary': path, 'version': version, 'tested_version': OC.TESTED_VERSION}


def engine_text(row: dict) -> str:
    """The short phrase of `engine_row` for the status line."""
    if row.get('engine') != 'opencode':
        return ''
    version = row.get('version')
    text = f'opencode, model {row.get("model") or "none"}, binary {row.get("binary") or "not found"}, ' \
           f'version {version or "not read yet"}'
    if version and version != row.get('tested_version'):
        text += f' (tested with {row.get("tested_version")})'
    return text


def provider_waiting(cfg: dict, st: dict, now: float) -> bool:
    """True while the work waits for a provider: the original provider's latch has not expired, or, in a chain, every
    provider is latched or unusable and at least one is latched."""
    if not C.explicit(cfg):
        return S.latch_phase(st, now) == 'waiting'
    return chain.waiting(chain.states(cfg, st, now))


def status_data(cfg: dict, now: float) -> dict:
    st = S.read(now, cfg['state_max_age_s'])
    active = C.active(cfg)
    reading_at = st.get('reading_at')
    return {
        'mode': st['mode'], 'now': now, 'enabled': bool(cfg['enabled']), 'model_configured': C.model_set(cfg),
        'active': active, 'episode': st.get('episode', 0), 'since': st.get('since'), 'reason': st.get('reason'),
        'unusable': st.get('unusable'), 'state_age_s': st.get('age'), 'stored_mode': st.get('stored_mode'),
        'reading_trusted': st.get('trusted'), 'reading_at': reading_at, 'problem': st.get('problem'),
        'reading_source': st.get('reading_source'), 'reading_summary': st.get('reading_summary'),
        'usage': st.get('usage') if isinstance(st.get('usage'), dict) else None,
        'extra': st.get('extra') if isinstance(st.get('extra'), dict) else None,
        'paid_extra': D.paid_extra(st.get('extra')),
        'threshold_pct': cfg['threshold_pct'], 'threshold_pct_by_window': cfg['threshold_pct_by_window'],
        'reading_age_s': now - reading_at if isinstance(reading_at, (int, float)) else None,
        'provider_ok': st.get('provider_ok'),
        'provider_latch': S.latch(st), 'provider_waiting': provider_waiting(cfg, st, now),
        'provider_chain': C.explicit(cfg), 'provider_ignored': C.ignored_provider(cfg),
        'providers': provider_rows(cfg, st, now),
        'run_fail_streak': st.get('run_fail_streak'), 'forced': st.get('forced') if S.forced_in_force(st, now) else None,
        'in_fallback': S.in_fallback(st, now), 'launcher_error': B.error(),
        'credential_rejected': chain.standing_rejection(cfg),
        'plan_projects': plan.entries(cfg.get('plan_projects')),
    }


SOURCE_LABELS = {
    plan.SOURCE_MACHINE: 'machine list',
    plan.SOURCE_OVERRIDE: 'project override',
}


def plan_project_label(row: dict) -> str:
    sources = ', '.join(SOURCE_LABELS.get(src, src) for src in row['sources'])
    return f'{row["project"]} ({sources})'


def plan_projects_text(rows: list[dict]) -> str:
    return 'plan projects: ' + ', '.join(plan_project_label(row) for row in rows)


def credential_text(rejected: dict) -> str:
    """'reserve credential REJECTED …' for one rejection: since when, which provider of a chain and which run, and
    what happens to the runs meanwhile."""
    run = re.sub(r'[^0-9a-f-]', '', str(rejected.get('run')))[:40]
    named = re.sub(r'[^a-z0-9-]', '', str(rejected.get('provider') or ''))[:32]
    if named:
        return (f'reserve credential REJECTED since {stamp(rejected.get("since"))} (provider {named}, run {run}): '
                'runs pass on to the next provider of the chain, or end blocked credential when none is left, until '
                'a run of it signs in')
    return (f'reserve credential REJECTED since {stamp(rejected.get("since"))} (run {run} ended blocked credential): '
            'every reserve run ends the same way until a run signs in')


def reading_text(s: dict) -> str:
    """'reading 75 % seven_day from app-history, 3 min old' (the source and the highest counted window)."""
    text = f'reading trusted at {stamp(s["reading_at"])}'
    top = s.get('reading_summary')
    if s.get('reading_source') and isinstance(top, dict):
        age = s.get('reading_age_s')
        old = f', {max(0, int(age // 60))} min old' if isinstance(age, (int, float)) else ''
        text = f'reading {top.get("utilization")} % {top.get("window")} from {s["reading_source"]}{old}'
    return text


def status_line(s: dict) -> str:
    if not s['active']:
        return ('fallback-mode: anthropic, disabled (the config piece has enabled false or no provider model)'
                if s['unusable'] in (None, 'missing') else
                f'fallback-mode: anthropic, disabled ({s["unusable"]} state; the config piece has enabled false '
                'or no provider model)')
    if s['unusable'] == 'missing':
        return 'fallback-mode: anthropic (no state yet: run `fallback-mode tick` or install the timer)'
    if s['unusable'] == 'corrupt':
        return 'fallback-mode: anthropic (the state file is corrupt; the next tick rewrites it)'
    if s['unusable'] == 'stale':
        age = s['state_age_s']
        return (f'fallback-mode: anthropic (the state is stale: written {int(age // 60) if age is not None else "?"}'
                f' min ago, the timer may be stopped; it said {s["stored_mode"]})')
    parts = []
    if s['mode'] == 'fallback':
        parts.append(f'fallback since {stamp(s["since"])} (episode {s["episode"]}): {N.reason_text(s["reason"])}')
    else:
        parts.append('anthropic' + (f' (episode {s["episode"]} ended)' if s['episode'] else ''))
    if s['reading_trusted']:
        parts.append(reading_text(s))
        parts.append(D.extra_text(s['extra']))
    else:
        why = s['problem'] and reader.PROBLEMS.get(s['problem'], s['problem'])
        parts.append(f'reading unknown since {stamp(s["reading_at"]) if s["reading_at"] else "ever"}'
                     + (f' ({why})' if why else ''))
    rejected = s.get('credential_rejected')
    if s['provider_ok'] is not None:
        # An answering provider that refuses the credential is not ok: it is reported as what it is.
        parts.append('provider ' + (('answers' if rejected else 'ok') if s['provider_ok'] else
                                    ('no provider usable' if s['provider_chain'] else 'NOT answering')))
    parts += [credential_text(row) for row in S.rejections(rejected)]
    if s['provider_chain']:
        parts.append('providers in order: ' + ' | '.join(
            f'{row["name"]} {row["state"]}' + (f' [{engine_text(row)}]' if engine_text(row) else '')
            for row in s['providers']))
        if s['provider_ignored']:
            parts.append('the `provider` setting is ignored: `providers` is set')
        if s['provider_waiting']:
            retries = [row['retry'] for row in s['providers'] if row['status'] == 'latched' and row['retry']]
            parts.append('every reserve provider is out: the work waits' + (
                f' (a probe is released after {stamp(min(retries))})' if retries else ' (one run is released as a probe)'))
    else:
        latch = S.latch(s)
        if latch:
            phase = S.latch_phase(s, s['now'])
            why = 'out of credit' if latch.get('reason') == 'credit_refused' else 'not answering'
            parts.append(f'reserve provider {why}: the work waits' + (
                f' (a probe is released after {stamp(latch["until"])})' if phase == 'waiting' else ' (one run is released as a probe)'))
    if s['forced']:
        scope = f', session {s["forced"]["session"]}' if s['forced'].get('session') else ''
        parts.append(f'forced until {stamp(s["forced"]["until"])}{scope}')
    if s.get('plan_projects'):
        parts.append(plan_projects_text(s['plan_projects']))
    return 'fallback-mode: ' + '; '.join(parts)


def cmd_status(args, cfg, now):
    s = status_data(cfg, now)
    line = status_line(s)
    if s['credential_rejected'] and 'credential REJECTED' not in line:
        # also when the state itself is not usable
        line += ''.join('; ' + credential_text(row) for row in S.rejections(s['credential_rejected']))
    if s['launcher_error']:
        line += f'; sandbox launcher refused: {s["launcher_error"]}'
    if s.get('plan_projects') and 'plan projects:' not in line:
        line += '; ' + plan_projects_text(s['plan_projects'])
    print(json.dumps(s, indent=2, sort_keys=True) if args.json else line)
    return OK


# ------------------------------------------------------------------ doctor

def systemctl(*argv):
    try:
        return subprocess.run(['systemctl', '--user', *argv], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return None


def provider_credential_checks(pcfg: dict, report) -> None:
    """The base URL and credential checks of one provider (`pcfg` is `config.for_provider`'s); `report` prints a line."""
    opencode = C.engine_of(pcfg['provider']) == 'opencode'
    info = C.base_url_info(pcfg['provider'], keep_v1=opencode)
    if info['variable']:
        # The URL is not a secret, but where it comes from is said by the variable's name, never by a value.
        report(bool(info['url']), (f'provider base URL configured, read from the variable {info["variable"]} of the '
                                   'credential file' if info['url'] else
                                   f'no provider base URL: {info["problem"]} (provider.auth.base_url_env): no run can '
                                   'start on this provider'))
    else:
        report(bool(info['url']), 'provider base URL configured, read from provider.base_url' if info['url'] else
               'no provider base URL is configured (provider.base_url): no run can start')
    if info['trimmed']:
        report(True, 'the base URL ended in /v1: it is dropped, because the CLI adds /v1/messages itself')
    leftover = (C._raw_nested().get('provider') or {}) if not C.explicit(pcfg) else {}
    leftover = leftover.get('auth_token') if isinstance(leftover, dict) else None
    if leftover is not None:
        report(False, 'provider.auth_token is ignored: the credential is never a configuration value; put it in a file '
                      'and name the file in auth.token_file (and its variable in auth.token_env)', fails=False)
    token_file = R.token_file(pcfg)
    token_env = (pcfg['provider'].get('auth') or {}).get('token_env', '').strip()
    if token_file:
        if not token_env:
            report(False, 'provider.auth.token_env is empty: the launcher refuses to start until it names the '
                          'variable that receives the credential', fails=False)
        try:
            mode = stat.S_IMODE(os.stat(token_file).st_mode)
        except OSError:
            mode = None
        if mode is None:
            report(False, f'the credential file ({os.path.basename(token_file)}) does not exist: the launcher refuses '
                          'to start until it does', fails=False)
        elif mode & 0o077:
            report(False, f'the credential file is readable by other users (mode {mode:04o}); use 0600', fails=False)
        else:
            report(True, f'the credential file is private (mode {mode:04o})')
    else:
        if C.provider_base_url(pcfg['provider']):
            # A provider reached by its own address nearly always wants a key: a run would start and end "Not logged in".
            report(False, 'provider.base_url is set but no credential is configured (provider.auth.token_file and '
                          'token_env): a run will end blocked for want of a credential unless this provider needs '
                          'none', fails=False)
        else:
            report(True, 'no credential file configured: the provider needs none')
    if token_file:
        # What the launcher will do with the file, said without its content: the same reading it makes at start.
        _token, problem = R.read_token(os.path.realpath(token_file), token_env or None)
        if problem:
            report(False, f'the credential cannot be resolved ({problem}): the launcher refuses to start until it can'
                          + (f' (variable {token_env})' if token_env else ''), fails=False)
        else:
            report(True, 'the credential resolves' + (f' from variable {token_env}' if token_env else ''))
            if token_env and opencode:
                # The client's configuration names its own variable, whatever the file calls the line.
                report(True, f'the opencode client receives the credential as {OC.KEY_ENV}')
            elif token_env:
                # The name the launcher gives it, computed as the launcher computes it: the CLI reads no other.
                cli_env = R.cli_token_env(pcfg)
                report(cli_env in R.CLI_CREDENTIAL_VARS,
                       f'the CLI receives the credential as {cli_env}' if cli_env in R.CLI_CREDENTIAL_VARS else
                       f'the CLI would receive the credential as {cli_env or "nothing"}, a variable it does not read: '
                       'every run would end "Not logged in"')


def chain_report(name: str, report):
    """`report` for one provider of a chain: its lines carry its name and, being about one of several, never fail
    the doctor on their own (it fails when none of them is usable)."""
    def line(ok, text, fails=True):
        report(ok, f'[{name}] {text}', fails=False)
    return line


def engine_report(entry: dict, line) -> None:
    """The `doctor` lines of an opencode provider that has a binary: the engine, model and binary, the version read now
    (a private home and a time limit; the tick keeps one for `status`), and a warning for a version other than the one
    the engine was tested with. A missing binary is the `no_engine` line already. Never a failure of its own."""
    path = C.opencode_binary(entry)[0]
    if path is None:
        return
    found = provider.read_version(os.path.realpath(path))
    version = found['version']
    line(True, f'opencode engine: model {entry.get("model") or "none"}, binary {path}, '
               f'version {version or "not read"}')
    if version is None:
        line(False, f'the opencode version could not be read: {found["problem"]}', fails=False)
    elif version != OC.TESTED_VERSION:
        line(False, f'the opencode version is {version}, not the tested {OC.TESTED_VERSION}: event shapes and the '
                    'configuration may differ', fails=False)


def cmd_doctor(args, cfg, now):
    if not C.active(cfg):
        print('fallback-mode: disabled (enabled is false or no provider model): nothing to check')
        return OK
    problems = []

    def report(ok, text, fails=True):
        print(('ok    ' if ok else ('FAIL  ' if fails else 'warn  ')) + text)
        if not ok and fails:
            problems.append(text)

    if C.explicit(cfg):
        for entry in C.chain(cfg):
            pcfg = C.for_provider(cfg, entry['name'])
            provider_credential_checks(pcfg, chain_report(entry['name'], report))
    else:
        provider_credential_checks(cfg, report)
    for rejected in S.rejections(chain.standing_rejection(cfg)):
        report(False, credential_text(rejected) + '; check the credential file and `fallback-mode run logs '
                      f'{re.sub(r"[^0-9a-f-]", "", str(rejected.get("run")))[:40]}`')
    report(os.path.isfile(reader.account_switch_path()), 'accounts module (account-switch script) present')
    history = reader.app_history_status(cfg, now)
    if history['status'] != 'disabled':
        age = history['age_s']
        how = {'fresh': f'readable and fresh ({int(age // 60)} min old)' if age is not None else 'readable and fresh',
               'stale': f'readable but stale ({int(age // 60)} min old)' if age is not None else 'readable but stale',
               'absent': 'file not found (this machine has no app usage history)',
               'unreadable': 'file not readable as a usage history',
               'no-sample': 'no sample for the app\'s organisation',
               'no-org': 'the app\'s organisation is unknown'}[history['status']]
        report(history['status'] == 'fresh', 'app usage history source: ' + how, fails=False)
    live = reader.session_usage_status(cfg, now)
    age = live['age_s']
    how = {'fresh': f'readable and fresh ({int(age // 60)} min old)' if age is not None else 'readable and fresh',
           'stale': f'readable but stale ({int(age // 60)} min old)' if age is not None else 'readable but stale',
           'absent': 'file not found (no get_usage call has been captured yet)',
           'unreadable': 'file not readable as a get_usage capture',
           'other-org': 'the capture belongs to another organisation'}[live['status']]
    report(live['status'] == 'fresh', 'app get_usage source: ' + how, fails=False)
    st = S.read(now, cfg['state_max_age_s'])
    if st['unusable'] is None:
        report(True, f'state fresh (written {int(st["age"])} s ago)')
    elif st['unusable'] == 'stale':
        report(False, f'state is stale (written {int((st["age"] or 0) // 60)} min ago): the timer is stopped or failing')
    else:
        report(False, f'state is {st["unusable"]}: run `fallback-mode tick`')
    res = systemctl('is-active', TIMER)
    report(bool(res and res.stdout.strip() == 'active'), f'timer {TIMER} active')
    needed = st.get('mode') == 'fallback' or runs_queued()
    if C.explicit(cfg):
        # Each provider is checked on its own; the doctor fails only when none of them can be used (design D7).
        usable, rejecting = [], chain.rejected_providers(cfg)
        for entry in chain.states(cfg, S.read(now, cfg["state_max_age_s"]), now):
            line = chain_report(entry['name'], report)
            health = (entry['provider'].get('health_url') or '').strip()
            answering = provider.probe(health) if health else None
            if entry['status'] == 'no_credential':
                line(False, f'no credential, skipped: {entry["why"]}', fails=False)
            elif entry['status'] == 'no_base_url':
                line(False, f'no base URL, skipped: {entry["why"]}', fails=False)
            elif entry['status'] == 'no_engine':
                line(False, f'no engine, skipped: {entry["why"]}', fails=False)
            elif entry['status'] == 'not_configured':
                line(False, 'not configured (it needs a base URL and a model)', fails=False)
            elif health:
                line(bool(answering), 'answers its health URL' + ('' if answering or needed else
                                                                 ' (asleep: the launcher starts it when needed)'),
                     fails=False)
            else:
                line(True, 'health URL not configured: known by its runs')
            if C.engine_of(entry['provider']) == 'opencode':
                engine_report(entry['provider'], line)
            if entry['status'] not in ('no_credential', 'no_base_url', 'no_engine', 'not_configured') \
                    and entry['name'] not in rejecting \
                    and (answering is None or answering or not needed):
                usable.append(entry['name'])
        report(bool(usable), f'at least one reserve provider is usable ({", ".join(usable) or "none"})')
    elif not cfg['provider']['health_url'].strip():
        # Optional by design (D5): a provider without a health URL counts as available and is known by its runs.
        print('ok    provider health URL not configured: the provider is known by its runs')
    else:
        answering = provider.probe(cfg['provider']['health_url'])
        report(answering, 'provider answers its health URL' + ('' if answering or needed else
                                                              ' (asleep: the launcher starts it when needed)'),
               fails=needed)
    report(os.path.isfile(os.path.join(paths.claude_dir(), 'scripts', LAUNCHER)), f'launcher scripts/{LAUNCHER} installed')
    context_report(C.for_provider(cfg, C.names(cfg)[0]) if C.explicit(cfg) else cfg, report)   # counts each failing line
    plan_report(cfg)
    print('fallback-mode doctor: ' + ('all good' if not problems else f'{len(problems)} problem(s)'))
    return OK if not problems else FAILED


def plan_report(cfg: dict) -> None:
    """Report which projects stay on the plan during an episode and where each comes from."""
    rows = plan.entries(cfg.get('plan_projects'))
    if not rows:
        print('ok    plan projects: none')
        return
    for row in rows:
        print(f'ok    plan project: {plan_project_label(row)}')


def context_report(cfg: dict, report) -> list[str]:
    """The context check (design D12): the settings the launcher builds for a run, one line per mandatory location of
    the machine's context, denied to the run or not. Returns how many are not. The settings are built for a neutral
    worktree in a temporary directory: doctor's own directory may be the home, which no run may have as worktree."""
    mandatory = B.mandatory_denials()
    try:
        with tempfile.TemporaryDirectory(prefix='fallback-doctor-') as temporary:
            work = os.path.join(temporary, 'work')
            os.makedirs(work)
            settings = B.settings(cfg, work, os.path.join(temporary, 'tmp'), extra_deny=[R.token_file(cfg) or ''],
                                  mandatory=mandatory)
    except ValueError as exc:
        if 'provider URL' in str(exc):
            # No host for the sandbox network allow-list: no run can start, which doctor reports on the base URL line.
            print('warn  the context of a reserve run is not checked without a provider base URL: no run can start')
            return 0
        report(False, f'sandbox settings of a reserve run: {exc}')
        return 1
    gaps = set(B.context_gaps(settings, mandatory))
    for label in dict.fromkeys(label for label, _path in mandatory):
        report(label not in gaps, f'context of the machine denied to a reserve run: {label}')
    # The read view is an allow-list (design D16.5): the usual places of other data are outside it. Named by their
    # system names only, never a path below them.
    denied = settings['sandbox']['filesystem']['denyRead']
    visible = [name for name in B.VIEW_PROBES
               if os.path.lexists(name) and not os.path.islink(name)
               and not any(B._covers(entry, os.path.realpath(name)) for entry in denied)]
    report(not visible, 'the view of a reserve run is an allow-list: '
           + (f'{", ".join(visible)} visible' if visible else f'{", ".join(B.VIEW_PROBES)} not visible'))
    # The home is denied whole, so every checkout under it is out of reach without an entry; the list only matters
    # for checkouts kept outside the home, which the module cannot find by itself.
    print('ok    checkouts under the home are denied with it; sandbox.other_checkouts names '
          + (f'{len(cfg["sandbox"]["other_checkouts"])} outside it' if cfg['sandbox']['other_checkouts']
             else 'none outside it'))
    return len(gaps) + bool(visible)


# ------------------------------------------------------------------ force

def parse_duration(text: str):
    m = re.fullmatch(r'(\d+)\s*([smh]?)', text.strip())
    return int(m.group(1)) * {'': 1, 's': 1, 'm': 60, 'h': 3600}[m.group(2)] if m else None


def cmd_force(args, cfg, now):
    if args.action == 'on' and (args.session or '').startswith('local_'):
        print('fallback-mode: --session needs the CLI session id (a UUID) from the hook input, not the desktop app '
              'local_ id; pass the CLI session id', file=sys.stderr)
        return USAGE
    try:
        with S.locked():
            stored = S.fresh_raw(now, cfg['state_max_age_s'])
            st = D.base_state(stored)
            if args.action == 'off':
                if stored is None:
                    print('fallback-mode: nothing was forced')
                    return OK
                st['forced'] = None
                msg = 'fallback-mode: force ended'
            else:
                seconds = parse_duration(args.duration or '')
                if not seconds or seconds > MAX_FORCE_S:
                    print('fallback-mode: --for must be a duration of at most 30 minutes (for example 5m)',
                          file=sys.stderr)
                    return USAGE
                if not C.active(cfg):
                    print('fallback-mode: the module is disabled (enabled false or no provider model): nothing to force',
                          file=sys.stderr)
                    return REFUSED
                st['forced'] = {'until': now + seconds, 'session': args.session or None, 'set_at': now}
                msg = (f'fallback-mode: forced fallback until {stamp(now + seconds)}'
                       + (f' for session {args.session}' if args.session else ''))
            new = dict(stored or {}, **{k: st[k] for k in ('mode', 'episode', 'since', 'reason', 'entered_key',
                                                          'reading_at', 'forced')})
            S.write(new, now)
            S.sync_flag(new, now)
    except OSError as exc:
        print(f'fallback-mode: cannot write the state: {exc}', file=sys.stderr)
        return FAILED
    print(msg)
    return OK


# ------------------------------------------------------------------ install

def cmd_install(args, cfg, now):
    from . import install
    return install.run(args.command, cfg, args.script, now, print_only=getattr(args, 'print_only', False))


# ------------------------------------------------------------------ fallback runs

def prepare_immediate_run(cfg, now):
    """An --now run does not wait for the timer: probe once, persist the health and let dispatch start it at once."""
    with S.locked():
        stored = S.fresh_raw(now, cfg['state_max_age_s'])
        if stored and chain.waiting(chain.states(cfg, stored, now)) or (
                stored and not C.explicit(cfg) and S.latch_phase(stored, now) == 'waiting'):
            return   # the provider is latched: `--now` does not get around the wait
        new = dict(stored or D.base_state(None))
        oks = dict(new.get('provider_oks')) if isinstance(new.get('provider_oks'), dict) else {}
        provider_ok = new.get('provider_ok')
        probed = False
        for entry in chain.states(cfg, new, now):
            if entry['status'] == 'latched' or (C.explicit(cfg) and entry['status'] in (
                    'not_configured', 'no_credential', 'no_base_url', 'no_engine')):
                continue
            oks[entry['name']] = provider.check(C.for_provider(cfg, entry['name']))['ok']
            probed = True
        if probed:
            provider_ok = chain.summary_ok(cfg, oks, provider_ok) if C.explicit(cfg) else oks['default']
        episode = new.get('episode', 0)
        change = provider.change(new.get('provider_ok'), provider_ok, episode, new.get('provider_notified_episode'))
        new.update(provider_ok=provider_ok)
        if C.explicit(cfg):
            new.update(provider_oks=oks or None)
        if change == 'down':
            new['provider_notified_episode'] = episode
        S.write(new, now)
        S.sync_flag(new, now)
    if change == 'down':
        N.announce('provider-down', now, episode, service=has_service(cfg))


def cmd_run(args, cfg, now):
    try:
        if args.run_command == 'add':
            data = runs.add(args.cwd, args.brief_file, args.check, args.label or '', args.now, cfg, now, args.tier)
            print(data['id'])
            if args.now:
                if not C.active(cfg):
                    print('fallback-mode: --now needs an enabled module and a configured model', file=sys.stderr)
                    return REFUSED
                prepare_immediate_run(cfg, now)
                runs.dispatch(cfg, now, args.script)
            return OK
        if args.run_command == 'list':
            project = runs.project_of(args.project) if args.project else None
            rows = [runs.summary(row) for row in runs.all_runs() if project is None or row.get('project') == project]
            if args.json:
                print(json.dumps(rows, indent=2, sort_keys=True))
            else:
                for row in rows:
                    # The reason ends the line: a token of the runner, `-` while there is none.
                    print(' '.join(str(row.get(key) or '-') for key in ('id', 'status', 'project', 'branch', 'label',
                                                                       'reason')))
                    if row.get('model_error'):
                        print(f'  model said (data): {row["model_error"]}')
                    if runs.provider_text(row):
                        print(f'  {runs.provider_text(row)}')
            return OK
        if args.run_command == 'cancel':
            data = runs.cancel(args.id, now)
            print(f'{data["id"]} cancelled')
            return OK
        if args.run_command == 'logs':
            # Escapes and control characters removed: the log is printed as plain text only (design D17.6).
            print(runs.UNTRUSTED_NOTE)
            sys.stdout.write(runs.printable(runs.logs(args.id)))
            return OK
        if args.run_command == 'commits':
            print(runs.UNTRUSTED_NOTE)
            sys.stdout.write(runs.commits(args.id))
            return OK
        if args.run_command == 'result':
            result = runs.result(args.id)
            if args.json:
                print(json.dumps(runs.printable_result(result), indent=2, sort_keys=True, ensure_ascii=True))
            else:
                reason = runs.safe_reason(result.get('reason'))
                print(f'{args.id} {result.get("outcome")}' + (f': {reason}' if reason else ''))
                served = runs.provider_text(result)
                if served:
                    print(f'  {served}')
                if runs.usage_text(result):
                    print(f'  {runs.usage_text(result)}')
            return OK
        if args.run_command == 'stop':
            data = runs.stop(args.id, now)
            print(f'{data["id"]} {data["status"]}')
            return OK
        if args.run_command == 'wait':
            deadline = time.monotonic() + args.timeout if args.timeout is not None else None
            try:
                poll = max(0.01, float(os.environ.get('FALLBACK_MODE_RUN_POLL_S', '0.2')))
            except ValueError:
                poll = 0.2
            while True:
                data = runs.load(args.id)
                outcome = data.get('status')
                if outcome in runs.FINISHED:
                    reason = runs.safe_reason(data.get('reason'))
                    print(f'{args.id} {outcome}' + (f': {reason}' if reason else ''))
                    if runs.provider_text(data):
                        print(f'  {runs.provider_text(data)}')
                    return OK if outcome == 'done' else FAILED
                if deadline is not None and time.monotonic() >= deadline:
                    print(f'{args.id} still {outcome}')
                    return 124
                time.sleep(poll)
        print(f'fallback-mode: run {args.run_command} is not implemented yet', file=sys.stderr)
        return USAGE
    except runs.RunError as exc:
        print(str(exc), file=sys.stderr)
        return exc.code


def cmd_internal_run(args, cfg, now):
    from . import runner
    # A stop (`run stop`, a killed unit) leaves through SystemExit, so the check's and the launcher's temporary
    # directories go with the runner as they do with the launcher (review nine, minor A).
    signal.signal(signal.SIGTERM, runner.terminated)
    result = runner.execute(args.id, cfg, now)
    outcome = result.get('outcome') or result.get('status')
    print(f'{args.id} {outcome}')
    return OK if outcome == 'done' else FAILED


# ------------------------------------------------------------------ parser

def build_parser():
    p = argparse.ArgumentParser(prog='fallback-mode', description='Move automatic model work to a fallback provider while the plan\'s usage is nearly spent.',
                                epilog='See the header of the script for the settings and the exit codes.')
    p.add_argument('--now', dest='clock', help='simulated clock: epoch seconds or an ISO timestamp')
    sub = p.add_subparsers(dest='command', required=True, metavar='COMMAND')
    t = sub.add_parser('tick', help='read usage, decide the mode, write the state file (what the timer runs)')
    t.add_argument('--fresh', action='store_true', help='ignore the usage cache age')
    t.set_defaults(func=cmd_tick)
    s = sub.add_parser('status', help='one line: the mode, why, since when, reading and provider')
    s.add_argument('--json', action='store_true')
    s.set_defaults(func=cmd_status)
    sub.add_parser('doctor', help='check config, accounts module, state age, timer, provider and launcher'
                   ).set_defaults(func=cmd_doctor)
    f = sub.add_parser('force', help='force the fallback mode for a live check (at most 30 minutes), or end it')
    f.add_argument('action', choices=['on', 'off'])
    f.add_argument('--for', dest='duration', help='how long, for example 5m (at most 30m); required with `on`')
    f.add_argument('--session', help='act only for this CLI session id (a UUID, not the desktop app local_ id)')
    f.set_defaults(func=cmd_force)
    i = sub.add_parser('install', help='write the user service and timer and link the names in bin_links')
    i.add_argument('--print', dest='print_only', action='store_true', help='show everything and write nothing')
    i.set_defaults(func=cmd_install)
    sub.add_parser('uninstall', help='remove only what install recorded').set_defaults(func=cmd_install)
    internal = sub.add_parser('_run', help=argparse.SUPPRESS)
    internal.add_argument('id')
    internal.set_defaults(func=cmd_internal_run)
    r = sub.add_parser('run', help='queue, inspect and control detached fallback-model runs')
    rs = r.add_subparsers(dest='run_command', required=True, metavar='ACTION')
    a = rs.add_parser('add', help='queue a brief in a linked git worktree')
    a.add_argument('--cwd', required=True, help='linked worktree (or a directory inside it)')
    a.add_argument('--brief-file', required=True, help='brief to copy into the private run folder')
    a.add_argument('--check', required=True, help='shell command the runner executes after the model exits')
    a.add_argument('--label', help='short human-readable label')
    a.add_argument('--now', action='store_true', help='start even outside fallback mode, as soon as the provider answers')
    a.add_argument('--tier', choices=['main', 'small'], default='main',
                   help='model tier of the run: main (default) or small (a review, a summary, a classification)')
    l = rs.add_parser('list', help='list runs without reading their briefs or check commands')
    l.add_argument('--project', help='only runs of the project containing this directory')
    l.add_argument('--json', action='store_true')
    c = rs.add_parser('cancel', help='cancel a pending run')
    c.add_argument('id')
    w = rs.add_parser('wait', help='wait for a run; 0 done, 1 unsuccessful, 124 timeout')
    w.add_argument('id')
    w.add_argument('--timeout', type=float, help='maximum seconds to wait')
    for name, help_text in (('logs', 'print a run\'s combined model and check output, as plain text'),
                            ('commits', 'print the commits a run left in its quarantine ref, as plain text'),
                            ('result', 'print a run\'s current or finished result'),
                            ('stop', 'stop only this run\'s unique systemd user unit')):
        command = rs.add_parser(name, help=help_text)
        command.add_argument('id')
        if name == 'result':
            command.add_argument('--json', action='store_true')
    r.set_defaults(func=cmd_run)
    return p


def main(argv, script):
    args = build_parser().parse_args(argv)
    args.script = script
    if args.clock:
        os.environ['FALLBACK_MODE_NOW'] = args.clock
    now = paths.now()
    try:
        cfg = C.load()
    except Exception:   # a config that cannot be read never breaks the command: the defaults apply
        cfg = {k: C._copy(v) for k, v in C.DEFAULTS.items()}
    return args.func(args, cfg, now)
