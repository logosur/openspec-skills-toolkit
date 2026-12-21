#!/usr/bin/env python3
"""Measures the start stall of `opencode run` (fallback-opencode-engine, task 0.6, fact F16). For a cloud runner only.

Never run it on a developer's machine: the load phase keeps every core busy on purpose, and a stalled opencode grows to
over a gigabyte before it is killed. Run it where a stall costs nothing:

    python3 scripts/cloud/opencode-stall-probe.py --opencode "$(command -v opencode)"            # quiet, then loaded
    python3 scripts/cloud/opencode-stall-probe.py --opencode ... --network none                    # also with no route out

Each start is one `opencode run --pure --format json` against a local stand-in provider that answers one short text,
with a made-up key and a private HOME and XDG tree, so nothing of the machine's own configuration is read. A start
"stalls" when no output line arrives within --first-event seconds; its process group is then killed with SIGKILL
(opencode ignores SIGTERM while stalled). The probe is bounded: --starts per phase (20), --first-event (20 s), --max-phase
(240 s) and --max-total (600 s). Every process it starts is in its own process group and is killed at the end, also on
Ctrl-C. It reads nothing outside its own temporary directory, prints no key, and ends with one JSON summary per phase.

Phases: `quiet` (nothing else running), `load` (one CPU burner per core), and with --network none each of them again
inside `bwrap --unshare-net` (needs bubblewrap), which is how the fallback runner's own sandbox looks to opencode.
Exit 0 when the quiet phase stalled at most once in twenty starts, 1 when it stalled more, 3 when a phase measured no
start at all, 2 for wrong usage or a
missing binary. The result is a measurement: the change stops (task 0.6) when the quiet phase fails.
"""
import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CHILDREN = []  # process-group leaders started by this probe


def kill_group(pgid):
    try:
        os.killpg(pgid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def kill_all(*_):
    for pgid in CHILDREN:
        kill_group(pgid)


def sse(handler, obj):
    handler.wfile.write(('data: %s\n\n' % json.dumps(obj)).encode())
    handler.wfile.flush()


class Handler(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    requests = 0

    def log_message(self, *args):
        pass

    def do_POST(self):
        self.rfile.read(int(self.headers.get('Content-Length') or 0))
        type(self).requests += 1
        self.send_response(200)
        self.send_header('Content-Type', 'text/event-stream')
        self.send_header('Connection', 'close')
        self.end_headers()
        base = {'id': 'chatcmpl-probe', 'object': 'chat.completion.chunk', 'created': 1, 'model': 'm1'}
        sse(self, dict(base, choices=[{'index': 0, 'delta': {'role': 'assistant', 'content': ''}, 'finish_reason': None}]))
        sse(self, dict(base, choices=[{'index': 0, 'delta': {'content': 'ok'}, 'finish_reason': None}]))
        sse(self, dict(base, choices=[{'index': 0, 'delta': {}, 'finish_reason': 'stop'}]))
        sse(self, dict(base, choices=[], usage={'prompt_tokens': 10, 'completion_tokens': 1, 'total_tokens': 11}))
        self.wfile.write(b'data: [DONE]\n\n')
        self.wfile.flush()
        self.close_connection = True


def one_start(opencode, work, first_event_s, run_s):
    """Worker: one start inside this process tree. Prints one JSON object. Runs inside the optional network sandbox."""
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    dirs = {name: os.path.join(work, name) for name in ('home', 'config', 'data', 'cache', 'state', 'repo')}
    for path in dirs.values():
        os.makedirs(path, exist_ok=True)
    conf = os.path.join(work, 'opencode.json')
    with open(conf, 'w') as fh:
        json.dump({
            '$schema': 'https://opencode.ai/config.json', 'enabled_providers': ['stand'], 'model': 'stand/m1',
            'small_model': 'stand/m1', 'share': 'disabled', 'autoupdate': False, 'snapshot': False,
            'permission': {'*': 'deny'},
            'provider': {'stand': {'npm': '@ai-sdk/openai-compatible', 'name': 'stand',
                                   'options': {'baseURL': 'http://127.0.0.1:%d/v1' % port, 'apiKey': '{env:PROBE_KEY}'},
                                   'models': {'m1': {'name': 'm1', 'tool_call': True,
                                                     'limit': {'context': 32000, 'output': 4096}}}}}}, fh)
    env = {'PATH': '/usr/bin:/bin', 'HOME': dirs['home'], 'XDG_CONFIG_HOME': dirs['config'],
           'XDG_DATA_HOME': dirs['data'], 'XDG_CACHE_HOME': dirs['cache'], 'XDG_STATE_HOME': dirs['state'],
           'OPENCODE_CONFIG': conf, 'OPENCODE_DISABLE_PROJECT_CONFIG': '1', 'OPENCODE_DISABLE_AUTOUPDATE': '1',
           'OPENCODE_DISABLE_MODELS_FETCH': '1',
           # The launcher turns the watcher off too: without inotify instances left it hangs every start.
           'OPENCODE_EXPERIMENTAL_DISABLE_FILEWATCHER': '1', 'PROBE_KEY': 'sk-madeup-0000'}
    t0 = time.monotonic()
    proc = subprocess.Popen([opencode, 'run', '--pure', '--format', 'json', '--title', 'probe', '--dir', dirs['repo'],
                             'Say ok.'], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, start_new_session=True)
    first = [None]
    lines = [0]

    def reader():
        for _ in proc.stdout:
            lines[0] += 1
            if first[0] is None:
                first[0] = time.monotonic() - t0

    threading.Thread(target=reader, daemon=True).start()
    deadline = t0 + run_s
    while proc.poll() is None and time.monotonic() < deadline:
        if first[0] is None and time.monotonic() - t0 > first_event_s:
            break
        time.sleep(0.05)
    ended = proc.poll() is not None
    exit_code = proc.returncode
    stalled = first[0] is None
    rss_mb = None
    if not ended:
        try:
            with open('/proc/%d/status' % proc.pid) as fh:
                for line in fh:
                    if line.startswith('VmRSS:'):
                        rss_mb = int(line.split()[1]) // 1024
        except OSError:
            pass
        kill_group(proc.pid)
        proc.wait()
    else:
        kill_group(proc.pid)
    print(json.dumps({'stalled': stalled, 'first_event_s': first[0], 'lines': lines[0], 'exit': exit_code,
                      'requests': Handler.requests, 'secs': round(time.monotonic() - t0, 2),
                      'rss_mb_when_killed': rss_mb, 'survived_to_kill': not ended}), flush=True)


def burners(count):
    procs = []
    for _ in range(count):
        proc = subprocess.Popen([sys.executable, '-c', 'while True: pass'], stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        CHILDREN.append(proc.pid)
        procs.append(proc)
    return procs


def stop(procs):
    for proc in procs:
        kill_group(proc.pid)
        proc.wait()


def install_root(path):
    """The directory to bind for a binary: the folder holding the `node_modules` its resolved path is in, else the
    resolved file itself."""
    real = os.path.realpath(path)
    parts = real.split(os.sep)
    if 'node_modules' in parts:
        return os.sep.join(parts[:parts.index('node_modules')]) or os.sep
    return real


def phase(name, args, network_none, loaded, deadline_total):
    cpu = os.cpu_count() or 1
    procs = burners(cpu) if loaded else []
    results = []
    start = time.monotonic()
    try:
        for index in range(args.starts):
            if time.monotonic() - start > args.max_phase or time.monotonic() > deadline_total:
                break
            work = tempfile.mkdtemp(prefix='oc-stall-')
            cmd = [sys.executable, os.path.abspath(__file__), '--worker', '--opencode', args.opencode, '--work', work,
                   '--first-event', str(args.first_event), '--run-s', str(args.run_s)]
            if network_none:
                # `--tmpfs /tmp` hides a binary that lives under /tmp (an npm prefix), and a `.bin` link points into
                # the package: bind the resolved binary's install root back, read-only, at its own path
                root = install_root(args.opencode)
                cmd = ['bwrap', '--unshare-net', '--die-with-parent', '--ro-bind', '/', '/', '--dev', '/dev',
                       '--proc', '/proc', '--bind', work, work, '--tmpfs', '/tmp',
                       '--ro-bind', root, root] + cmd
            proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    text=True, start_new_session=True)
            CHILDREN.append(proc.pid)
            try:
                out, err = proc.communicate(timeout=args.run_s + 30)
            except subprocess.TimeoutExpired:
                kill_group(proc.pid)
                out, err = proc.communicate()
            kill_group(proc.pid)
            shutil.rmtree(work, ignore_errors=True)
            try:
                results.append(json.loads(out.strip().splitlines()[-1]))
            except (ValueError, IndexError):
                results.append({'stalled': None, 'error': (err or 'no output').strip()[-200:]})
            print('%s start %d: %s' % (name, index + 1, json.dumps(results[-1])), flush=True)
    finally:
        stop(procs)
    done = [r for r in results if r.get('stalled') is not None]
    firsts = [r['first_event_s'] for r in done if r.get('first_event_s') is not None]
    summary = {'phase': name, 'network': 'none' if network_none else 'open', 'cpu_load': loaded, 'cores': cpu,
               'starts': len(results), 'measured': len(done), 'stalls': sum(1 for r in done if r['stalled']),
               'unmeasured': len(results) - len(done), 'longest_first_event_s': max(firsts) if firsts else None,
               'median_first_event_s': sorted(firsts)[len(firsts) // 2] if firsts else None,
               'planned': args.starts, 'cut_short': len(results) < args.starts}
    print('SUMMARY ' + json.dumps(summary), flush=True)
    return summary


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--opencode', required=True, help='path of the opencode binary')
    ap.add_argument('--starts', type=int, default=20)
    ap.add_argument('--first-event', type=float, default=20.0, help='seconds without output that count as a stall')
    ap.add_argument('--run-s', type=float, default=60.0, help='hard limit of one start, seconds')
    ap.add_argument('--max-phase', type=float, default=240.0)
    ap.add_argument('--max-total', type=float, default=600.0)
    ap.add_argument('--network', choices=['open', 'none', 'both'], default='open')
    ap.add_argument('--worker', action='store_true', help=argparse.SUPPRESS)
    ap.add_argument('--work', help=argparse.SUPPRESS)
    args = ap.parse_args()
    args.opencode = os.path.realpath(args.opencode)
    if not os.access(args.opencode, os.X_OK) or not os.path.isfile(args.opencode):
        print('opencode-stall-probe: %s is not an executable file' % args.opencode, file=sys.stderr)
        return 2
    if args.worker:
        one_start(args.opencode, args.work, args.first_event, args.run_s)
        return 0
    if args.network != 'open' and not shutil.which('bwrap'):
        print('opencode-stall-probe: --network none needs bubblewrap', file=sys.stderr)
        return 2
    signal.signal(signal.SIGTERM, lambda *a: (kill_all(), sys.exit(130)))
    signal.signal(signal.SIGINT, lambda *a: (kill_all(), sys.exit(130)))
    deadline = time.monotonic() + args.max_total
    summaries = []
    try:
        for network_none in ([False] if args.network == 'open' else [True] if args.network == 'none' else [False, True]):
            for name, loaded in (('quiet', False), ('load', True)):
                summaries.append(phase(name, args, network_none, loaded, deadline))
    finally:
        kill_all()
    quiet = [s for s in summaries if s['phase'] == 'quiet']
    bad = [s for s in quiet if s['stalls'] > max(1, s['measured'] // 20)]
    unmeasured = [s['phase'] + '/' + s['network'] for s in summaries if s['measured'] == 0]
    print('RESULT ' + json.dumps({'quiet_phases_over_one_in_twenty': len(bad), 'phases': len(summaries),
                                  'phases_without_a_measured_start': unmeasured}))
    if unmeasured:
        print('opencode-stall-probe: no start was measured in %s: nothing was learned' % ', '.join(unmeasured),
              file=sys.stderr)
        return 3
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
