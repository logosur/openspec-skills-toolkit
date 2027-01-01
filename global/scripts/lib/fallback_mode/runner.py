"""Execution of one detached fallback run (design D9, D15, D16, D17). This code never merges, integrates, checks out,
pushes or deploys, and moves no branch: a run's verified commits reach only a quarantine ref, and the supervisor
publishes them after review."""
from __future__ import annotations

import errno
import json
import os
import re
import resource
import shutil
import signal
import stat
import subprocess
import threading
import time

from . import chain
from . import notify as N
from . import config as C
from . import guard as G
from . import isolation as I
from . import paths, redact as R, runs
from . import sandbox as B
from . import state as S

PREAMBLE = """You are one detached fallback-model run. Work only in the supplied git repository and only on its brief.
You must not merge or integrate branches, deploy, answer queued questions, pause projects, change their priorities,
read credentials or secret files, or use a test-account store. The repository is a private copy of one feature
branch of the developer, and its git directory is read-only to you: git status, diff, log and show work, but you do
not commit, stage, stash, reset, merge, rebase or create a repository, and you never push. Edit the files of the work
tree. Before you end, write the message of your work (a short subject line, a blank line, then what you changed and
why) to the file .fallback-commit-message at the top of the work tree. When you end, the runner makes one commit of
the final work tree on top of the branch you started from, with that message and the developer's identity, checks
it, and keeps it unpublished for the supervisor to review; nothing else of the copy is kept. Do not add a nested git
repository, and do not add, change or delete anything under a .claude or .opencode directory, a .mcp.json, an
opencode.json, an opencode.jsonc or a CLAUDE.local.md: such work is never kept. Stop and report a decision that the
available documents do not settle instead of guessing. Run no integration or deployment after your check.
End your answer with exactly RESULT: done when the brief and its check are complete, or RESULT: blocked <why> when a
documented decision or a hard limit prevents completion.

You load none of the instructions, rules or memory of this machine: the brief, the files of the repository and the
project's own instructions (its CLAUDE.md and rules as the reviewed branch held them when this run started, appended
to your system prompt) are your context. Add no co-author trailer to the message, and no line, emoji or mention that
credits a tool or an AI.

The brief follows below.
"""

# Added to the brief of a run that was cut by a refusal for credit and is run again (design D17.2).
RETRY_LINE = ('A previous attempt at this brief was cut before it ended. Its work is not on this branch: it waits, '
              'unreviewed, for the supervisor, and this attempt starts again from the branch as it was published. Do '
              'the brief from the start.\n')

# Endings that count against a provider without a health URL: the model or its launcher failed and no result line
# was produced.
PROVIDER_ERROR_REASONS = ('model_failed', 'launcher_error')


def launcher_path() -> str:
    return os.path.join(paths.claude_dir(), 'scripts', 'claude-fallback')


def opencode_launcher_path() -> str:
    return paths.opencode_launcher_path()


def launcher_command(provider: dict, name: str, tier, explicit: bool) -> list[str]:
    """The command that serves one attempt on `provider` (named `name`), chosen by the provider's engine each time a
    run goes on to another one (design D2 of `fallback-opencode-engine`). A Claude entry gets the Claude CLI's launcher
    exactly as it always did; an opencode entry gets its own, which is always told the provider (such an entry only
    exists in a chain) and takes nothing else."""
    small = ['--fallback-tier', 'small'] if tier == 'small' else []
    if C.engine_of(provider) == 'opencode':
        return [opencode_launcher_path(), '--provider', name, *small]
    command = [launcher_path(), '-p', '--permission-mode', 'bypassPermissions', '--output-format', 'json', *small]
    if explicit:
        command += ['--provider', name]   # a chain of one `default` has no name to pass: the launcher's only one
    return command


def _text(value) -> str:
    if isinstance(value, bytes):
        return value.decode(errors='replace')
    return value or ''


def result_line(output: str) -> str | None:
    matches = re.findall(r'(?m)^RESULT:[ \t]*(done|blocked[^\n]*?)[ \t]*$', output)
    return matches[-1] if matches else None


def cli_result(stdout: str) -> dict | None:
    """The CLI's own result object (`--output-format json`): the whole standard output, or its last non-empty line,
    parsed as one JSON object whose `type` is `result`. None when the output is not that (design D17.5)."""
    text = (stdout or '').strip()
    candidates = [text, *reversed([line for line in text.splitlines() if line.strip()][-1:])]
    for candidate in candidates:
        try:
            document = json.loads(candidate)
        except (ValueError, TypeError):
            continue
        if isinstance(document, dict) and document.get('type') == 'result':
            return document
    return None


def model_text(stdout: str, result: dict | None) -> str:
    """What the model wrote: the `result` field of the CLI's result object, or the plain output without one."""
    if result is None:
        return stdout or ''
    text = result.get('result')
    return text if isinstance(text, str) else ''


def credit_refused(result: dict | None, cfg: dict) -> bool:
    """A refusal for credit, read from the CLI's structured result only (design D17.5): `is_error` true and an
    `api_error_status` among the configured statuses; `body_regex`, when set, must match `api_error_type` or, because
    some providers (an HTTP 429 "usage limit reached") send the reason as the error's text and no type, the `result`
    text of that same error object. Both are the CLI's own fields of an error it set itself: text the model wrote
    never reaches here, because an object without `is_error` and a configured status is never read at all."""
    if not isinstance(result, dict) or result.get('is_error') is not True:
        return False
    pattern = cfg['provider']['credit_refusal_pattern']
    statuses = {str(code) for code in pattern['statuses']}
    status = result.get('api_error_status')
    if isinstance(status, bool) or not isinstance(status, (int, str)) or str(status) not in statuses:
        return False
    body = pattern.get('body_regex') or ''
    if not body:
        return True
    try:
        return any(isinstance(text, str) and re.search(body, text, re.IGNORECASE)
                   for text in (result.get('api_error_type'), result.get('result')))
    except re.error:
        return True


# What the CLI says when it starts without a usable credential: "Not logged in · Please run /login", or the provider's
# 401 or 403. Such a run cannot succeed by waiting or retrying, so it ends `blocked` (reason `credential`).
CREDENTIAL_STATUSES = ('401', '403')
CREDENTIAL_TEXT = re.compile(r'not logged in|please run /login|invalid api key|invalid x-api-key|authentication[_ ]error'
                             r'|unauthorized', re.IGNORECASE)
MODEL_ERROR_MAX = 160


def credential_failure(model_exit: int, structured: dict | None, text: str) -> bool:
    """The model did not run for want of a credential: it exited with an error and either the CLI's error object
    carries a 401 or 403, or the first line of what it printed is the CLI's login message. The text is data: at worst
    a model that forges it turns a failed run into a blocked one."""
    if model_exit == 0:
        return False
    if isinstance(structured, dict) and structured.get('is_error') is True:
        status = structured.get('api_error_status')
        if not isinstance(status, bool) and isinstance(status, (int, str)) and str(status) in CREDENTIAL_STATUSES:
            return True
    return bool(CREDENTIAL_TEXT.search(first_line(text)))


def first_line(text: str) -> str:
    """The first non-empty line of `text`, made printable and cut short: the one line of the model's output a list or
    a result may show as data about why it failed."""
    for line in (text or '').splitlines():
        line = ' '.join(runs.printable(line).split())
        if line:
            return line[:MODEL_ERROR_MAX]
    return ''


def timeout_seconds(cfg: dict) -> float:
    override = os.environ.get('FALLBACK_MODE_RUN_TIMEOUT_S')
    if override:
        try:
            value = float(override)
            if value > 0:
                return value
        except ValueError:
            pass
    return cfg['runs']['timeout_min'] * 60


def check_command(run_id: str, command: str, sandboxed: list[str] | None = None) -> list[str]:
    """The check in its sandbox (`sandboxed`, from guard.check_command), admitted by heavy-job when its classifier
    calls the command heavy. Without `sandboxed` (tests of the classifier only) the plain shell command."""
    inner = sandboxed or ['sh', '-c', command]
    heavy = shutil.which('heavy-job')
    if heavy:
        try:
            classified = subprocess.run([heavy, 'classify', '--', command], capture_output=True, text=True, timeout=30)
            if classified.returncode == 0:
                return [heavy, 'run', '--kind', 'gate', '--label', f'fallback run {run_id} check', '--', *inner]
        except (OSError, subprocess.SubprocessError):
            pass
    return inner


# What the runner keeps of each output stream of the model and of the check (design D18): their head, decoded with
# replacement characters; the rest is read and dropped so that a process never blocks on a full pipe.
OUTPUT_MAX_BYTES = 4 * 1024 * 1024
# How often the runner measures what a working run has written (design D18.9): the free space of its disks every
# `DISK_FAST_S` seconds, a full walk every `DISK_POLL_S` seconds, and a walk at once when its disks lost more than
# the room the run had left at the last walk.
DISK_POLL_S = 30
DISK_FAST_S = 1
MIB = 1024 * 1024
# How long a stopped process group has between SIGTERM and SIGKILL, and what its leader left behind once it is gone.
KILL_GRACE_S = 10.0
LEFTOVER_GRACE_S = 2.0


class _Head:
    """The first `cap` bytes of a stream, read to its end by a thread of its own."""

    def __init__(self, stream, cap: int):
        self.parts, self.size, self.dropped, self.cap = [], 0, 0, cap
        self.thread = threading.Thread(target=self._read, args=(stream,), daemon=True)
        self.thread.start()

    def _read(self, stream):
        try:
            while True:
                chunk = stream.read(65536)
                if not chunk:
                    break
                room = max(self.cap - self.size, 0)
                if room:
                    self.parts.append(chunk[:room])
                    self.size += min(room, len(chunk))
                self.dropped += max(len(chunk) - room, 0)
        except (OSError, ValueError):
            pass

    def text(self) -> str:
        self.thread.join(5)
        text = b''.join(self.parts).decode('utf-8', errors='replace')
        if self.dropped:
            text += f'\n[runner: {self.dropped} more bytes of output dropped]\n'
        return text


def bounded_run(argv: list[str], timeout: float, cwd: str | None = None, env: dict | None = None,
                stdin_text: str | None = None, cap: int = OUTPUT_MAX_BYTES, watchdog=None, preexec_fn=None
                ) -> tuple[int, str, str, str | None]:
    """(exit status, stdout, stderr, why it was stopped) of a process in a group of its own (design D18): each
    stream bounded to its first `cap` bytes, the whole group stopped at `timeout` seconds or when the disk
    `watchdog` (a `DiskWatchdog`) names a reason: its free space every `DISK_FAST_S` seconds, a full walk every
    `DISK_POLL_S` seconds (design D18.9). Nothing of the group outlives the call."""
    process = subprocess.Popen(argv, cwd=cwd, env=env,
                               stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True,
                               preexec_fn=preexec_fn)
    out, err = _Head(process.stdout, cap), _Head(process.stderr, cap)
    if stdin_text is not None:
        def feed():
            try:
                process.stdin.write(stdin_text.encode())
                process.stdin.close()
            except (OSError, ValueError):
                pass
        threading.Thread(target=feed, daemon=True).start()
    deadline = time.monotonic() + timeout
    fast = min(DISK_FAST_S, DISK_POLL_S)
    next_poll, next_walk = time.monotonic() + fast, time.monotonic() + DISK_POLL_S
    stopped = None
    try:
        while process.poll() is None:
            now = time.monotonic()
            if now >= deadline:
                stopped = 'timeout'
            elif watchdog is not None and now >= next_poll:
                walk = now >= next_walk
                stopped = watchdog.poll(process.pid, walk)
                next_poll = time.monotonic() + fast
                if walk:
                    next_walk = time.monotonic() + DISK_POLL_S
            if stopped:
                _kill_group(process)
                break
            time.sleep(0.2)
    except BaseException:
        _kill_group(process, grace=LEFTOVER_GRACE_S)   # a stop of the caller (SIGTERM) takes the group with it
        raise
    process.wait()
    _kill_group(process, grace=LEFTOVER_GRACE_S)   # whatever the process left behind in its group goes with it
    code = 124 if stopped == 'timeout' else process.returncode
    texts = out.text(), err.text()
    for stream in (process.stdin, process.stdout, process.stderr):
        try:
            if stream is not None:
                stream.close()
        except OSError:
            pass
    return code, *texts, stopped


# The reasons the disk watchdog stops a process with (design D18): after one of them the model's work is not checked,
# exported or imported, and the reason stays the run's.
DISK_STOPS = ('disk_cap', 'disk_full')


CGROUP_ROOT = '/sys/fs/cgroup'


def _memory_backed(directory: str) -> int | None:
    """The bytes of files kept in memory (tmpfs, shared memory, memfd) that the cgroup `directory` holds, resident or
    pushed to swap: `shmem` in `memory.stat` plus `memory.swap.current` (which counts swapped anonymous memory too).
    None when they cannot be read."""
    try:
        with open(os.path.join(directory, 'memory.stat')) as fh:
            shmem = next(int(line.split()[1]) for line in fh if line.startswith('shmem '))
        try:
            with open(os.path.join(directory, 'memory.swap.current')) as fh:
                swap = int(fh.read())
        except FileNotFoundError:
            swap = 0
    except (OSError, ValueError, IndexError, StopIteration):
        return None
    return shmem + swap


def own_memory_cgroup() -> str | None:
    """The cgroup (v2) of this process when nothing but this process and its descendants is in it, as in a run's own
    unit (design D18.9): its memory accounting is the run's, every layer and namespace included. None elsewhere (the
    tests, a runner started by hand, a host without cgroup v2)."""
    try:
        with open('/proc/self/cgroup') as fh:
            path = next(line.split('::', 1)[1] for line in fh.read().splitlines() if line.startswith('0::'))
        directory = os.path.join(CGROUP_ROOT, path.strip().lstrip('/'))
        with open(os.path.join(directory, 'cgroup.procs')) as fh:
            members = {int(word) for word in fh.read().split()}
    except (OSError, ValueError, StopIteration):
        return None
    if not members or not members <= set(_process_tree(os.getpid())):
        return None
    return directory if _memory_backed(directory) is not None else None


# How many polls in a row the run's disks must have lost more than the cap and the margin before the run is stopped for
# it (design D18.9, D18.10): one poll may fall between another process's write of a file and its removal.
DISK_UNEXPLAINED_POLLS = 2
# Why the watchdog stopped a process, as its output says it (design D18.9).
DISK_WHY = {
    'walk': 'it wrote more than runs.disk_max_mib, or part of what it wrote could not be measured',
    'floor': 'the disk kept less than runs.disk_min_free_mib free',
    'statfs': 'the free space of its disks could not be read',
    'memory': 'the files it keeps in memory could not be measured',
    'error': 'the watchdog could not measure what it wrote ({error})',
    'entries': ('it made more files and directories than runs.checkout_max_entries plus '
                'runs.import_max_growth_entries allow ({cap}), the deleted ones it keeps open counted'),
    'unexplained_entries': ('its disks have {lost} more entries (files and directories) in use since it started, '
                            '{unexplained} more than the walk counted it made ({made}): with the {start} it started '
                            'with, past the {cap} runs.checkout_max_entries plus runs.import_max_growth_entries allow. '
                            'What no walk can see (a deleted file kept open or in flight) counts against them, and so '
                            'do the files other processes made on the same disks meanwhile'),
    'unexplained': ('its disks lost {lost} MiB since it started, {unexplained} MiB more than the walk measured it '
                    'wrote ({measured} MiB){growth}, past the {budget} MiB runs.disk_max_mib and '
                    'runs.disk_foreign_margin_mib allow together: what no walk can see (a deleted file kept open or in '
                    'flight) counts against them, and so does what other processes wrote to the same disks meanwhile '
                    '(if the unexplained part is theirs, the stop may be false)'),
    # the growth of the run's files in memory, when it counted toward the stop above
    'growth': ', plus {growth} MiB its files in memory grew',
}


class _Found:
    """What one walk saw besides the bytes: how many entries, and the devices its files report (on an overlay, a
    file's device is its layer's, not the directory's)."""

    def __init__(self):
        self.entries, self.devices = 0, set()
        self.over_entries = False   # the walk stopped at the entries cap


class DiskWatchdog:
    """The disk watchdog of `bounded_run` (design D18, D18.9): the reason to stop a process that has written more
    than `runs.disk_max_mib` into its clone and the directories `others` names beyond their size when it was made,
    or after which the disk of any of them keeps less than `runs.disk_min_free_mib` free. `others` is a list of
    directories, or a callable that names them at each poll (a directory made after the watchdog counts from zero).
    Each is walked without following a link and no further than its bound; the files the process and its
    descendants hold open after deleting them count too. What the watchdog cannot measure counts as past the cap.

    The free space of the run's disks bounds what no walk sees (design D18.9, D18.10): what they lost since the
    watchdog was made holds what the walk measures the run wrote and what nobody the walk can name wrote (a deleted
    file in a file table `/proc` does not show, on a device the walk does not know, or living only inside a message
    in flight). That net loss, with the memory-backed growth, past the cap plus `runs.disk_foreign_margin_mib` at
    `DISK_UNEXPLAINED_POLLS` polls in a row stops the process for the cap: seen and unseen together never pass them,
    as far as the net loss can tell. Another process that writes to the same disks past the margin counts against
    the run as well: a residual of use, fail closed; one that frees space on them masks as much (the residual design
    D18.10 accepts, bounded by the floor). The entries in use on those disks bound in the same way the files and
    directories no walk sees, bytes or not (an inode kept open after deletion or in flight), against the entries
    cap; each deleted inode the process tree keeps open counts as an entry of the walk.

    Files in memory count as well. In the run's own unit, what its cgroup holds in memory-backed files (every tmpfs
    of every layer, shared memory, memfd) beyond its size when the watchdog was made is read at every poll, each
    second; elsewhere the private temporary file systems of the sandbox, which the kernel keeps to their size, take
    their whole size off the cap (`sandbox.tmpfs_reserve`). `why` says, in words, why it stopped the process."""

    def __init__(self, clone: str, cfg: dict, others=()):
        runs_cfg = cfg['runs']
        self.clone, self.others = clone, others
        self.entries_cap = runs_cfg['checkout_max_entries'] + runs_cfg['import_max_growth_entries']
        self.floor = runs_cfg['disk_min_free_mib'] * MIB
        self.cap = runs_cfg['disk_max_mib'] * MIB
        self.why = None
        self.free_start = {}    # the free bytes of each disk (by the device of a root) when first seen
        self.entries_used_start = {}   # and its entries (inodes) in use
        try:
            self._disks()
        except OSError:
            pass                # the first poll reads them again, and stops the process if it cannot
        seen, found = set(), _Found()
        self.start = sum(_disk_use(root, None, self.entries_cap, seen, found) or 0 for root in self.roots())
        self.entries_start = found.entries   # what the walk counted at the start
        self.memory = own_memory_cgroup()
        self.memory_start = self.memory_then = _memory_backed(self.memory) if self.memory else 0
        reserve = 0 if self.memory else B.tmpfs_reserve(runs_cfg)
        self.limit = self.start + self.cap - reserve
        # The bound of the net loss rule (design D18.10): `lost + growth > cap - reserve + margin`. `lost`, the net
        # drop of the free space of the run's disks, already holds every byte the run wrote there that the walk sees
        # (a visible byte lowers the free space too), so the rule compares `lost` itself, never `lost` plus what the
        # walk measured: each byte counts once, seen or not. Only the memory-backed growth, which is on no disk of the
        # run, is added to it. `runs.disk_foreign_margin_mib` is room for what other processes write to the same
        # disks meanwhile; the walk still holds what the run is seen to write to the cap alone, so the margin widens
        # only what may stay unseen, by as much. With a margin of 0, seen and unseen share the cap.
        self.margin = runs_cfg.get('disk_foreign_margin_mib', 0) * MIB
        self.loss_limit = self.limit - self.start + self.margin
        self.room = None        # what the run could still write at the last walk
        self.entries_room = None
        self.free_then = {}     # the free bytes of each disk just before that walk
        self.entries_then = {}  # and its entries in use
        self.measured = 0       # what that walk measured the run wrote on disk since the watchdog was made
        self.streak = 0         # polls in a row whose disks lost more than the cap and the margin
        self.entries_streak = 0   # polls in a row whose disks lost more entries than the entries cap leaves

    def roots(self) -> list[str]:
        named = self.others() if callable(self.others) else self.others
        return list(dict.fromkeys([self.clone, *named]))

    def __call__(self, pid: int | None = None) -> str | None:
        return self.poll(pid, True)

    def _disks(self) -> tuple[list[str], dict, dict]:
        """(the roots that exist, the free bytes and the entries in use of each of their disks, keyed by device). A
        root that goes away while it is read is left out; any other error raises."""
        present, free, entries = [], {}, {}
        for root in self.roots():
            try:
                if not os.path.isdir(root):
                    continue
                device = os.stat(root).st_dev
                free[device] = I.free_bytes(root)
                entries[device] = I.used_entries(root)
            except (FileNotFoundError, NotADirectoryError):
                continue
            present.append(root)
            self.free_start.setdefault(device, free[device])
            self.entries_used_start.setdefault(device, entries[device])
        return present, free, entries

    def _stop(self, reason: str, why: str) -> str:
        self.why = why
        return reason

    def poll(self, pid: int | None, walk: bool) -> str | None:
        """The reason to stop the process `pid` (with its descendants), or None. Without `walk`, only the free
        space and entries of the disks are read, and the tree is walked only when they lost more than the run's room
        since the last walk (another process may have written it: the walk tells), or more than the cap and the
        margin since the start. A poll that fails in any other way counts as past the cap."""
        try:
            return self._poll(pid, walk)
        except Exception as exc:
            return self._stop('disk_cap', DISK_WHY['error'].format(error=type(exc).__name__))

    def _poll(self, pid: int | None, walk: bool) -> str | None:
        try:
            present, free, entries = self._disks()
        except OSError:
            return self._stop('disk_cap', DISK_WHY['statfs'])
        if any(value < self.floor for value in free.values()):
            return self._stop('disk_full', DISK_WHY['floor'])
        lost = sum(self.free_start[device] - value for device, value in free.items())
        # The entries rule, like the bytes one (design D18.10): the entries (inodes) the disks put in use since the
        # start hold every file and directory the run made that the walk counts and every one it cannot see (an inode
        # kept open after deletion, or in flight), so the entries counted at the start plus that growth, never plus
        # what the walk counts, are compared with the entries cap. The inodes in use, not the free ones: a file
        # system that sizes its inode table from its free space (XFS) loses free inodes to every byte written. No
        # margin for others: the cap is on the whole count, a million entries by default.
        entries_lost = sum(value - self.entries_used_start[device] for device, value in entries.items())
        entries_over = self.entries_start + entries_lost > self.entries_cap
        memory = 0
        if self.memory:
            memory = _memory_backed(self.memory)
            if memory is None:
                return self._stop('disk_cap', DISK_WHY['memory'])
        growth = max(0, memory - self.memory_start)
        if not walk and self.room is not None:
            # never below 0: space another process freed since the last walk must not hide what the run's files in
            # memory grew meanwhile (the eleventh review); that growth is measured, not inferred
            since = max(0, max((self.free_then.get(device, value) - value for device, value in free.items()),
                               default=0))
            made = max((value - self.entries_then.get(device, value) for device, value in entries.items()),
                       default=0)
            if since + max(0, memory - self.memory_then) <= self.room and made <= self.entries_room \
                    and lost + growth <= self.loss_limit and not entries_over:
                self.streak = self.entries_streak = 0
                return None
        disk, seen, found = 0, set(), _Found()
        for root in present:
            used = _disk_use(root, self.limit - growth - disk, self.entries_cap - found.entries, seen, found)
            if used is None:
                return self._stop('disk_cap', DISK_WHY['entries' if found.over_entries else 'walk'].format(
                    cap=self.entries_cap))
            disk += used
        if pid is not None:
            try:
                devices = {os.stat(root).st_dev for root in present} | found.devices
            except OSError:
                return self._stop('disk_cap', DISK_WHY['walk'])
            held = _held_deleted(pid, devices, seen, found=found)
            if held is None:
                return self._stop('disk_cap', DISK_WHY['walk'])
            disk += held
        if found.entries > self.entries_cap:
            return self._stop('disk_cap', DISK_WHY['entries'].format(cap=self.entries_cap))
        if growth + disk > self.limit:
            return self._stop('disk_cap', DISK_WHY['walk'])
        self.measured = disk - self.start
        self.streak = self.streak + 1 if lost + growth > self.loss_limit else 0
        if self.streak >= DISK_UNEXPLAINED_POLLS:
            return self._stop('disk_cap', DISK_WHY['unexplained'].format(
                lost=lost // MIB, unexplained=(lost - self.measured) // MIB, measured=self.measured // MIB,
                budget=self.loss_limit // MIB,
                growth=DISK_WHY['growth'].format(growth=-(-growth // MIB)) if growth > 0 else ''))
        self.entries_streak = self.entries_streak + 1 if entries_over else 0
        if self.entries_streak >= DISK_UNEXPLAINED_POLLS:
            made = found.entries - self.entries_start
            return self._stop('disk_cap', DISK_WHY['unexplained_entries'].format(
                lost=entries_lost, unexplained=entries_lost - made, made=made, start=self.entries_start,
                cap=self.entries_cap))
        self.room, self.entries_room = self.limit - growth - disk, self.entries_cap - found.entries
        self.free_then, self.entries_then, self.memory_then = free, entries, memory
        return None


def disk_watchdog(clone: str, cfg: dict, others=()) -> DiskWatchdog:
    return DiskWatchdog(clone, cfg, others)


def _process_tree(pid: int) -> list[int]:
    """`pid` and every process descending from it now (a sandbox's own processes stay below its first process: an
    orphan inside it goes to that process, never out of the tree)."""
    children = {}
    for name in os.listdir('/proc'):
        if not name.isdigit():
            continue
        try:
            with open(f'/proc/{name}/stat', 'rb') as fh:
                parent = int(fh.read().rsplit(b')', 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            continue
        children.setdefault(parent, []).append(int(name))
    tree, todo = [], [pid]
    while todo:
        current = todo.pop()
        tree.append(current)
        todo.extend(children.get(current, ()))
    return tree


_PIDFD_GETFD = 438         # the same number in the x86-64 and the generic system call tables
_PIDFD_THREAD = os.O_EXCL  # `pidfd_open` of a thread, not of its thread group (Linux 6.9)
# Descriptor numbers one walk may try through `pidfd_getfd` (a table it cannot list): past them, the cap.
PROBE_BUDGET = 1 << 18
_LIBC = None


class _Budget:
    def __init__(self, left: int):
        self.left = left


def _syscall(number: int, *args) -> int:
    global _LIBC
    if _LIBC is None:
        import ctypes
        _LIBC = ctypes.CDLL(None, use_errno=True)
    result = _LIBC.syscall(number, *args)
    if result < 0:
        import ctypes
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))
    return result


def _table_size(process: int, thread: str) -> int:
    with open(f'/proc/{process}/task/{thread}/status') as fh:
        for line in fh:
            if line.startswith('FDSize:'):
                return int(line.split()[1])
    raise OSError(errno.EIO, 'no FDSize')


def _probed_table(process: int, thread: str, budget: _Budget):
    """The descriptors of a file table that `/proc` will not list, fetched one by one through `pidfd_getfd` (design
    D18.9): a process that is not dumpable (the CLI's own `apply-seccomp`, one that asked for it) has its
    `/proc/<pid>/fd` owned by a root, yet it lives in user namespaces this user owns, so the kernel lets this user
    take a copy of each of its descriptors. Yields the stat of each open descriptor; raises `_Unmeasurable` when the
    kernel refuses or the walk's budget of tries runs out, and returns when the thread is gone."""
    try:
        size = _table_size(process, thread)
        handle = os.pidfd_open(int(thread), 0 if int(thread) == process else _PIDFD_THREAD)
    except (FileNotFoundError, ProcessLookupError):
        return
    except OSError as exc:
        raise _Unmeasurable() from exc
    try:
        if size > budget.left:
            raise _Unmeasurable()
        budget.left -= size
        for number in range(size):
            try:
                copy = _syscall(_PIDFD_GETFD, handle, number, 0)
            except OSError as exc:
                if exc.errno == errno.EBADF:
                    continue
                if exc.errno == errno.ESRCH:
                    return
                raise _Unmeasurable() from exc
            try:
                yield os.fstat(copy)
            finally:
                os.close(copy)
    finally:
        os.close(handle)


def _listed_table(table: str):
    """The stat of each descriptor `/proc` lists in `table`; PermissionError when it will not list them."""
    for descriptor in os.listdir(table):
        try:
            yield os.stat(f'{table}/{descriptor}')
        except FileNotFoundError:
            continue
        except OSError as exc:
            raise _Unmeasurable() from exc


def _mapped_deleted(process: int, devices: set) -> set:
    """The (device, inode) of the deleted files on `devices` that `process` maps: a mapping keeps a file's blocks
    after its last descriptor is closed (design D18.9)."""
    found = set()
    numbers = {(os.major(device), os.minor(device)): device for device in devices}
    with open(f'/proc/{process}/maps') as fh:
        for line in fh:
            fields = line.split(None, 5)
            if len(fields) < 6 or not fields[5].rstrip('\n').endswith(' (deleted)'):
                continue
            major, minor = (int(part, 16) for part in fields[3].split(':'))
            if (major, minor) in numbers and fields[4] != '0':
                found.add((numbers[(major, minor)], int(fields[4])))
    return found


def _held_deleted(pid: int, devices: set, seen: set, budget: int = PROBE_BUDGET, found: _Found | None = None) \
        -> int | None:
    """The blocks of the regular files on `devices` that `pid` or a descendant (any of their threads, which may
    hold a file table of their own) keeps open after deleting them, each once per `seen`; None when the walk cannot
    tell (design D18.9): a file table neither `/proc` lists nor `pidfd_getfd` reads, a map it cannot read, or a
    deleted file on those disks that a process still maps but no descriptor holds, whose size nothing shows. Each
    deleted inode on those disks it keeps open, of any type and with or without blocks, adds one to `found.entries`
    when `found` is given (design D18.10: an empty file still holds an inode)."""
    total, tries, tree = 0, _Budget(budget), _process_tree(pid)
    try:
        for process in tree:
            try:
                threads = os.listdir(f'/proc/{process}/task')
            except FileNotFoundError:
                continue
            for thread in threads:
                table = f'/proc/{process}/task/{thread}/fd'
                try:
                    listed = list(_listed_table(table))
                except FileNotFoundError:
                    continue
                except PermissionError:
                    listed = list(_probed_table(process, thread, tries))
                for info in listed:
                    if info.st_nlink or info.st_dev not in devices or (info.st_dev, info.st_ino) in seen:
                        continue
                    seen.add((info.st_dev, info.st_ino))
                    if found is not None:
                        found.entries += 1
                    if stat.S_ISREG(info.st_mode):
                        total += info.st_blocks * 512
        for process in tree:
            try:
                mapped = _mapped_deleted(process, devices)
            except (FileNotFoundError, ProcessLookupError):
                continue
            if mapped - seen:
                return None
    except (_Unmeasurable, OSError):
        return None
    return total


def resource_limits(file_cap: int | None, memory_cap: int | None = None):
    """A `preexec_fn`: no file the process tree writes larger than `file_cap` bytes (`RLIMIT_FSIZE`) and, when given,
    no process of it with an address space past `memory_cap` bytes (`RLIMIT_AS`), each clamped to the process's current
    hard limit. None when there is nothing to set."""
    if not file_cap and not memory_cap:
        return None

    def apply():
        if file_cap:
            B.cap_rlimit(resource.RLIMIT_FSIZE, file_cap)
        if memory_cap:
            B.cap_rlimit(resource.RLIMIT_AS, memory_cap)
    return apply


# The deepest directory the disk walk descends to: each level holds one open descriptor (design D18).
WALK_MAX_DEPTH = 256
_DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
_PATH_FLAGS = os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
# What the walk skips: an entry that went away, or was replaced by something that is not a directory, while it was
# measured. Every other error means the walk cannot measure the tree, and the tree counts as past the cap (design
# D18.9): an unreadable directory never counts as empty.
_GONE = (errno.ENOENT, errno.ENOTDIR, errno.ELOOP)
# The bits the walk needs on a directory of the run: its owner may list it and reach its entries.
_WALK_BITS = stat.S_IRUSR | stat.S_IXUSR


class _Unmeasurable(Exception):
    """The walk met something it cannot measure."""


def _open_walked(name: str, dir_fd: int | None) -> tuple[int, tuple[int, int] | None] | None:
    """(descriptor to list `name`, what to put back when done) or None when it is gone or not a directory. `name` is
    opened relative to `dir_fd` without following a link. A directory of the run whose owner bits deny listing or
    reaching its entries (a run that hides what it wrote with `chmod 000`, design D18.9) is opened all the same: its
    mode is widened through a descriptor of that very directory, never by its path, and the walk puts it back when it
    leaves it. What still cannot be opened raises `_Unmeasurable`."""
    try:
        handle = os.open(name, _PATH_FLAGS, dir_fd=dir_fd)
    except OSError as exc:
        if exc.errno in _GONE:
            return None
        raise _Unmeasurable(exc) from exc
    restore = None
    try:
        info = os.stat(handle)
        mode = stat.S_IMODE(info.st_mode)
        if info.st_uid == os.getuid() and mode & _WALK_BITS != _WALK_BITS:
            os.chmod(f'/proc/self/fd/{handle}', mode | _WALK_BITS)
            restore = (handle, mode)
        # the descriptor names the inode it was opened on: reopening it through /proc resolves no path again
        fd = os.open(f'/proc/self/fd/{handle}', os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    except OSError as exc:
        _put_back(restore)
        if restore is None:
            os.close(handle)
        raise _Unmeasurable(exc) from exc
    if restore is None:
        os.close(handle)
    return fd, restore


def _put_back(restore: tuple[int, int] | None) -> None:
    """Give a directory the walk widened its mode back, and close the descriptor that names it."""
    if restore is None:
        return
    handle, mode = restore
    try:
        os.chmod(f'/proc/self/fd/{handle}', mode)
    except OSError:
        pass
    finally:
        os.close(handle)


def _disk_use(root: str, limit: int | None, entries_cap: int, seen: set | None = None,
              found: _Found | None = None) -> int | None:
    """The bytes the files and directories under `root` occupy (their allocated blocks, so a sparse file counts what
    it holds), or None past `limit`, `entries_cap` entries or `WALK_MAX_DEPTH` levels, or when part of the tree cannot
    be measured (design D18.9). A file with several links counts once per `seen` (shared by the roots of one
    measure). The walk cannot be led out of the tree by a run that swaps a directory for a link while it is measured:
    each directory is opened relative to its parent's descriptor without following a link (`O_NOFOLLOW`,
    `O_DIRECTORY`) and listed and measured through that descriptor. A directory that can no longer be opened (gone,
    or replaced by something else) is skipped; a link is measured as the link it is; a root that is not a directory
    measures 0. `found`, when given, gathers the entries walked and the devices the regular files report."""
    seen = set() if seen is None else seen
    total = entries = 0
    frames = []   # (descriptor of an open directory, names of its subdirectories still to walk, mode to put back)
    try:
        opened = _open_walked(root, None)
        if opened is None:
            return 0
        while True:
            if opened is not None:
                fd, restore = opened
                opened = None
                names = []
                frames.append((fd, names, restore))
                if len(frames) > WALK_MAX_DEPTH:
                    return None
                total += os.stat(fd).st_blocks * 512
                with os.scandir(fd) as listing:
                    for entry in listing:
                        entries += 1
                        try:
                            info = entry.stat(follow_symlinks=False)
                        except OSError as exc:
                            if exc.errno in _GONE:
                                continue
                            raise _Unmeasurable(exc) from exc
                        if stat.S_ISDIR(info.st_mode):
                            names.append(entry.name)
                        elif info.st_nlink < 2 or (info.st_dev, info.st_ino) not in seen:
                            if info.st_nlink > 1:
                                seen.add((info.st_dev, info.st_ino))
                            total += info.st_blocks * 512
                        if found is not None and stat.S_ISREG(info.st_mode):
                            found.devices.add(info.st_dev)
                        if entries > entries_cap:
                            if found is not None:
                                found.over_entries = True
                            return None
                        if limit is not None and total > limit:
                            return None
            if not frames:
                if found is not None:
                    found.entries += entries
                return total
            parent, names, _restore = frames[-1]
            if not names:
                frames.pop()
                os.close(parent)
                _put_back(_restore)
                continue
            opened = _open_walked(names.pop(), parent)
    except (_Unmeasurable, OSError):
        return None
    finally:
        if opened is not None:
            os.close(opened[0])
            _put_back(opened[1])
        for parent, _names, restore in reversed(frames):
            os.close(parent)
            _put_back(restore)


# What the output of a check says when the runner stopped it.
CHECK_STOP_NOTES = {
    'timeout': 'runner: the check was stopped at its time limit',
    'disk_cap': 'runner: the check was stopped: it wrote more than runs.disk_max_mib',
    'disk_full': 'runner: the check was stopped: the disk kept less than runs.disk_min_free_mib free',
}


def run_check(run_id: str, data: dict, cfg: dict, work: str) -> tuple[int, str]:
    """(exit status, output) of the run's check, run in the sandbox of the run (design D12) in the run's private
    clone `work` (design D15.9). A check that cannot be sandboxed is not run and fails. It is bounded like the model
    (design D18): its time, its output, no file past `runs.disk_max_mib`, no process past `runs.check_memory_max_mib`
    of address space, and the disk watchdog over the clone and its own temporary directory."""
    try:
        temporary = B.run_temporary(B.check_temporary_prefix(run_id))
    except (ValueError, OSError) as exc:
        return 126, f'runner: the check was not run: it cannot be sandboxed ({exc})\n'
    try:
        try:
            token = R.token_file(cfg)
            settings = B.settings(cfg, work, temporary, extra_deny=[os.path.realpath(token)] if token else [])
            argv = G.check_command(settings, work, temporary, data['check'],
                                   tmpfs_size=B.tmpfs_bytes(cfg['runs']))
        except (ValueError, G.GuardError, OSError) as exc:
            return 126, f'runner: the check was not run: it cannot be sandboxed ({exc})\n'
        runs_cfg = cfg['runs']
        watchdog = disk_watchdog(work, cfg, [temporary])
        try:
            code, out, err, stopped = bounded_run(
                check_command(run_id, data['check'], argv), runs_cfg['check_timeout_min'] * 60, cwd=temporary,
                watchdog=watchdog,
                preexec_fn=resource_limits(runs_cfg['disk_max_mib'] * MIB, runs_cfg['check_memory_max_mib'] * MIB))
        except OSError as exc:
            return 127, f'runner: cannot execute the check: {exc}\n'
        note = CHECK_STOP_NOTES.get(stopped)
        if stopped in DISK_STOPS and watchdog.why:
            note = f'runner: the check was stopped: {watchdog.why}'
        if stopped and not code:
            code = 125   # stopped, never a pass
        return code, out + err + (f'\n{note}\n' if note else '')
    finally:
        B.remove_tree(temporary)   # whatever modes the check left (design D18.9)


def _kill_group(process: subprocess.Popen, grace: float = KILL_GRACE_S) -> None:
    """Stop the launcher's whole process group (the CLI and what it started), TERM first, then KILL."""
    for sig, wait in ((signal.SIGTERM, grace), (signal.SIGKILL, 0)):
        try:
            os.killpg(process.pid, sig)
        except (ProcessLookupError, PermissionError):
            return
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            process.poll()   # a stopped leader not yet reaped would keep its group alive to `killpg` until the grace ends
            try:
                os.killpg(process.pid, 0)
            except (ProcessLookupError, PermissionError):
                return
            time.sleep(0.1)


def remove_cli_temporaries(run_id: str) -> None:
    """Remove what the launcher of the run left in its temporary directory once the model's process group is gone
    (design D18.9): its own removal may have been cut short by a stop or a kill, or defeated by the modes or the
    depth the model left. One still held by a living process, or one that cannot be removed now, is left to the
    queue's sweep: it never stops the run from recording its end (review nine, major B)."""
    try:
        paths = B.cli_temporaries(run_id)
    except Exception:
        return
    for path in paths:
        try:
            B.sweep_temporary(path)
        except Exception:
            continue


def terminated(signum, _frame):
    """The runner's SIGTERM handler: leave through SystemExit, so that the `finally` of each phase removes its
    temporary directory and `bounded_run` stops the process group it started (review nine, minor A)."""
    raise SystemExit(128 + signum)


def run_model(launcher: list[str], cwd: str, prompt: str, timeout: float, env: dict | None = None,
              watchdog=None, file_cap: int | None = None) -> tuple[int, str, str, str | None]:
    """(exit status, stdout, stderr, why it was stopped) of the launcher, started in a process group of its own so
    that a timeout or the disk watchdog stops the CLI and everything it started, not only the launcher. Its output is
    bounded (`bounded_run`) and no file it writes may be larger than `file_cap` bytes."""
    return bounded_run(launcher, timeout, cwd=cwd, env=env, stdin_text=prompt, watchdog=watchdog,
                       preexec_fn=resource_limits(file_cap))


def latch_seconds(cfg: dict) -> float:
    return cfg['runs']['credit_retry_min'] * 60


def credit_latch_open(now: float, cfg: dict, provider: str | None = None) -> bool:
    """Whether the fresh stored state already holds a `credit_refused` latch of the provider that served the run,
    whatever its `until`: that outage is counted. Missing, stale or unreadable state reads as not open, so a refusal
    is counted rather than guessed away. In a chain the caller asks for the last provider that refused."""
    stored = S.fresh_raw(now, cfg['state_max_age_s'])
    latch = S.latch_of(stored, provider or C.current_name(cfg)) if stored is not None else None
    return latch is not None and latch.get('reason') == 'credit_refused'


def record_end(refused: bool, reason, now: float, cfg: dict | None = None, provider: str | None = None) -> str | None:
    """Let the state learn from how a run ended, without reviving stale state or its active flag. `cfg` is the
    config for the provider that served the run (`config.for_provider`), `provider` names it when `cfg` does not.
    Returns the notice kind the ending calls for, or None: 'credit-out' when a refusal sets the latch, 'unavailable'
    when a provider without a health URL is latched by its failed runs, 'credit-back' when a run answers again after
    a credit latch and 'provider-up' (a log line only) after any other latch. In a chain of several providers the
    first two are told only when the last usable provider has just gone, and the last two only when the work was
    waiting for them; a provider that goes out while another serves is a log line, 'provider-latched'."""
    cfg = cfg or C.load()
    name = provider or C.current_name(cfg)
    notice = None
    with S.locked():
        stored = S.fresh_raw(now, cfg['state_max_age_s'])
        if stored is None:
            return None
        before = chain.waiting(chain.states(cfg, stored, now))
        previous = S.latch_of(stored, name)
        streak = S.streak_of(stored, name)
        wait = {'since': now, 'until': now + latch_seconds(cfg)}
        if refused:
            # The latch is set at once and lasts the whole interval from this refusal.
            S.set_latch(stored, name, dict(wait, reason='credit_refused',
                                           since=previous['since'] if previous else now))
            S.set_streak(stored, name, 0)
            notice = None if previous else 'credit-out'
        elif reason in PROVIDER_ERROR_REASONS:
            streak += 1
            S.set_streak(stored, name, streak)
            # A provider with a health URL is judged by the tick's probe; one without it is known by its runs only.
            if not cfg['provider']['health_url'].strip() and streak >= cfg['runs']['fail_streak']:
                S.set_latch(stored, name, dict(wait, reason='failed_runs'))
                notice = None if previous else 'unavailable'
        else:
            S.set_streak(stored, name, 0)
            if previous is not None:
                notice = 'credit-back' if previous.get('reason') == 'credit_refused' else 'provider-up'
                S.set_latch(stored, name, None)
        if C.explicit(cfg):
            after = chain.waiting(chain.states(cfg, stored, now))
            if notice in ('credit-out', 'unavailable'):
                notice = notice if after and not before else 'provider-latched'
            elif notice == 'credit-back':
                notice = notice if before and not after else 'provider-up'
        S.write(stored, now)
        S.sync_flag(stored, now)
    return notice


def execute(run_id: str, cfg: dict, now: float, clock=None) -> dict:
    """Run the model in a private clone of its branch, export and check what it left, import its verified commits
    into a quarantine ref, and atomically record the end (design D9, D15, D17). The only writes to the developer's
    repository are the run's verified objects and that one new ref."""
    data = runs.load(run_id)
    if data.get('status') not in ('pending', 'running'):
        return data
    clock = clock or paths.now
    base = runs.run_dir(run_id)
    data.update(status='running', started_at=data.get('started_at') or now, runner_pid=os.getpid(), reason=None)
    runs.write_json(runs.metadata_path(run_id), data)
    attempts = data.get('attempts') if isinstance(data.get('attempts'), int) else 0
    with open(os.path.join(base, 'brief.md')) as fh:
        brief_text = fh.read()
    model_output = ''
    provider_error = ''
    model_exit = 1
    reason = None
    redact = R.redact   # the provider may echo the credential in an error: no run file keeps it
    base_cfg = cfg   # the whole chain; `cfg` below is the config as seen for the provider of the attempt
    refused_by = list(data.get('refused_by') or [])   # the providers that refused this run for lack of credit
    rejected_by = list(data.get('rejected_by') or [])   # the providers that rejected its credential
    # The ones this execution does not go (back) to: those that refused or rejected it, the same run goes on to the
    # next; and, from the start, those whose rejection of this run still stands.
    tried = chain.still_rejected(rejected_by)
    rejected = tried[:]
    unserved = False   # the run ends because of rejected credentials: no provider served it
    cut = False   # an attempt of this execution was cut by a refusal for credit
    no_provider = None   # (outcome, reason, text) when no provider can serve the run at all
    opencode_served = False   # the last attempt was served by the opencode engine: its `usage` is recorded (OE16)
    name = None
    while True:
        chosen = chain.pick(base_cfg, S.read(now, base_cfg['state_max_age_s']), now, run_id, exclude=tried)
        if chosen is None:
            # Nothing can serve it: it ends blocked for the credential, or goes back to the queue (design D4).
            no_provider = no_provider_ending(base_cfg, S.read(now, base_cfg['state_max_age_s']), now, rejected)
            model_exit, reason = 127, no_provider[1]
            opencode_served = False
            model_output = redact(no_provider[2], cfg)
            stdout_text, structured = '', None
            record, prepare_error = None, None
            check_exit, check_output = 126, 'runner: the check was not run\n'
            found = {'imported': False, 'head_after': None, 'quarantine_ref': None, 'new_commits': [],
                     'authorship': [], 'error': None, 'review_paths': [], 'clone_removed': True}
            break
        name = chosen['name']
        cfg = C.for_provider(base_cfg, name)
        prompt = PREAMBLE + (RETRY_LINE if attempts or cut else '') + brief_text
        data['provider'] = name
        runs.write_json(runs.metadata_path(run_id), data)
        model_output = ''
        provider_error = ''
        model_exit = 1
        reason = None
        launcher = launcher_command(chosen['provider'], name, data.get('tier'), C.explicit(base_cfg))
        opencode_served = C.engine_of(chosen['provider']) == 'opencode'
        stdout_text = ''
        structured = None
        try:
            I.forget(run_id)   # what an earlier attempt recorded never stands for this one's clone (the twelfth review)
            record = I.prepare(run_id, data, cfg)
            prepare_error = None
        except I.IsolationError as exc:
            record, prepare_error = None, str(exc)[:300]
        check_exit, check_output = 126, 'runner: the check was not run\n'
        if prepare_error:
            # Without its own repository the model does not start: it never works in the developer's.
            model_exit, reason = 127, 'isolation'
            model_output = redact(f'runner: {prepare_error}\n', cfg)
            found = {'imported': False, 'head_after': None, 'quarantine_ref': None, 'new_commits': [],
                     'authorship': [], 'error': None, 'review_paths': [], 'clone_removed': True}
        else:
            data['head_before'] = record['base']
            runs.write_json(runs.metadata_path(run_id), data)
            try:
                watchdog = disk_watchdog(record['clone'], cfg, lambda: B.cli_temporaries(run_id))
                # The launcher checks by this id that it starts in the run's own clone (design D15.8).
                model_exit, stdout_text, stderr_text, stopped = run_model(
                    launcher, record['clone'], prompt, timeout_seconds(cfg),
                    env=dict(os.environ, FALLBACK_MODE_RUN_ID=run_id), watchdog=watchdog,
                    file_cap=cfg['runs']['disk_max_mib'] * MIB)
                timed_out = stopped == 'timeout'
                if stopped in DISK_STOPS:
                    reason = stopped
                provider_error = redact(stderr_text, cfg)
                structured = cli_result(stdout_text)
                stdout_text = redact(model_text(stdout_text, structured), cfg)
                model_output = stdout_text + ('\n' if stdout_text and not stdout_text.endswith('\n') else '') \
                    + provider_error
                if timed_out:
                    reason = 'timeout'
                    model_output += '\nrunner: model timeout\n'
                elif reason in DISK_STOPS and watchdog.why:
                    model_output += f'\nrunner: the model was stopped ({reason}): {watchdog.why}\n'
            except OSError as exc:
                model_exit = 127
                reason = 'launcher_error'
                model_output = redact(f'runner: cannot execute the launcher: {exc}\n', cfg)
            remove_cli_temporaries(run_id)
            checked = {}

            def check(rec):
                checked['result'] = run_check(run_id, data, cfg, rec['clone'])
            try:
                if reason in DISK_STOPS:
                    # What a run stopped for disk left is neither checked nor exported: its clone is only removed.
                    check_output = f'runner: the check was not run: the model was stopped ({reason})\n'
                    found = I.settle(run_id, cfg=cfg, export_work=False)
                else:
                    found = I.settle(run_id, between=check, cfg=cfg)
            except Exception as exc:   # the run records its end whatever its cleanup met (review nine, major B)
                found = I.unsettled(run_id, exc)
            if 'result' in checked:
                check_exit, check_output = checked['result']
                check_output = redact(check_output, cfg)
        now = max(now, clock())
        if reason is None and not credit_refused(structured, cfg) and not found['new_commits'] \
                and not found['authorship'] and not found['error'] \
                and not (result_line(stdout_text) or '').startswith('blocked') \
                and credential_failure(model_exit, structured, model_output):
            # The provider rejected the credential and nothing was produced: the same run goes on to the next one of
            # the chain, without counting an attempt and without a retry latch.
            if not C.explicit(base_cfg):
                break
            tried.append(name)
            rejected.append(name)
            if name not in rejected_by:
                rejected_by.append(name)
            if chain.pick(base_cfg, S.read(now, base_cfg['state_max_age_s']), now, run_id, exclude=tried) is None:
                unserved = True
                break
            record_end(False, 'credential', now, cfg)   # drops an expired latch; a rejection is nothing to announce
            record_credential(run_id, 'credential', model_exit, now, data.get('episode') or 0, name,
                              chain.rejection_names(base_cfg))
            continue
        if not (credit_refused(structured, cfg) and reason not in DISK_STOPS and not prepare_error):
            break
        # Refused for lack of credit: this provider is latched at once and the same run goes on to the next one of
        # the chain, without waiting and without counting an attempt; with none left it waits as it always did.
        tried.append(name)
        if name not in refused_by:   # listed once, in order of its first refusal, however many executions it refused
            refused_by.append(name)
        if chain.pick(base_cfg, S.read(now, base_cfg['state_max_age_s']), now, run_id, exclude=tried) is None:
            break
        notice = record_end(True, reason, now, cfg)
        if notice in ('credit-out', 'unavailable'):
            N.announce(notice, now, data.get('episode') or 0)
        cut = True
    # The result line is read from what the model wrote; a refusal for credit only from the CLI's structured
    # result, never from that text (design D17.5).
    line = result_line(stdout_text)
    refused = credit_refused(structured, cfg) and reason not in DISK_STOPS
    if no_provider:
        outcome = no_provider[0]
    elif unserved:
        # Blocked when no provider is usable; queued again while one is only out of credit or not answering.
        outcome, reason, text = no_provider_ending(base_cfg, S.read(now, base_cfg['state_max_age_s']), now, rejected)
        model_output += ('' if model_output.endswith('\n') else '\n') + text
    elif prepare_error:
        outcome = 'failed'
    elif reason in DISK_STOPS:
        # The first reason stays: nothing that runs after the stop replaces it (design D18).
        outcome = 'failed'
    elif found['authorship']:
        outcome, reason = 'failed', 'authorship'
    elif found['error']:
        outcome, reason = 'failed', 'import'
    elif refused:
        # The work waits: a credit outage counts once, only when no credit latch is open yet (design D6).
        if not credit_latch_open(now, cfg, name):
            attempts += 1
        exhausted = attempts >= cfg['runs']['max_attempts']
        outcome, reason = ('failed' if exhausted else 'pending'), 'credit_refused'
    elif reason == 'timeout':
        outcome = 'failed'
    elif line and line.startswith('blocked'):
        # The model's own explanation is its text: kept apart, never in the reason a signal carries (design D16.3).
        outcome, reason = 'blocked', 'blocked'
    elif model_exit == 0 and line == 'done' and check_exit == 0:
        outcome, reason = 'done', None
    elif model_exit != 0 and not found['new_commits'] and credential_failure(model_exit, structured, model_output):
        # Nothing was produced and the CLI could not sign in: waiting or retrying changes nothing (design D16.3).
        outcome, reason = 'blocked', 'credential'
    else:
        outcome = 'failed'
        if reason is None:
            # A model that exited with an error and left no commits failed on its own: the check of an empty tree
            # says nothing about it, so it never names the run's ending.
            if model_exit and not found['new_commits']:
                reason = 'model_failed'
            else:
                reason = 'check_failed' if check_exit else 'model_failed' if model_exit else 'missing_result'
    # Nothing is published here: the supervisor reviews the quarantine ref, then publishes it (design D17.1).
    model_error = first_line(model_output) if outcome in ('failed', 'blocked') and model_exit else ''
    served = None if unserved or outcome == 'pending' else name
    blocked_why = None
    if line and line.startswith('blocked'):
        blocked_why = ' '.join(line[len('blocked'):].split())[:200] or None

    with open(os.path.join(base, 'output.log'), 'w') as fh:
        fh.write(model_output)
        if check_output:
            fh.write('\n--- check ---\n' + check_output)
        for text in I.describe(found):
            fh.write('\n' + redact(text, cfg) + '\n')
    os.chmod(os.path.join(base, 'output.log'), 0o600)

    result = {'id': run_id, 'outcome': outcome, 'reason': reason, 'model_exit': model_exit,
              'result_line': 'RESULT: ' + line if line else None, 'branch': data['branch'],
              'head_before': data['head_before'], 'head_after': found['head_after'],
              'new_commits': found['new_commits'], 'imported': found['imported'], 'import_error': found['error'],
              'clone_removed': found['clone_removed'], 'blocked_why': blocked_why, 'model_error': model_error or None,
              'check_exit': check_exit, 'output': check_output[-2000:], 'model_output': model_output[-2000:],
              'started_at': data['started_at'], 'ended_at': now, 'authorship': found['authorship'],
              'provider': served, 'refused_by': refused_by, 'rejected_by': rejected_by,
              **runs.import_fields(found)}
    if opencode_served:
        # What the engine counted over the whole attempt, or null when it gave no figure. A Claude run has no such key.
        result['usage'] = usage = structured.get('usage') if isinstance(structured, dict) \
            and isinstance(structured.get('usage'), dict) else None
        data['usage'] = usage
    else:
        data.pop('usage', None)   # an earlier attempt of the run on the opencode engine does not stand for this one
    data.update(status=outcome, outcome=outcome, reason=reason, attempts=attempts, model_error=model_error or None,
                ended_at=now if outcome != 'pending' else None, runner_pid=None,
                provider=served, refused_by=refused_by, rejected_by=rejected_by)
    runs.write_json(runs.metadata_path(run_id), data)
    result_path = os.path.join(base, 'result.json')
    if outcome == 'pending':
        # A queued run has no result: `run wait` must not read the refusal of an earlier attempt as its ending.
        try:
            os.unlink(result_path)
        except FileNotFoundError:
            pass
    else:
        runs.write_json(result_path, result)
    if no_provider:
        return result   # no provider served it: nothing to learn about any provider's health or credential
    notice = record_end(refused, 'credential' if unserved else reason, now, cfg)
    if unserved:
        notice = None
    episode = data.get('episode') or 0
    if notice in ('credit-out', 'unavailable', 'credit-back'):
        N.announce(notice, now, episode)
        if notice == 'credit-back':
            N.over(N.DOWN)
    elif notice == 'provider-up':
        S.log_flip(now, 'provider-up', episode, 'the provider answers again')
        N.over(N.CREDIT, N.DOWN)
    elif notice == 'provider-latched':
        S.log_flip(now, 'provider-latched', episode, f'{name}: the chain goes on without it')
    record_credential(run_id, 'credential' if unserved else reason, model_exit, now, episode,
                      name if C.explicit(base_cfg) else None, chain.rejection_names(base_cfg))
    return result


def no_provider_ending(cfg: dict, stored: dict, now: float, rejected=()) -> tuple[str, str, str]:
    """(outcome, reason, text) of a run no provider of the chain can serve: `blocked` for the credential when only
    configuration and credentials stand in the way (the owner has to act), else back to the queue to wait for a
    provider that is out of credit or not answering. `rejected` names those that rejected this run's credential.
    The text names each provider and why, never a credential."""
    entries = chain.mark_rejected(chain.states(cfg, stored, now), rejected)
    lines = [f'  {entry["name"]}: {chain.describe(entry, _stamp)}' + (f' ({entry["why"]})' if entry['why'] else '')
             for entry in entries]
    text = 'runner: no reserve provider can serve this run:\n' + '\n'.join(lines) + '\n'
    if chain.credential_blocked(entries):
        return 'blocked', 'credential', text
    return 'pending', 'provider_unavailable', text


def _stamp(epoch_s) -> str:
    from .cli import stamp
    return stamp(epoch_s)


def record_credential(run_id: str, reason, model_exit: int, now: float, episode, provider=None, names=None) -> None:
    """A run that ended for want of an accepted credential is kept in the status (and told to the owner once per
    episode) until a run signs in: a CLI that exited cleanly reached the provider with the credential. `names` are the
    providers of an explicit chain: a stored rejection of one that left it neither counts for the notice nor stays."""
    try:
        if reason == 'credential':
            if S.mark_credential(run_id, now, episode, provider, names):
                N.announce('credential-rejected', now, episode)
        elif model_exit == 0 and S.clear_credential(provider):
            S.log_flip(now, 'credential-accepted', episode, f'run {run_id} signed in')
            if not S.rejections(S.credential_rejected(names)):
                N.over(N.CREDENTIAL)
    except OSError:
        pass   # the run's own end is already recorded; the status then says nothing new
