#!/usr/bin/env python3
"""The queue policy of heavy-job as pure functions, and a simulator that replays a workload through them.

heavy-job's cpu queue used to be strict head-of-line: only the oldest waiter looked at the slots, so a job that could not
start (a weight-2 job with one slot free, a job held back by the memory rule) kept everybody behind it waiting. This
module holds the decisions that replace that rule, with no process, no file and no clock, so the live queue
(`wait_for_turn`) and the simulator use the very same code:

  - `settings(raw)`: the configuration keys of the change, with their defaults and fallbacks;
  - `reserved(t, now, s)`: a ticket nobody may pass (it waited `reserve_after_min`, or it carries the developer's priority);
  - `may_enter_partly(t, now, s)`: may a first waiter end up entering with fewer slots than its weight?
  - `passable(a, w, now, s, can_start, pool_size)`: may the later ticket `w` go ahead of the earlier ticket `a`?
  - `may_probe(w, ahead, now, s, can_start, pool_size)`: may `w` look at the slots, given every ticket ahead of it?
  - `defer_full_pool(head, behind, now, s, can_start, pool_size, ahead)`: must a full-pool head that could start let a
    long-waiting job go first?
  - `simulate(trace, policy, s, cpu_slots)`: a discrete-event replay under the `old` or the `new` policy.

Units: a ticket's `ts` and every `now` are seconds on one clock (the live code converts its nanosecond stamps); the
`*_min`, `*_h` and `*_s` settings keep the units of their names, and the `*_s` properties of `Settings` give seconds.

`can_start(ticket)` is a callback of the caller: it applies the ticket's own rules (its weight against the free slots,
the memory, I/O and disk admission with its weight and its working directory, its declared memory need) and says whether the ticket could start
right now. The policy never evaluates those rules itself.

Only the cpu pool passes: the light pool and the short lane keep their FIFO.

Compatibility rule (design heavy-job-io-admission D10): the installer writes `lib/` before the scripts, so an old script
may briefly meet new modules. A name this module exports is removed or renamed only one release after the scripts
stopped using it; new names are additive.
"""
import heapq
import itertools
import math
from dataclasses import dataclass, field

CPU = 'cpu'
LIGHT = 'light'
SHORT = 'short'
# kinds that never take the short lane (design D2)
SHORT_EXCLUDED_KINDS = frozenset({'ml', 'emulator', 'render', 'e2e'})
# how often a running job of two or more slots looks at its pool's queue to decide on its demotion (heavy-job DEMOTE_POLL_S)
DEMOTE_POLL_S = 30.0

# key -> (default, kind): 'num' accepts fractions, 'int' only whole numbers; every value is a finite number >= 0
DEFAULTS = {
    'short_slots': (1, 'int'),
    'short_max_s': (300, 'num'),
    'short_ban_h': (24, 'num'),
    'pass_after_min': (10, 'num'),
    'reserve_after_min': (45, 'num'),
    'reserved_partial_after_min': (10, 'num'),
    'full_pool_hold_max_min': (30, 'num'),
    'need_memory_max_wait_min': (30, 'num'),
    'keep_turn_window_min': (60, 'num'),
    'keep_turn_max_restores': (3, 'int'),
    'history_max_lines': (20000, 'int'),
    'report_journal_timeout_s': (20, 'num'),
}


@dataclass
class Settings:
    short_slots: int = 1
    short_max_s: float = 300
    short_ban_h: float = 24
    pass_after_min: float = 10
    reserve_after_min: float = 45
    reserved_partial_after_min: float = 10
    full_pool_hold_max_min: float = 30
    need_memory_max_wait_min: float = 30
    keep_turn_window_min: float = 60
    keep_turn_max_restores: int = 3
    history_max_lines: int = 20000
    report_journal_timeout_s: float = 20
    warnings: list = field(default_factory=list, compare=False)

    @property
    def pass_after_s(self):
        return self.pass_after_min * 60.0

    @property
    def reserve_after_s(self):
        return self.reserve_after_min * 60.0

    @property
    def reserved_partial_after_s(self):
        return self.reserved_partial_after_min * 60.0

    @property
    def full_pool_hold_max_s(self):
        return self.full_pool_hold_max_min * 60.0

    @property
    def need_memory_max_wait_s(self):
        return self.need_memory_max_wait_min * 60.0

    @property
    def keep_turn_window_s(self):
        return self.keep_turn_window_min * 60.0

    @property
    def short_ban_s(self):
        return self.short_ban_h * 3600.0


def _valid(value, kind):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    if not math.isfinite(value) or value < 0:
        return False
    return kind == 'num' or float(value).is_integer()


def settings(raw):
    """The settings of the `heavy-job` config piece (`raw`, a dict; anything else counts as empty). A missing key takes
    its default silently; a wrong type, a negative or non-finite number, a fraction where a whole number is needed, or
    `reserve_after_min` not above `pass_after_min` falls back to the default and adds one line to `warnings` (the caller
    prints each once). Fractions are accepted wherever the key is a duration, so tests can use seconds."""
    raw = raw if isinstance(raw, dict) else {}
    values, warnings = {}, []
    for key, (default, kind) in DEFAULTS.items():
        if key not in raw:
            values[key] = default
        elif _valid(raw[key], kind):
            values[key] = int(raw[key]) if kind == 'int' else raw[key]
        else:
            values[key] = default
            warnings.append(f'config heavy-job.{key}={raw[key]!r} is not valid; using {default!r}')
    if values['reserve_after_min'] <= values['pass_after_min']:
        warnings.append(f'config heavy-job.reserve_after_min={values["reserve_after_min"]!r} must be above '
                        f'pass_after_min={values["pass_after_min"]!r}; using {DEFAULTS["pass_after_min"][0]!r} and '
                        f'{DEFAULTS["reserve_after_min"][0]!r}')
        values['pass_after_min'] = DEFAULTS['pass_after_min'][0]
        values['reserve_after_min'] = DEFAULTS['reserve_after_min'][0]
    return Settings(warnings=warnings, **values)


@dataclass(frozen=True)
class Ticket:
    """A waiter of a queue. `ts` is its arrival stamp in seconds (the restored one for a kept turn); `priority` is the
    developer's order; `need` the declared memory need in percent of the RAM (or None); `repo` the repository key;
    `short` whether it asked for the short lane; `cwd` the working directory of its job (the live admission checks the free
    disk of the waiter's own filesystem with it; the policy and the simulator ignore it)."""
    ts: float
    weight: int
    pool: str = CPU
    priority: bool = False
    need: float = None
    repo: str = ''
    short: bool = False
    cwd: str = ''


def waited(t, now):
    return max(0.0, now - t.ts)


def reserved(t, now, s):
    """True for a ticket nobody may pass: the developer's priority, or one that has waited `reserve_after_min`."""
    if t.priority:
        return True
    return s.reserve_after_s > 0 and waited(t, now) >= s.reserve_after_s


def may_enter_partly(t, now, s):
    """May the first waiter `t` enter with the slots there are, once it has seen some of them free, but fewer than its weight,
    for `reserved_partial_after_min`? Only a reserved one: nobody passes it, so what it does not use stays empty."""
    return s.reserved_partial_after_s > 0 and t.pool == CPU and t.weight >= 2 and reserved(t, now, s)


def passable(a, w, now, s, can_start, pool_size=None):
    """May the later ticket `w` go ahead of the earlier ticket `a`? Only in the cpu pool, only when `pass_after_min` is on
    and `w` has waited that long, never past a reserved ticket, and only when `a` cannot start now (its weight, its
    admission or its need; `can_start` says yes for one that waits only for a pause) or is a full-pool job (its weight is the whole pool: `pool_size`, when the caller knows it)."""
    if s.pass_after_s <= 0 or a.pool != CPU or w.pool != CPU:
        return False
    if waited(w, now) < s.pass_after_s or reserved(a, now, s):
        return False
    if pool_size is not None and a.weight >= pool_size:
        return True
    return not can_start(a)


def may_probe(w, ahead, now, s, can_start, pool_size=None):
    """May `w` look at the slots? When every ticket ahead of it (in turn order: paused projects and priority already
    applied by the caller) is passable for it; the head has nobody ahead. Among tickets that can start the order is kept,
    because a ticket that can start and is not a full-pool job is not passable."""
    return all(passable(a, w, now, s, can_start, pool_size) for a in ahead)


def defer_full_pool(head, behind, now, s, can_start, pool_size=None, ahead=()):
    """Must a full-pool `head` that could start now let somebody go first? True when it fills the whole pool, it can
    start, it is not reserved, and some ticket of `behind` (turn order) can start and may probe past `head` (and past
    `ahead`, the tickets in front of `head`, if any, and the tickets between). The caller then keeps `head` from claiming
    and lets that ticket start; `head` enters when it is reserved or nobody qualifies."""
    if pool_size is None or head.weight < pool_size or not can_start(head):
        return False
    for i, w in enumerate(behind):
        if can_start(w) and may_probe(w, [*ahead, head, *behind[:i]], now, s, can_start, pool_size):
            return True
    return False


# ---- the simulator ---------------------------------------------------------------------------------------------------

@dataclass
class JobResult:
    index: int            # position in the trace given to `simulate`
    kind: str
    weight: int
    project: str
    lane: str             # 'cpu' or 'short': where it actually ran
    arrival: float
    start: float
    end: float
    overstay: bool = False    # stopped at `short_max_s` in the short lane
    demoted: bool = False     # a job that gave back all slots but one, or a job that entered with fewer than its weight

    @property
    def wait(self):
        return self.start - self.arrival

    @property
    def run(self):
        return self.end - self.start


def non_ml_median_wait(results):
    """Median wait in seconds of the jobs whose kind is not `ml` (the cpu and short pools), or None without any."""
    waits = sorted(r.wait for r in results if r.kind != 'ml')
    if not waits:
        return None
    mid = len(waits) // 2
    return waits[mid] if len(waits) % 2 else (waits[mid - 1] + waits[mid]) / 2


class _Job:
    __slots__ = ('index', 'arrival', 'run', 'weight', 'kind', 'short', 'project', 'key', 'ticket', 'lane', 'start',
                 'end', 'held', 'overstay', 'demoted', 'running', 'partly_since')

    def __init__(self, index, item, cpu_slots):
        self.index = index
        self.arrival = float(item['arrival'])
        self.run = float(item['run'])
        self.weight = max(1, min(int(item.get('weight') or 1), cpu_slots))
        self.kind = item.get('kind') or 'test'
        self.short = bool(item.get('short'))
        self.project = item.get('project') or 'p'
        self.key = item.get('key') or f'{self.project}:{self.kind}:{index}'
        self.ticket = Ticket(ts=self.arrival, weight=self.weight, pool=CPU, repo=self.project, short=self.short)
        self.lane = CPU
        self.start = self.end = self.partly_since = None
        self.held = 0
        self.overstay = self.demoted = self.running = False


def simulate(trace, policy, s, cpu_slots=2):
    """Replay `trace` (a list of dicts: `arrival` and `run` in seconds, and optionally `weight`, `kind`, `short`, `project`,
    `key`, `pool`; light-pool records are not simulated) and return one `JobResult` per simulated record, in trace order.

    `policy` is `'old'` (strict head-of-line on `cpu_slots` slots, no short lane, no limit, no demotion) or `'new'` (the
    settings `s`: bounded pass-by with reservation, the short lane with its limit, ban and one slot per repository, and
    the demotion of a job that holds two or more slots while somebody waits for one, the entry of a reserved first one with
    fewer slots than its weight). It uses the functions of this module for
    every decision. Memory and pressure admission are not simulated: `can_start` is only «the weight fits the free
    slots». `short_max_s` 0 means no limit."""
    if policy not in ('old', 'new'):
        raise ValueError(f"policy must be 'old' or 'new', not {policy!r}")
    new = policy == 'new'
    jobs = [_Job(i, item, cpu_slots) for i, item in enumerate(trace) if (item.get('pool') or CPU) != LIGHT]
    events, seq = [], itertools.count()
    state = {'free': cpu_slots}
    cpu_queue, short_queue, short_running, banned = [], [], {}, {}

    def push(when, kind, job=None):
        heapq.heappush(events, (when, next(seq), kind, job))

    for job in jobs:
        push(job.arrival, 'arrive', job)
    now = 0.0

    def start(job, lane):
        job.lane, job.start, job.running = lane, now, True
        if lane == SHORT:
            limit = s.short_max_s
            if limit > 0 and job.run > limit:
                job.overstay = True
                job.end = now + limit
            else:
                job.end = now + job.run
            short_running[job.index] = job.project
        else:
            job.end = now + job.run
            job.held = min(job.weight, state['free'])
            job.demoted = job.held < job.weight
            state['free'] -= job.held
            if new and job.held >= 2 and s.full_pool_hold_max_s > 0:
                push(now + s.full_pool_hold_max_s, 'demote', job)
        push(job.end, 'end', job)

    def can_start(ticket):
        return ticket.weight <= state['free']

    def enters_partly(job):
        if state['free'] < 1 or not may_enter_partly(job.ticket, now, s):
            job.partly_since = None
        elif job.partly_since is None:
            job.partly_since = now
            push(now + s.reserved_partial_after_s, 'wake')
        return job.partly_since is not None and now >= job.partly_since + s.reserved_partial_after_s

    def dispatch_cpu():
        progress = True
        while progress:
            progress = False
            tickets = [j.ticket for j in cpu_queue]
            for i, job in enumerate(cpu_queue):
                if not new and i > 0:
                    break
                ahead = tickets[:i]
                if new and not may_probe(job.ticket, ahead, now, s, can_start, cpu_slots):
                    continue
                if not can_start(job.ticket) and not (new and i == 0 and enters_partly(job)):
                    if new:
                        continue
                    break
                if new and defer_full_pool(job.ticket, tickets[i + 1:], now, s, can_start, cpu_slots, ahead):
                    continue
                cpu_queue.pop(i)
                start(job, CPU)
                progress = True
                break

    def dispatch_short():
        progress = True
        while progress:
            progress = False
            for i, job in enumerate(short_queue):
                if len(short_running) >= s.short_slots:
                    return
                if job.project in short_running.values():
                    continue
                short_queue.pop(i)
                start(job, SHORT)
                progress = True
                break

    while events:
        now = events[0][0]
        while events and events[0][0] == now:
            _when, _n, kind, job = heapq.heappop(events)
            if kind == 'arrive':
                lane_ok = (new and job.short and s.short_slots > 0 and job.weight == 1
                           and job.kind not in SHORT_EXCLUDED_KINDS and banned.get(job.key, -1.0) <= now)
                if lane_ok:
                    short_queue.append(job)
                else:
                    cpu_queue.append(job)
                    if new:      # the moments at which this ticket changes what it may do
                        for after in (s.pass_after_s, s.reserve_after_s):
                            if after > 0:
                                push(now + after, 'wake')
            elif kind == 'end':
                job.running = False
                if job.lane == SHORT:
                    short_running.pop(job.index, None)
                    if job.overstay:
                        banned[job.key] = now + s.short_ban_s
                else:
                    state['free'] += job.held
                    job.held = 0
            elif kind == 'demote' and job.running and job.held >= 2:
                if any(waiting.weight > state['free'] for waiting in cpu_queue):
                    state['free'] += job.held - 1
                    job.held, job.demoted = 1, True
                else:
                    push(now + DEMOTE_POLL_S, 'demote', job)
        dispatch_short()
        dispatch_cpu()
    if cpu_queue or short_queue:
        raise RuntimeError('the simulation ended with jobs still waiting')
    return [JobResult(j.index, j.kind, j.weight, j.project, j.lane, j.arrival, j.start, j.end, j.overstay, j.demoted)
            for j in jobs]
