#!/usr/bin/env python3
"""How many jobs at once end the work first? (`heavy-job`, change places-from-memory, task 5.1.) The same jobs, asked for at once, with 3, 4 and 6
places, beside work of normal priority. Two batches: `mix`, jobs as the ones measured on a machine of 12 threads, and `worst`, where each is calm at
first and then as busy as the busiest one measured, half of them through a container.

What each job and each piece of work beside uses is scaled by the threads of this machine / 12, so the places are literally 3, 4 and 6. A job is a fixed amount of
processor work, so it lasts longer when the threads do not reach. The places are a plain first-come queue: the other rules of `heavy-job` would hide their
number. Priorities are the ones of the real thing: a cgroup of weight 20 and nice 10 for a job; one of weight 100 for what it does in a container, and for each
session. Where the cgroups have no weight, each process gets the nice value that gives it its part of that weight, which the kernel shares out the same way. It fills every core on purpose and makes cgroups, so it refuses to run outside a Claude Code cloud session, but for `--tiny`: a try of a few
seconds, with little work and no cgroups, that measures nothing.

Exit 0 when 6 places pass: in both batches the last job and the median one end at most 1.05 times later than with the best of 3 and 4, and in `worst` the work beside
goes at most 1.25 times slower than with 3. 1 when they do not. 2 when the run is void: priorities that do nothing, or places that were not in use.

Usage: python3 scripts/cloud/places-load.py [--tiny]
"""
import json
import math
import multiprocessing as mp
import os
import random
import statistics
import sys
import time

TOP = '/sys/fs/cgroup'
OURS = os.path.join(TOP, 'places-load')
SCALE_THREADS = 12
JOB_WEIGHT, NORMAL_WEIGHT = 20, 100
END_MARGIN, BESIDE_MARGIN = 1.05, 1.25
NICE_STEP = 1.25            # each nice level has this much less of a shared core than the one before
BURST_S = 0.02
# (how many, threads on a machine of 12, in a container)
MIX = ((8, 0.25, False), (1, 1.25, False), (5, 3.5, False), (10, 1.3, True))
WORST = ((12, 4.0, False), (12, 4.0, True))
BESIDE = (('session-1', 2.5), ('session-2', 2.5), ('session-3', 2.5), ('containers', 2.0))


class Void(Exception):
    """The run says nothing."""


# ---- cgroups ---------------------------------------------------------------------------------------------------------

def write(path, text):
    """Never makes the file: where there are no cgroups, an ordinary one would take the weight and do nothing."""
    with open(path, 'r+') as out:
        out.write(str(text))


def enable_cpu(directory):
    """Let the cgroups inside `directory` have a weight. One that holds processes itself cannot, but for the real root: they go
    to a cgroup of their own first."""
    control = os.path.join(directory, 'cgroup.subtree_control')
    try:
        write(control, '+cpu')
    except OSError:
        rest = os.path.join(directory, 'places-load-rest')
        os.makedirs(rest, exist_ok=True)
        with open(os.path.join(directory, 'cgroup.procs')) as handle:
            pids = handle.read().split()
        for pid in pids:
            try:
                write(os.path.join(rest, 'cgroup.procs'), pid)
            except OSError:         # it ended, or it belongs to the kernel
                pass
        write(control, '+cpu')


def prepare():
    """'cgroup' when the cgroups have weights that work here, 'nice' when it has to be done without them."""
    try:
        enable_cpu(TOP)
        os.makedirs(OURS, exist_ok=True)
        enable_cpu(OURS)
        group('try', NORMAL_WEIGHT)
        if weights_work('cgroup'):
            return 'cgroup'
    except OSError as error:
        print(f'places-load: no cgroup weights here: {error}', flush=True)
    if not weights_work('nice'):
        raise Void('neither the cgroup weights nor the nice values do anything here')
    return 'nice'


def group(name, weight):
    path = os.path.join(OURS, name)
    os.makedirs(path, exist_ok=True)
    write(os.path.join(path, 'cpu.weight'), weight)
    return path


def place(how, name, weight, nice, processes=1):
    """(cgroup or None, nice value) of each of the `processes` of a group of `weight`."""
    if how == 'cgroup':
        return group(name, weight), nice
    if how == 'nice':
        return None, round(math.log(NORMAL_WEIGHT * processes / weight, NICE_STEP))
    return None, nice


def enter(path, nice):
    if path:
        write(os.path.join(path, 'cgroup.procs'), os.getpid())
    os.setpriority(os.PRIO_PROCESS, 0, nice)


def hog(path, nice, core, seconds, name, out):
    enter(path, nice)
    os.sched_setaffinity(0, {core})
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        pass
    out.put((name, time.process_time()))


def weights_work(how):
    """Two processes on one core: the one of weight 100 has to get clearly more."""
    out, core = mp.Queue(), min(os.sched_getaffinity(0))
    procs = [mp.Process(target=hog, args=(*place(how, name, weight, 0), core, 3, name, out)) for name, weight in (('low', JOB_WEIGHT), ('high', NORMAL_WEIGHT))]
    for p in procs:
        p.start()
    used = dict(out.get(timeout=60) for _ in procs)
    for p in procs:
        p.join()
    ratio = used['high'] / max(used['low'], 0.001)
    print(f'places-load: weights {JOB_WEIGHT} and {NORMAL_WEIGHT} by {how} on one core share it 1 to {ratio:.1f}', flush=True)
    return ratio >= 3


# ---- work ------------------------------------------------------------------------------------------------------------

def work(path, nice, duty, seconds, stop=None, done=None):
    """One process that is busy `duty` of its time, until it has used `seconds` of processor or `stop` is set."""
    enter(path, nice)
    used, pause = 0.0, BURST_S * (1 - duty) / duty
    while used < seconds and not (stop is not None and stop.is_set()):
        end = time.process_time() + BURST_S
        while time.process_time() < end:
            pass
        used += BURST_S
        if done is not None:
            with done.get_lock():
                done.value += BURST_S
        if pause > 0:
            time.sleep(pause)


def spread(threads):
    """[the share of its time each process is busy] for work that uses `threads` in all."""
    whole = int(threads)
    left = threads - whole
    return [1.0] * whole + ([left] if left > 0.01 else [])


def start(path, nice, threads, seconds, **kwargs):
    procs = [mp.Process(target=work, args=(path, nice, duty, seconds * duty), kwargs=kwargs) for duty in spread(threads)]
    for p in procs:
        p.start()
    return procs


def job(name, threads, container, calm, seconds, asked, ends, how):
    began = time.monotonic()
    time.sleep(calm)
    where = place(how, name, NORMAL_WEIGHT if container else JOB_WEIGHT, 0 if container else 10, len(spread(threads)))
    for p in start(*where, threads, seconds):
        p.join()
    ends.put((began - asked, time.monotonic() - asked))


def batch(kinds, count, calm, seconds, scale, how):
    jobs = [(threads * scale, container) for many, threads, container in kinds for _ in range(many)]
    random.Random(1).shuffle(jobs)
    stop, ends = mp.Event(), mp.Queue()
    beside, done = [], []
    for name, threads in BESIDE:
        done.append(mp.Value('d', 0.0))
        beside += start(*place(how, name, NORMAL_WEIGHT, 0, len(spread(threads * scale))), threads * scale, float('inf'), stop=stop, done=done[-1])
    time.sleep(0.5)
    asked, before = time.monotonic(), sum(d.value for d in done)
    procs, told = [], []
    while len(told) < len(jobs):
        while len(procs) < len(jobs) and len(procs) - len(told) < count:
            i, (threads, container) = len(procs), jobs[len(procs)]
            procs.append(mp.Process(target=job, args=(f'job-{i}', threads, container, calm, seconds, asked, ends, how)))
            procs[-1].start()
        told.append(ends.get(timeout=1200))
    took, after = time.monotonic() - asked, sum(d.value for d in done)
    stop.set()
    for p in procs + beside:
        p.join(timeout=60)
    at_once = max(sum(1 for a, b in told if a <= t < b) for t, _ in told)
    if at_once < count:
        raise Void(f'{at_once} jobs at once with {count} places')
    finish = sorted(b for _, b in told)
    return {'places': count, 'last_s': finish[-1], 'median_s': statistics.median(finish), 'mean_s': statistics.mean(finish),
            'beside_threads': (after - before) / took / scale}


def compare(runs):
    """{'last', 'median'}: how much later than with the best of the others; {'beside'}: how much slower than with the fewest."""
    mean = {c: {k: statistics.mean(r[k] for r in rs) for k in rs[0] if k != 'places'} for c, rs in runs.items()}
    most, fewest = max(mean), min(mean)
    return mean, {'last': mean[most]['last_s'] / min(m['last_s'] for c, m in mean.items() if c != most),
                  'median': mean[most]['median_s'] / min(m['median_s'] for c, m in mean.items() if c != most),
                  'beside': mean[fewest]['beside_threads'] / mean[most]['beside_threads']}


def main(argv):
    tiny = argv == ['--tiny']
    if argv and not tiny:
        print(__doc__, file=sys.stderr)
        return 2
    if not tiny and os.environ.get('CLAUDE_CODE_REMOTE') != 'true':
        print('places-load: it fills every core on purpose, so it runs in a cloud session only: cloud-tests request --suite places-load', file=sys.stderr)
        return 2
    threads = len(os.sched_getaffinity(0))
    scale = 0.05 if tiny else threads / SCALE_THREADS
    passed = True
    try:
        how = None if tiny else prepare()
        for name, kinds, calm, seconds in (('mix', MIX, 0.0, 6.0), ('worst', WORST, 2.0, 4.0)):
            if tiny:
                kinds, calm, seconds = [(3, t, c) for _, t, c in kinds], calm / 40, seconds / 40
            runs = {3: [], 4: [], 6: []}
            for count in (3, 6) if tiny else (3, 4, 6, 6, 4, 3):
                runs[count].append(batch(kinds, count, calm, seconds, scale, how))
                print(f'places-load {name}:', json.dumps({k: round(v, 2) for k, v in runs[count][-1].items()}), flush=True)
            mean, ratio = compare({c: rs for c, rs in runs.items() if rs})
            good = ratio['last'] <= END_MARGIN and ratio['median'] <= END_MARGIN and (name != 'worst' or ratio['beside'] <= BESIDE_MARGIN)
            passed = passed and good
            for count, m in sorted(mean.items()):
                print(f'places-load {name}: {count} places: last {m["last_s"]:.1f} s, median {m["median_s"]:.1f} s, mean {m["mean_s"]:.1f} s, '
                      f'beside {m["beside_threads"]:.2f} of {sum(t for _, t in BESIDE):g} threads of {SCALE_THREADS}')
            print(f'places-load {name}: most places against the best of the others: last {ratio["last"]:.2f}, median {ratio["median"]:.2f} (limit {END_MARGIN}); beside '
                  f'against the fewest {ratio["beside"]:.2f} (limit {BESIDE_MARGIN}{"" if name == "worst" else ", only told"}): {"PASS" if good else "FAIL"}', flush=True)
    except Void as error:
        print(f'places-load: VOID: {error}')
        return 2
    print(f'places-load: {threads} threads: {"PASS" if passed else "FAIL"}')
    return 0 if tiny or passed else 1


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
