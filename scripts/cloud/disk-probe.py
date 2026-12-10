#!/usr/bin/env python3
"""Measures, where it runs, what the fallback runner's disk watchdog (design D18.9) relies on to count a file a run
deletes but keeps open, then runs the watchdog's own tests. Not a gate: it prints facts and the tests' outcome.

One `disk-probe <key>: <value>` line per fact (no environment variable, no host name):
  - the kernel: `uname` without the node name, /proc/version and the first lines of dmesg when readable; who runs
    the probe (uid, effective capabilities, uid map) and whether it can list the file table of a child that made
    itself non-dumpable;
  - the file system type, mount and device of the temporary directory, of a clone made like the tests' and of the
    checkout, and the statfs magic of each;
  - for a file opened in the clone, deleted and written: the device and blocks `fstat` gives against the clone's
    `st_dev` and a linked file's, what `stat` of its /proc link gives, its `mnt_id` (fdinfo) against the clone's, and
    `statvfs` of the clone before and after the write;
  - for a child that holds such a file in its main thread and another in a second thread that unshared its file table
    (`unshare(CLONE_FILES)`): which /proc tables list each descriptor, whether `kcmp` tells the tables apart, and whether
    `pidfd_open` and `pidfd_getfd` work;
  - what the watchdog's own count (`_held_deleted`) and one poll give for that child, entry by entry.
Then `python3 -m unittest -v scripts.toolkit.tests.pieces.test_fallback_mode.RunDiskBoundTests` and every probe line
again at the end (a cloud runner keeps only the last 120 lines of the log). Exit status: the tests' (0 with
--no-tests).

Usage: python3 scripts/cloud/disk-probe.py [--root DIR] [--no-tests]
  --root DIR   make the clone under DIR instead of a new temporary directory (a local overlay mount, for instance)
"""
import argparse
import ctypes
import errno
import os
import platform
import select
import shutil
import signal
import stat
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
LIB = os.path.join(REPO, 'global', 'scripts', 'lib')
MIB = 1 << 20
LINES = []
LIBC = ctypes.CDLL(None, use_errno=True)
KCMP, KCMP_FILES, PIDFD_GETFD = 272, 2, 438   # the generic and x86-64 system call numbers agree on these
OVERLAY_KEYS = ('xino', 'redirect_dir', 'metacopy', 'index', 'uuid', 'userxattr')

CHILD = r'''
import os, threading, time
main = os.open("held-main.bin", os.O_CREAT | os.O_RDWR)
os.unlink("held-main.bin")
os.write(main, b"\1" * (1024 * 1024))
def hold():
    os.unshare(os.CLONE_FILES)
    fd = os.open("held-thread.bin", os.O_CREAT | os.O_RDWR)
    os.unlink("held-thread.bin")
    os.write(fd, b"\1" * (3 * 1024 * 1024))
    print("READY", os.getpid(), threading.get_native_id(), main, fd, flush=True)
    time.sleep(120)
threading.Thread(target=hold, daemon=True).start()
time.sleep(120)
'''


def say(key, value):
    text = f'disk-probe {key}: {value}'
    LINES.append(text)
    print(text, flush=True)


def dev(number):
    return f'{os.major(number)}:{os.minor(number)}'


def err(exc):
    return errno.errorcode.get(getattr(exc, 'errno', None) or 0, type(exc).__name__)


def mount_of(path):
    """(mount id, major:minor, mount point, fs type, some options) of the mount that holds `path`, from mountinfo."""
    real, best = os.path.realpath(path), None
    with open('/proc/self/mountinfo') as fh:
        for line in fh:
            left, right = line.rstrip('\n').split(' - ', 1)
            fields = left.split()
            point = fields[4].replace('\\040', ' ')
            if real == point or real.startswith(point.rstrip('/') + '/'):
                if best is None or len(point) >= len(best[2]):
                    fstype, _source, options = (right.split(' ', 2) + ['', ''])[:3]
                    kept = [o for o in options.split(',') if o.split('=', 1)[0] in OVERLAY_KEYS]
                    best = (fields[0], fields[2], point, fstype, ','.join(kept) or '-')
    return best


def magic(path=None, fd=None):
    """The statfs `f_type` of a path or a descriptor, in hex."""
    buf = ctypes.create_string_buffer(512)
    result = LIBC.fstatfs(fd, buf) if fd is not None else LIBC.statfs(os.fsencode(path), buf)
    if result != 0:
        return f'error {errno.errorcode.get(ctypes.get_errno(), "?")}'
    return hex(ctypes.c_long.from_buffer(buf).value & 0xffffffff)


def mnt_id(fdinfo):
    try:
        with open(fdinfo) as fh:
            return next((line.split()[1] for line in fh if line.startswith('mnt_id:')), 'absent')
    except OSError as exc:
        return f'error {err(exc)}'


def syscall(number, *args):
    result = LIBC.syscall(number, *args)
    if result < 0:
        raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()))
    return result


def kernel():
    say('uname', ' '.join(platform.uname()[i] for i in (0, 2, 3, 4)))
    try:
        with open('/proc/version') as fh:
            say('proc version', fh.read().strip()[:200])
    except OSError as exc:
        say('proc version', f'error {err(exc)}')
    try:
        out = subprocess.run(['dmesg'], capture_output=True, text=True, timeout=10)
        head = [line for line in out.stdout.splitlines() if line.strip()][:3]
        say('dmesg', ' | '.join(head)[:300] if head else f'exit {out.returncode} {out.stderr.strip()[:120]}')
    except (OSError, subprocess.SubprocessError) as exc:
        say('dmesg', f'error {err(exc)}')
    say('python', platform.python_version())
    try:
        with open('/proc/self/status') as fh:
            caps = next((line.split()[1] for line in fh if line.startswith('CapEff:')), '?')
        with open('/proc/self/uid_map') as fh:
            mapping = ' '.join(fh.read().split())
    except OSError as exc:
        caps = mapping = f'error {err(exc)}'
    say('identity', f'uid={os.getuid()} euid={os.geteuid()} CapEff={caps} uid_map={mapping}')


def not_dumpable(clone):
    """Whether this process can list the file table of a child that made itself non-dumpable (the watchdog counts a
    table it cannot read as past the cap)."""
    proc = subprocess.Popen([sys.executable, '-c', 'import ctypes, time\nctypes.CDLL(None).prctl(4, 0, 0, 0, 0)\n'
                             'print("READY", flush=True)\ntime.sleep(60)\n'], cwd=clone, stdout=subprocess.PIPE,
                            text=True, start_new_session=True)
    try:
        ready, _, _ = select.select([proc.stdout], [], [], 20)
        if not ready or proc.stdout.readline().strip() != 'READY':
            say('non-dumpable child', 'not ready')
            return
        try:
            names = os.listdir(f'/proc/{proc.pid}/fd')
            listed = f'listed ({len(names)} entries)'
        except OSError as exc:
            listed = f'error {err(exc)}'
        info = os.stat(f'/proc/{proc.pid}/fd')
        say('non-dumpable child fd table', f'{listed}; owner uid={info.st_uid}')
    finally:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()


def places(clone):
    for name, path in (('tempdir', tempfile.gettempdir()), ('clone', clone), ('checkout', REPO)):
        mount = mount_of(path)
        say(f'{name} fs', f'type={mount[3]} mount={mount[2]} mountinfo_dev={mount[1]} mnt_id={mount[0]} '
                          f'options={mount[4]} st_dev={dev(os.stat(path).st_dev)} magic={magic(path)}')


def held_in_clone(clone):
    """A file opened in the clone, deleted and written, seen from this process."""
    plain = os.path.join(clone, 'plain.bin')
    with open(plain, 'wb') as fh:
        fh.write(b'\1' * 4096)
    say('linked file', f'st_dev={dev(os.stat(plain).st_dev)} (clone directory st_dev={dev(os.stat(clone).st_dev)})')
    os.unlink(plain)
    free = lambda: os.statvfs(clone).f_bavail * os.statvfs(clone).f_frsize  # noqa: E731
    path = os.path.join(clone, 'held.bin')
    fd = os.open(path, os.O_CREAT | os.O_RDWR)
    directory = os.open(clone, os.O_RDONLY | os.O_DIRECTORY)
    try:
        before = free()
        os.unlink(path)
        os.write(fd, b'\1' * (3 * MIB))
        written = free()
        os.fsync(fd)
        synced = free()
        info, link = os.fstat(fd), os.stat(f'/proc/self/fd/{fd}')
        say('held fstat', f'st_dev={dev(info.st_dev)} nlink={info.st_nlink} blocks={info.st_blocks} '
                          f'size={info.st_size} regular={stat.S_ISREG(info.st_mode)} magic={magic(fd=fd)}')
        say('held proc link stat', f'st_dev={dev(link.st_dev)} nlink={link.st_nlink} blocks={link.st_blocks}')
        say('held mnt_id', f'file={mnt_id(f"/proc/self/fdinfo/{fd}")} clone={mnt_id(f"/proc/self/fdinfo/{directory}")}')
        say('statvfs clone KiB', f'before={before // 1024} after_write={written // 1024} after_fsync={synced // 1024} '
                                 f'lost={(before - synced) // 1024} fsid_clone={os.statvfs(clone).f_fsid} '
                                 f'fsid_held={os.statvfs(f"/proc/self/fd/{fd}").f_fsid}')
    finally:
        os.close(fd)
        os.close(directory)


def child_tables(clone):
    """A child holding a deleted file in its main thread and another in a thread with its own file table."""
    proc = subprocess.Popen([sys.executable, '-c', CHILD], cwd=clone, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, start_new_session=True)
    try:
        ready, _, _ = select.select([proc.stdout], [], [], 20)
        line = proc.stdout.readline().split() if ready else []
        if len(line) != 5 or line[0] != 'READY':
            proc.kill()
            say('child', f'not ready: {(proc.communicate(timeout=10)[1] or "").strip()[-300:]}')
            return None
        pid, tid, main_fd, thread_fd = (int(word) for word in line[1:])
        say('child', f'pid=main_thread={pid == proc.pid} second thread distinct={tid != pid} '
                     f'main_fd={main_fd} thread_fd={thread_fd}')
        for task in sorted(os.listdir(f'/proc/{pid}/task'), key=int):
            which = 'main' if int(task) == pid else ('second' if int(task) == tid else 'other')
            try:
                names = set(os.listdir(f'/proc/{pid}/task/{task}/fd'))
            except OSError as exc:
                say(f'task {which} fd table', f'error {err(exc)}')
                continue
            seen = []
            for number, label in ((main_fd, 'main_fd'), (thread_fd, 'thread_fd')):
                if str(number) in names:
                    info = os.stat(f'/proc/{pid}/task/{task}/fd/{number}')
                    seen.append(f'{label}: nlink={info.st_nlink} st_dev={dev(info.st_dev)} blocks={info.st_blocks} '
                                f'mnt_id={mnt_id(f"/proc/{pid}/task/{task}/fdinfo/{number}")}')
                else:
                    seen.append(f'{label}: not listed')
            say(f'task {which} fd table', f'{len(names)} entries; ' + '; '.join(seen))
        try:
            names = set(os.listdir(f'/proc/{pid}/fd'))
            say('process fd table', f'{len(names)} entries; main_fd listed={str(main_fd) in names} '
                                    f'thread_fd listed={str(thread_fd) in names}')
        except OSError as exc:
            say('process fd table', f'error {err(exc)}')
        try:
            same = syscall(KCMP, pid, tid, KCMP_FILES, 0, 0)
            say('kcmp files main vs second', {0: 'same table', 1: 'differ', 2: 'differ'}.get(same, same))
        except OSError as exc:
            say('kcmp files main vs second', f'error {err(exc)}')
        for label, target, flags in (('process', pid, 0), ('thread', tid, os.O_EXCL)):
            try:
                handle = os.pidfd_open(target, flags)
            except OSError as exc:
                say(f'pidfd_open {label}', f'error {err(exc)}')
                continue
            try:
                number = thread_fd if label == 'thread' else main_fd
                copy = syscall(PIDFD_GETFD, handle, number, 0)
                info = os.fstat(copy)
                os.close(copy)
                say(f'pidfd_getfd {label}', f'ok nlink={info.st_nlink} st_dev={dev(info.st_dev)} blocks={info.st_blocks}')
            except OSError as exc:
                say(f'pidfd_getfd {label}', f'error {err(exc)}')
            finally:
                os.close(handle)
        return proc, pid
    except BaseException:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()
        raise


def watchdog(clone, proc, pid):
    """The watchdog's own view of the child: its count entry by entry, then one poll."""
    try:
        sys.path.insert(0, LIB)
        from fallback_mode import config as C, runner as RUN
        devices = {os.stat(clone).st_dev}
        for process in RUN._process_tree(pid):
            for task in os.listdir(f'/proc/{process}/task'):
                table = f'/proc/{process}/task/{task}/fd'
                try:
                    found = [(name, os.stat(f'{table}/{name}')) for name in os.listdir(table)]
                except OSError as exc:
                    say(f'watch {process}/{task}', f'error {err(exc)}')
                    continue
                deleted = [f'fd {name} st_dev={dev(info.st_dev)} in_devices={info.st_dev in devices} '
                           f'blocks={info.st_blocks}' for name, info in found
                           if stat.S_ISREG(info.st_mode) and not info.st_nlink]
                say(f'watch task {"main" if int(task) == pid else "other"}',
                    f'{len(found)} entries; deleted regular: {"; ".join(deleted) or "none"}')
        say('watch _held_deleted', f'{RUN._held_deleted(pid, devices, set())} bytes with devices={{{dev(next(iter(devices)))}}}')
        cfg = C.load()
        cfg['runs'] = dict(cfg['runs'], disk_max_mib=1, disk_min_free_mib=0)
        say('watch poll (cap 1 MiB)', RUN.DiskWatchdog(clone, cfg).poll(pid, True))
    except Exception as exc:  # a probe reports, it never stops
        say('watch', f'error {type(exc).__name__}: {exc}')
    finally:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--root')
    parser.add_argument('--no-tests', action='store_true')
    args = parser.parse_args()
    scratch = tempfile.mkdtemp(prefix='disk-probe-')
    # a hermetic configuration: the machine's own pieces are never read
    os.environ.update(CLAUDE_TOOLKIT_CONFIG_DIR=os.path.join(scratch, 'config'),
                      FALLBACK_MODE_HOME=os.path.join(scratch, 'state'))
    os.makedirs(os.environ['CLAUDE_TOOLKIT_CONFIG_DIR'])
    base = tempfile.mkdtemp(prefix='disk-probe-', dir=args.root) if args.root else scratch
    clone = os.path.join(base, 'clone-0')
    os.makedirs(clone)
    try:
        for step in (kernel, lambda: places(clone), lambda: held_in_clone(clone), lambda: not_dumpable(clone)):
            try:
                step()
            except Exception as exc:  # a probe reports, it never stops
                say('step', f'error {type(exc).__name__}: {exc}')
        try:
            started = child_tables(clone)
        except Exception as exc:
            say('child', f'error {type(exc).__name__}: {exc}')
            started = None
        if started:
            watchdog(clone, *started)
    finally:
        shutil.rmtree(scratch, True)
        if base != scratch:
            shutil.rmtree(base, True)
    code = 0
    if not args.no_tests:
        print('== RunDiskBoundTests ==', flush=True)
        code = subprocess.run([sys.executable, '-m', 'unittest', '-v',
                               'scripts.toolkit.tests.pieces.test_fallback_mode.RunDiskBoundTests'], cwd=REPO).returncode
        print(f'== RunDiskBoundTests exit {code} ==', flush=True)
    print('== disk-probe summary ==')
    print('\n'.join(LINES), flush=True)
    return code


if __name__ == '__main__':
    sys.exit(main())
