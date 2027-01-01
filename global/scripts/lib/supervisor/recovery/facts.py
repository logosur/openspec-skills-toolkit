"""The facts an examination of one supervisor needs, read from the machine and from the inventory (design D4, D11).

Nothing is decided here (`rules` does). A fact that cannot be read is named in `unreadable`, or is None, and neither stops
anybody. The format of the inventory is known in `rows` and nowhere else; the reader of steps and products is its own."""
import hashlib
import importlib.machinery
import importlib.util
import json
import os
import re
import shlex
import subprocess
import time

from . import hold, rules
from .. import (census, handoff, human_turns, lock, memory_gate, providers, recycle, recycle_apply, resume_admit, revival,
                settings, stopped, transcripts, util)

INVENTORY_FORMAT = 1
UNREAD = 'unknown: {} could not be read'
SCRIPTS = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
_GIT_ACT = re.compile(r'(^|/|\s)git(\s+-\S+(\s+[^-\s]\S*)?)*\s+(merge|rebase|push|pull|cherry-pick|revert)\b')
_DEPLOY = re.compile(r'(^|[\s/_-])deploy([\s._-]|$)|\brsync\b.*\s\S+:')
_WRAPPED = re.compile(r'<cross-session-message\b[^>]*>(.*)</cross-session-message>', re.S)
_WATCHER = re.compile(r'supervisor-lock\s+wait\b')


def gate_readers():
    """The module of `fallback-gate`, loaded from its file: its readers of git and of the deploy lock are used here as
    they are. None when it cannot be loaded."""
    try:
        path = os.path.join(os.path.dirname(SCRIPTS), 'hooks', 'fallback-gate')
        loader = importlib.machinery.SourceFileLoader('fallback_gate_for_recovery', path)
        module = importlib.util.module_from_spec(importlib.util.spec_from_loader(loader.name, loader))
        loader.exec_module(module)
        return module
    except Exception:
        return None


def _digest(text):
    return hashlib.sha256(str(text or '').strip().encode('utf-8')).hexdigest()


class Machine:
    def __init__(self, proc='/proc', now=time.time, sleep=time.sleep):
        self.proc, self.now, self.sleep = proc, now, sleep

    # ------------------------------------------------------------------------------------------------ the inventory

    def rows(self, project=None):
        """The hung supervisors (`inventory --hung --json`) or, with `project`, every session of it with `alarm`, in
        format 1. None when it cannot be read, is another format or did not answer: never «nothing is hung»."""
        given = os.environ.get('SUPERVISOR_INVENTORY')
        argv = shlex.split(given) if given else [os.path.join(SCRIPTS, 'supervisor-lock'), 'inventory']
        argv += ['--project', project, '--json'] if project else ['--hung', '--json']
        try:
            out = subprocess.run(argv, capture_output=True, text=True, timeout=60)
            found = json.loads(out.stdout)
        except (OSError, ValueError, subprocess.SubprocessError):
            return None
        if out.returncode or not isinstance(found, list) or not all(
                isinstance(one, dict) and one.get('format') == INVENTORY_FORMAT for one in found):
            return None
        return found

    def alarms(self, project, but):
        """The rows of `project` in alarm other than the one of `but`, hung sessions first; None when not known."""
        rows = self.rows(project) if project else None
        if rows is None:
            return None
        return sorted((one for one in rows if one.get('alarm') and one.get('app_session') != but),
                      key=lambda one: one.get('reason') != 'quiet')

    def turn(self, path):
        """What the inventory's reader of steps says of a transcript, or None."""
        try:
            from ..inventory import steps
            return steps.read(path, self.now())
        except Exception:
            return None

    def not_proven(self, project):
        """Why an attempt may not be made for `project` although the switch says so, or None: its inventory is not `on`,
        or the probe of design D22 has not passed with what is in use."""
        found = settings._load_raw('supervision', {}).get('inventory')
        found = found if isinstance(found, dict) else {}
        listed = found.get('on') if isinstance(found.get('on'), list) else []
        if found.get('mode') != 'on' and project not in listed and os.path.basename(project or '') not in listed:
            return 'the inventory is not on for it'
        try:
            from . import probe
        except ImportError:
            return 'the probe of design D22 is not there yet'
        why = probe.not_passed(project)
        return why and f'the probe of design D22 has not passed: {why}'

    # ------------------------------------------------------------------------------------------------- the session

    def live(self, session):
        """The record of the live process of the app session `session`, or None."""
        for record in census.read_json_files(os.path.join(census.cli_dir(), '*.json')):
            if record.get('hostSessionId') == session and census.process_alive(record):
                return record
        return None

    def transcript(self, session, cli=None, cwd=None):
        record = self.live(session) or {}
        cli, cwd = record.get('sessionId') or cli, record.get('cwd') or cwd or self.project_of(session)
        return transcripts.session_files(cli, cwd or '')[0]

    def project_of(self, session):
        return (lock.read_locks().get(session) or {}).get('checkout')

    def _turn_of(self, session, row=None):
        path = self.transcript(session, (row or {}).get('cli_session'), (row or {}).get('project'))
        return path, (self.turn(path) if path else None)

    @staticmethod
    def _at(step):
        return getattr(step, 'at', step)

    def processes(self, pid):
        """[{pid, command, since}] of every process below `pid`."""
        try:
            with open(os.path.join(self.proc, 'stat')) as fh:
                boot = int(re.search(r'^btime (\d+)', fh.read(), re.M).group(1))
            names = [name for name in os.listdir(self.proc) if name.isdigit()]
        except (OSError, AttributeError):
            return []
        children, table = {}, {}
        for name in names:
            try:
                with open(os.path.join(self.proc, name, 'stat'), errors='replace') as fh:
                    fields = fh.read().rsplit(')', 1)[1].split()
                with open(os.path.join(self.proc, name, 'cmdline'), 'rb') as fh:
                    command = fh.read().replace(b'\0', b' ').decode(errors='replace').strip()
                children.setdefault(int(fields[1]), []).append(int(name))
                table[int(name)] = {'pid': int(name), 'command': command,
                                    'since': boot + int(fields[19]) / os.sysconf('SC_CLK_TCK')}
            except (OSError, ValueError, IndexError):
                continue
        found, pending = [], list(children.get(pid, ()))
        while pending:
            one = pending.pop()
            found.append(table[one])
            pending += children.get(one, ())
        return sorted(found, key=lambda each: each['pid'])

    def acts(self, pid):
        """What below the session merges, rebases, pushes, deploys or holds the deploy lock."""
        found, below = [], self.processes(pid)
        for one in below:
            kind = 'git' if _GIT_ACT.search(one['command']) else 'deploy' if _DEPLOY.search(one['command']) else None
            if kind:
                found.append({'kind': kind, 'command': one['command'][:200], 'since': one['since']})
        gate = gate_readers()
        paths = settings._load_raw('fallback-mode', {}).get('deploy_lock_paths') or []
        if not found and gate and paths and gate.deploy_lock_held({'deploy_lock_paths': paths}, pid):
            found.append({'kind': 'deploy', 'command': 'holds the deploy lock', 'since': self.now()})
        return found

    # --------------------------------------------------------------------------------------------- the examination

    def ordered(self, session, project):
        """What the owner ordered that keeps this supervisor quiet: `asleep`, `pause`, `standby`, `reserve` or None."""
        try:
            from .. import asleep          # the switch of a supervisor left asleep by order, where it exists
        except ImportError:
            asleep = None
        if asleep and asleep.lock(lock.read_locks().get(session) or {'checkout': project}):
            return 'asleep'
        if providers.pause_of(project):
            return 'pause'
        if providers.machine_standby():
            return 'standby'
        return 'reserve' if providers.fallback_of(project=project) else None

    def gate(self, session, as_stopped=True, peek=True):
        """What the gate of costs says of waking it: `go`, `wait`, `handoff` (only a new session may go on), `no`,
        `replaced`, or None when it cannot be read. `as_stopped` asks as if its process had ended."""
        data = resume_admit.ask('revive', [session], peek=peek, as_stopped=as_stopped)
        if data is None:
            return 'go'
        row = next((one for one in data.get('results') or () if one.get('target') == session), None)
        if row is None:
            return None
        verdict = str(row.get('verdict') or '')
        if verdict.startswith('GRANT'):
            return 'go'
        if verdict.startswith('DENIED'):
            return 'replaced' if str(row.get('reason') or '').startswith('replaced') else 'no'
        return 'handoff' if row.get('rule') == 'handoff' else 'wait'

    def gate_at_the_send(self, session, cold):
        """Warm: the ordinary question. Cold, or not known: as stopped, so the fresh lines the stop wrote do not pass
        for activity; and when it waits, ask again without looking only, so that the question reaches him."""
        gate = self.gate(session, as_stopped=cold)
        if cold and gate == 'wait':
            gate = self.gate(session, peek=False)
        return gate

    def handover(self, session, cli):
        """A recycle, a change of account or a relay in course, or None."""
        now = self.now()
        if any(recycle_apply.is_fresh(recycle.read_marker(one), now) for one in (session, cli) if one):
            return 'recycle'
        if revival.account_switch_rescue():
            return 'account-switch'
        try:
            if handoff.redirected(handoff.read(), [session, cli]):
                return 'relay'
        except ImportError:        # the module of the relays is not installed
            return None
        return None

    def service(self, path):
        """False when the last record of the transcript is a passing error of the service of the model."""
        return None if not path else not transcripts.transient_cut(transcripts.conv_records(path))

    def facts(self, session, row):
        """The facts of `rules.finding`, except `another` and `budget`, which are of the record of attempts."""
        now, unreadable = self.now(), []
        project, cli = row.get('project'), row.get('cli_session')
        path, turn = self._turn_of(session, row)
        if turn is None:
            unreadable.append('steps')
        background = row.get('background')
        if background is None:
            unreadable.append('background')
        presence = settings._load_raw('supervision', {}).get('presence_min', 20) * 60
        person = wrote = None
        try:
            records = transcripts.conv_records(path) if path else []
            person = 'dialog' if transcripts.waiting_on_human(records, now) else None
            wrote = human_turns.last_human_input(path, now - presence) if path else None
        except (OSError, TimeoutError, KeyError, ValueError):
            unreadable.append('owner')
        started, pid = row.get('pid_started'), row.get('pid')
        seen = (row.get('last_step') or {}).get('at') or row.get('since') or 0
        last = self._at(turn.last_step) if turn else None
        limit = row.get('limit_until')
        gate = self.gate(session)
        if gate is None:
            unreadable.append('gate')          # no answer stops nothing (R9)
        return {'row': row, 'ordered': self.ordered(session, project), 'unreadable': unreadable,
                'step_after_row': last is not None and int(last) > seen,
                'same_process': bool(pid) and census.proc_start(pid) == str(started),
                'in_turn': bool(turn and turn.open),
                'usage': False if limit and limit > now else providers.account_has_usage(),
                'service': self.service(path), 'person': person, 'owner_wrote_at': wrote, 'presence_s': presence,
                'handover': self.handover(session, cli), 'acts': self.acts(pid) if pid else [],
                'tests_in_limit': False,          # the inventory gives no row while one is within its limit
                'helper_step_at': max((one['step_at'] for one in background or ()
                                       if one.get('kind') == 'helper' and one.get('step_at')), default=None),
                'refused': gate == 'no'}

    def machine(self, session):
        """What is looked at again just before the stop and just after it."""
        record = self.live(session)
        _path, turn = self._turn_of(session)
        return {'process': (record['pid'], str(record.get('procStart'))) if record else None,
                'in_turn': None if turn is None else bool(turn.open),
                'last_step': self._at(turn.last_step) if turn else None}

    # ------------------------------------------------------------------------------------------- around the attempt

    def saved(self, session, row):
        """What the turn that is about to be stopped had going (R4). Nothing is changed on disk."""
        _path, turn = self._turn_of(session, row)
        pending = next(iter(getattr(turn, 'pending', None) or ()), None)
        background = row.get('background')
        alarms = self.alarms(row.get('project'), session)
        opened = recycle.open_git(row.get('project')) or {}
        changed = {}
        for checkout in opened:
            try:
                out = subprocess.run(['git', '-C', checkout, 'status', '--porcelain'], capture_output=True, text=True,
                                     timeout=10).stdout
            except (OSError, subprocess.SubprocessError):
                continue
            changed[checkout] = [line[3:] for line in out.splitlines()][:20]
        return {'open_order': getattr(pending, 'command', None) or getattr(pending, 'kind', None),
                'commands': [UNREAD.format('the background work')] if background is None
                else [one.get('label') for one in background if one.get('kind') == 'command'],
                'helpers': [one.get('label') for one in background or () if one.get('kind') == 'helper'],
                'git_open': [f'{name} in {checkout}' for checkout, names in opened.items() for name in names],
                'changed': changed, 'notices': [],
                'alarms': [UNREAD.format('the rows of your project')] if alarms is None
                else [f'{one.get("row")}: {one.get("reason")}' for one in alarms]}

    def _cli(self, session):
        record = self.live(session)
        return (record['sessionId'], record) if record and record.get('sessionId') else (None, None)

    def hold(self, session, project):
        """Write the hold of design D22 before the stop. Returns why it cannot be held, or None."""
        cli, record = self._cli(session)
        if not cli:
            return 'its process is not known'
        prompts = hold.scheduled(cli)
        if prompts is None:
            return 'what it scheduled for itself cannot be read'
        if any(hold.MARK.match(one) for one in prompts):
            return 'it scheduled a mark that the application changes when it arrives'
        found = self.transcript(session)
        answers = [one['_ts'] for one in (transcripts.conv_records(found) if found else [])
                   if one['type'] == 'assistant' and not one.get('isApiErrorMessage')]
        values = {'project': project, 'session': session, 'since': self.now(), 'scheduled': prompts,
                  'answered': answers[-1] if answers else None, 'notices': [], 'more': 0,
                  'process': [record['pid'], str(record.get('procStart'))]}
        try:
            hold.change(cli, lambda _old: values)
        except OSError:
            return 'its hold cannot be written'
        return None

    def rehold(self, session):
        """Read again what it scheduled, once the stop is proven. False when the first list has to stay."""
        cli, _record = self._cli(session)
        prompts = hold.scheduled(cli) if cli else None
        if prompts is None or not hold.read(cli):
            return False
        try:
            hold.change(cli, lambda data: dict(data, scheduled=data['scheduled'] + prompts))
        except OSError:
            return False
        return True

    def unhold(self, session):
        """For a session that was not stopped after all."""
        cli, _record = self._cli(session)
        if cli:
            hold.release(cli)

    def kept(self, session):
        cli, _record = self._cli(session)
        return hold.kept(cli) if cli else []

    def holds(self, session):
        """What may hold the message of a stopped supervisor, for `rules.held`."""
        path = self.transcript(session)
        answers = [one['_ts'] for one in (transcripts.conv_records(path) if path else [])
                   if one['type'] == 'assistant' and not one.get('isApiErrorMessage')]
        need = memory_gate.need_pct()
        memory = {'GO': True, 'WAIT': False, 'UNKNOWN': None, None: True}
        project = self.project_of(session)
        cold = not answers or self.now() - answers[-1] >= stopped.stale_after_s()
        gate = self.gate_at_the_send(session, cold)
        return {'replaced': project is None or gate == 'replaced', 'ordered': self.ordered(session, project),
                'gate': gate, 'cold': cold,
                'usage': providers.account_has_usage(), 'service': self.service(path) is not False,
                'memory': True if need is None or os.environ.get('SUPERVISOR_MEMORY_GATE') == 'off'
                else memory.get(memory_gate.verdict(need)[0]),
                'account_switch': bool(revival.account_switch_rescue())}

    def arrived(self, session, digest, since):
        """Whether the message of this digest is in the transcript after `since`."""
        path = self.transcript(session)
        for record in transcripts.conv_records(path) if path else []:
            if record['type'] != 'user' or record['_ts'] <= since:
                continue
            text = '\n'.join(str(item.get('text') or '') for item in transcripts.content_items(record)
                             if item.get('type') == 'text')
            if not text:
                content = (record.get('message') or {}).get('content')
                text = content if isinstance(content, str) else ''
            wrapped = _WRAPPED.search(text)
            if digest in (_digest(text), _digest(wrapped.group(1)) if wrapped else None):
                return True
        return False

    def success(self, session, attempt):
        """What `rules.success` needs. The orders of the owner are not known yet, so only a new product closes an attempt
        as recovered (design D6)."""
        sent = attempt['sent_at']
        _path, turn = self._turn_of(session)
        after = [self._at(step) for step in (turn.steps if turn else ())
                 if self._at(step) > sent and rules.own_step(getattr(step, 'command', None))]
        products = [one.at for one in (turn.products if turn else ()) if one.at > sent]
        record = self.live(session)
        below = self.processes(record['pid']) if record else []
        alarms = self.alarms(attempt.get('project'), None)
        return {'product_at': max(products, default=None), 'own_step_at': max(after, default=None),
                'turn_ended': bool(turn and not turn.open and (turn.ended_at or 0) > sent),
                'watcher': any(_WATCHER.search(one['command']) for one in below), 'alarm_rows': None if alarms is None else len(alarms),
                'movable_order': None, 'saved_open': None}

    def notify(self, title, text):
        providers.notify(title, text, f'supervision:recovery:{title}')
