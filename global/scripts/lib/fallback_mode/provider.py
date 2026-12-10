"""The provider's health, checked without spending tokens (design D4, evidence E15): a GET of the configured health
URL (a metadata read answered by the local service), and, when it does not answer, one attempt to start the
configured user service. Only the launcher ever sends a generation request."""
from __future__ import annotations

import subprocess
import time
import urllib.error
import urllib.request

PROBE_TIMEOUT_S = 3


def probe(url: str, timeout: float = PROBE_TIMEOUT_S) -> bool:
    """True when the health URL answers with a success status."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return 200 <= resp.status < 300
    except (urllib.error.URLError, OSError, ValueError):
        return False


def start_service(service: str) -> bool:
    """Ask systemd (user instance) to start `service`; True when the request succeeded."""
    try:
        return subprocess.run(['systemctl', '--user', 'start', service], capture_output=True,
                              timeout=60).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def check(cfg: dict, start: bool = True) -> dict:
    """{'ok': bool, 'started': bool, 'checked': bool}. Without a `health_url` nothing is probed and the provider
    counts as available (`checked` false): it is then known by its runs. When the URL does not answer and `start` is
    true, the configured service (when there is one) is started once and the URL is probed again for up to
    `provider.start_wait_s` seconds. The probe sends no credential."""
    provider = cfg['provider']
    url = (provider.get('health_url') or '').strip()
    if not url:
        return {'ok': True, 'started': False, 'checked': False}
    if probe(url):
        return {'ok': True, 'started': False, 'checked': True}
    if not start:
        return {'ok': False, 'started': False, 'checked': True}
    service = (provider.get('service') or '').strip()
    started = start_service(service) if service else False
    if not started:
        # Nothing was started, so a second probe would ask the same thing again.
        return {'ok': False, 'started': False, 'checked': True}
    deadline = time.monotonic() + provider['start_wait_s']
    while True:
        if probe(url):
            return {'ok': True, 'started': True, 'checked': True}
        if time.monotonic() >= deadline:
            return {'ok': False, 'started': started, 'checked': True}
        time.sleep(0.2)


def change(previous, ok: bool, episode, notified_episode) -> str | None:
    """What a new health result means: 'down' (a change to false, and no notice yet in this episode), 'up' (it
    answers again after being down) or None."""
    if not ok and previous is not False and notified_episode != episode:
        return 'down'
    if ok and previous is False:
        return 'up'
    return None
