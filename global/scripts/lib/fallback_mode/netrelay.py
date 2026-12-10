"""The reserve process's only way out of the launcher's sandbox: the provider, through a socket (design D18, lever 2).

The launcher's own sandbox has no network of its own: only a loopback interface that nothing outside it shares, so
no service of the host (the desktop's abstract X11 socket, a local daemon, the provider itself) is reachable from the
CLI or anything it starts. The launcher serves, outside that sandbox, a Unix socket in its private temporary directory
(`Relay`): an HTTP proxy that connects only to the configured provider's host and port and refuses every other target.
Inside the sandbox, this file run as a program (`python3 -I netrelay.py <socket> <command...>`) listens on a loopback
port of the sandbox, relays each connection to that socket, points the CLI's proxy variables at it and executes the
CLI. The CLI sends its requests through a proxy (`CONNECT` for https, the absolute form for http) whatever the host.

Standard library only: the inner half runs with `python3 -I`, with nothing of the toolkit on its path.
"""
from __future__ import annotations

import os
import signal
import socket
import sys
import threading
from urllib.parse import urlsplit

HEAD_MAX_BYTES = 16 * 1024      # a proxy request's head; a longer one is refused
HEAD_TIMEOUT_S = 30             # to send that head
CONNECT_TIMEOUT_S = 15          # to reach the provider
MAX_CONNECTIONS = 32            # at once; a connection past it is closed unanswered
CHUNK = 64 * 1024
PROXY_VARIABLES = ('HTTP_PROXY', 'HTTPS_PROXY', 'http_proxy', 'https_proxy')
NO_PROXY_VARIABLES = ('NO_PROXY', 'no_proxy', 'ALL_PROXY', 'all_proxy')


def authority(host: str, port: int) -> str:
    """`host:port`, an IPv6 address in brackets, lower case: how a target is compared."""
    host = host.strip('[]').lower()
    return f'[{host}]:{port}' if ':' in host else f'{host}:{port}'


def _reply(conn: socket.socket, status: str) -> None:
    try:
        conn.sendall(f'HTTP/1.1 {status}\r\nContent-Length: 0\r\nConnection: close\r\n\r\n'.encode())
    except OSError:
        pass


def _pump(source: socket.socket, sink: socket.socket) -> None:
    try:
        while True:
            data = source.recv(CHUNK)
            if not data:
                break
            sink.sendall(data)
    except OSError:
        pass
    finally:
        try:
            sink.shutdown(socket.SHUT_WR)
        except OSError:
            pass


def _splice(client: socket.socket, upstream: socket.socket) -> None:
    back = threading.Thread(target=_pump, args=(upstream, client), daemon=True)
    back.start()
    _pump(client, upstream)
    back.join()


def _read_head(conn: socket.socket) -> tuple[bytes, bytes] | None:
    """(head without its blank line, bytes already read past it), or None: no head within the bound."""
    conn.settimeout(HEAD_TIMEOUT_S)
    data = b''
    while b'\r\n\r\n' not in data:
        if len(data) > HEAD_MAX_BYTES:
            return None
        chunk = conn.recv(4096)
        if not chunk:
            return None
        data += chunk
    head, _, rest = data.partition(b'\r\n\r\n')
    if len(head) > HEAD_MAX_BYTES:
        return None
    return head, rest


def _origin_form(head: bytes, method: str, target: str, version: str) -> bytes:
    """The request of an absolute-form proxy request as the provider expects it: its path, its own headers less the
    proxy's, and one request per connection."""
    parts = urlsplit(target)
    path = (parts.path or '/') + (f'?{parts.query}' if parts.query else '')
    lines = [f'{method} {path} {version}'.encode()]
    for line in head.split(b'\r\n')[1:]:
        name = line.split(b':', 1)[0].strip().lower()
        if name in (b'connection', b'proxy-connection', b'proxy-authorization', b'keep-alive'):
            continue
        lines.append(line)
    lines.append(b'Connection: close')
    return b'\r\n'.join(lines) + b'\r\n\r\n'


class Relay:
    """The host half: a Unix socket that relays proxy requests to `allowed` targets (`host:port`) only."""

    def __init__(self, path: str, allowed):
        self.path = path
        self.allowed = {item.lower() for item in allowed}
        self.slots = threading.BoundedSemaphore(MAX_CONNECTIONS)
        self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        old = os.umask(0o177)
        try:
            self.listener.bind(path)
        finally:
            os.umask(old)
        self.listener.listen(64)
        self.closed = False
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def close(self) -> None:
        self.closed = True
        try:
            self.listener.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.listener.close()
        try:
            os.unlink(self.path)
        except OSError:
            pass

    def _serve(self) -> None:
        while not self.closed:
            try:
                conn, _ = self.listener.accept()
            except OSError:
                return
            if not self.slots.acquire(blocking=False):
                conn.close()
                continue
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def target(self, head: bytes) -> tuple[str, str, int, str, str] | None:
        """(method, host, port, request target, version) of an allowed request, or None."""
        try:
            method, target, version = head.split(b'\r\n', 1)[0].decode('ascii').split(' ')
        except (UnicodeDecodeError, ValueError):
            return None
        if not version.startswith('HTTP/1.'):
            return None
        if method == 'CONNECT':
            host, sep, port = target.rpartition(':')
            if not sep or not port.isdigit():
                return None
        else:
            parts = urlsplit(target)
            if parts.scheme != 'http' or not parts.hostname:
                return None
            try:
                host, port = parts.hostname, str(parts.port or 80)
            except ValueError:
                return None
        port_number = int(port)
        if not 0 < port_number < 65536 or authority(host, port_number) not in self.allowed:
            return None
        return method, host.strip('[]'), port_number, target, version

    def _handle(self, conn: socket.socket) -> None:
        upstream = None
        try:
            read = _read_head(conn)
            if read is None:
                _reply(conn, '400 Bad Request')
                return
            head, rest = read
            found = self.target(head)
            if found is None:
                _reply(conn, '403 Forbidden')
                return
            method, host, port, target, version = found
            try:
                upstream = socket.create_connection((host, port), timeout=CONNECT_TIMEOUT_S)
            except OSError:
                _reply(conn, '502 Bad Gateway')
                return
            upstream.settimeout(None)
            conn.settimeout(None)
            if method == 'CONNECT':
                conn.sendall(b'HTTP/1.1 200 Connection established\r\n\r\n')
            else:
                upstream.sendall(_origin_form(head, method, target, version))
            if rest:
                upstream.sendall(rest)
            _splice(conn, upstream)
        except OSError:
            pass
        finally:
            for sock in (conn, upstream):
                if sock is not None:
                    try:
                        sock.close()
                    except OSError:
                        pass
            self.slots.release()


def _forward(client: socket.socket, path: str) -> None:
    upstream = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        upstream.connect(path)
        _splice(client, upstream)
    except OSError:
        pass
    finally:
        client.close()
        upstream.close()


def _bridge(listener: socket.socket, path: str, parent: int) -> None:
    """The child of the inner half: relay each loopback connection to the socket while the CLI lives."""
    listener.settimeout(1)
    while os.getppid() == parent:
        try:
            client, _ = listener.accept()
        except TimeoutError:
            continue
        except OSError:
            break
        client.settimeout(None)
        threading.Thread(target=_forward, args=(client, path), daemon=True).start()
    os._exit(0)


def main(argv: list[str]) -> int:
    """`netrelay.py <socket> <command...>`: the inner half. It listens before the CLI starts, so no request of the CLI
    finds the port closed; the bridge leaves with the CLI (and the sandbox's process namespace with both)."""
    if len(argv) < 2:
        print('netrelay: usage: netrelay.py <socket> <command...>', file=sys.stderr)
        return 3
    path, command = argv[0], argv[1:]
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(('127.0.0.1', 0))
    listener.listen(64)
    port = listener.getsockname()[1]
    parent = os.getpid()
    child = os.fork()
    if child == 0:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        try:
            # The CLI's standard streams are its own: the bridge holds none of them open after the CLI ends.
            null = os.open(os.devnull, os.O_RDWR)
            for fd in (0, 1, 2):
                os.dup2(null, fd)
            _bridge(listener, path, parent)
        finally:
            os._exit(0)
    listener.close()
    proxy = f'http://127.0.0.1:{port}'
    for name in PROXY_VARIABLES:
        os.environ[name] = proxy
    for name in NO_PROXY_VARIABLES:
        os.environ.pop(name, None)
    try:
        os.execvp(command[0], command)
    except OSError as exc:
        print(f'netrelay: cannot start {command[0]}: {exc}', file=sys.stderr)
        os.kill(child, signal.SIGTERM)
        return 127


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
