"""What every reader of the account-switch event (`account-switch/event.json`) must agree on (change account-switch-wakes).

account-switch writes the event; cross-project-message-gate, project-pause and fallback-gate judge messages by it. Two rules
live here so that they cannot drift apart:

- `expired`: when the event is over. A switch with nobody waiting lasts `account_switch_ttl_s`. While a listed session waits
  for quota, memory or the owner's approval it does not run out, and after the last wait there is a whole lifetime again to
  send that wave; `MAX_OPEN_S` bounds it all. None of it runs while the new account answers nobody: it counts from `start`, and
  only `MAX_TOTAL_S`, from the switch itself, does not wait for the account.
- `start` and `lift`: when the work of the switch can begin. An account whose week is spent answers days later, and the end of
  that limit is kept when the limit is taken off the event.
- `belongs`: whether a cut of the usage limit is still the switch's. A session the switch woke and the limit cut while the switch
  is within its life is stopped by it, whether or not its claimant closed it meanwhile.
- `counted_from`: since when a delivery or a turn settles a session. It is the switch, or the later moment at which the usage
  limit cut that session again: what it received before that cut did not leave it working.

- `folder` and `path`: where the record lives, for whoever reads or writes it. No other file works it out.
- `refusal` and `may_write`: a process that is not the machine's never writes the machine's record. It can still read it.
- `read`: the event as it was last written well. One that is damaged, lost or has another shape is not "no switch".

Nothing here reads configuration or raises on a damaged event.
"""
import calendar
import datetime
import functools
import json
import os
import pwd
import re
import sys
import time

import safe_state

FOLDER = os.path.join(".claude", "state", "account-switch")
# Every variable that says where account-switch finds what it decides by, and its usual place in the home. A test takes the
# names from the code, so that a new one is added here or explained there.
STORES = (("SUPERVISOR_LOCK_HOME", ".claude/supervisor", "the supervisor locks it reads"),
          ("ACCOUNT_SWITCH_PROJECTS", ".claude/projects", "the conversations it reads"),
          ("ACCOUNT_SWITCH_APP_SESSIONS", ".config/Claude/claude-code-sessions", "the app sessions it reads"),
          ("ACCOUNT_SWITCH_APP_LOG", ".config/Claude/logs/main.log", "the app log it reads"),
          ("ACCOUNT_SWITCH_APP_CONFIG", ".config/Claude/claude_desktop_config.json", "the app settings it reads"),
          ("ACCOUNT_SWITCH_APP_STORAGE", ".config/Claude/Local Storage/leveldb", "the app sidebar it reads"),
          ("ACCOUNT_SWITCH_CLI_CREDENTIALS", ".claude/.credentials.json", "the login it asks with"),
          ("ACCOUNT_SWITCH_TASK_FILE", ".claude/scheduled-tasks/account-switch-resume/SKILL.md", "the resume task it looks for"),
          ("ACCOUNT_SWITCH_REVIVE_TASK_FILE", ".claude/scheduled-tasks/reanimar-supervisoras/SKILL.md", "the revive task it looks for"),
          ("ACCOUNT_SWITCH_SUPERVISOR_LIB", ".claude/scripts/lib", "the supervision code it loads"),
          ("ACCOUNT_SWITCH_FALLBACK_SCRIPT", ".claude/scripts/fallback-mode", "the reserve mode it asks"),
          ("ACCOUNT_SWITCH_HEAVY_JOB", ".claude/scripts/heavy-job", "the memory budget it asks"),
          ("ASK_QUEUE_BIN", ".claude/scripts/ask-queue", "the questions it reads"),
          ("PROJECT_PAUSE_BIN", ".claude/scripts/project-pause", "the pauses it reads"),
          ("RESUME_APPROVAL_STATE", ".claude/state/resume-approval", "the approvals it reads"),
          ("CLAUDE_TOOLKIT_CONFIG_DIR", ".claude/toolkit/config", "the settings it reads"))
MAX_OPEN_S = 7 * 86400       # since the account answers
MAX_TOTAL_S = 14 * 86400     # since the switch, whatever the account does: the longest window of a plan and that week again
WAITS = ("cupo", "memoria", "aprobación", "reciente")   # `resume_why` of a row that may still have to be woken; "denegada" is settled
LIMIT_TEXT = re.compile(r"hit your (weekly|session|usage|daily)? ?limit|usage limit|rate limit|límite de uso|"
                        r"se ha alcanzado tu límite|se alcanzó el límite|Usage limit reached", re.I)

RESET = re.compile(r"resets\s+(?:(?P<mon>[A-Z][a-z]{2})\w*\s+(?P<day>\d{1,2}),\s*(?:(?P<y>\d{4}),\s*)?)?"
                   r"(?P<h>\d{1,2})(?::(?P<m>\d{2}))?\s*(?P<ap>[ap]m)\s*\((?P<tz>[^)]+)\)")
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def _number(value):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else 0.0


def is_row(row):
    """True for an entry that says which session it is: without its two ids nothing can be done with it."""
    return isinstance(row, dict) and all(isinstance(row.get(key), str) and row[key] for key in ("sessionId", "cliSessionId"))


def valid(event):
    """The least that makes a record one of a switch. One whose sessions are all unreadable is damaged: it says nothing of whom it
    left stopped, and with no row left it would pass for a switch that has nobody to bring back."""
    if not isinstance(event, dict) or _number(event.get("at")) <= 0:
        return False
    rows = event.get("sessions", [])
    return isinstance(rows, list) and (not rows or any(is_row(row) for row in rows))


ROWS = ("sessions", "woken", "found_late")      # the lists of sessions of a record


def only_rows(event):
    """The record without what is not a session in its lists: one bad entry holds back nobody else. `left_out` counts them, also
    once the record is written again without them."""
    for name in ROWS:
        rows = event.get(name)
        if name in event and not (isinstance(rows, list) and all(is_row(row) for row in rows)):
            event[name] = [row for row in rows if is_row(row)] if isinstance(rows, list) else []
            event["left_out"] = int(_number(event.get("left_out"))) + (len(rows) - len(event[name]) if isinstance(rows, list) else 1)
    return event


def folder():
    """Where the state of the account switch lives: the folder this process names, or the one of its home."""
    return os.environ.get("ACCOUNT_SWITCH_STATE") or os.path.expanduser(os.path.join("~", FOLDER))


def path():
    return os.path.join(folder(), "event.json")


class NotOurs(PermissionError):
    """This process may not write the state of the machine's account switch."""


def _same(one, other):
    return os.path.realpath(os.path.expanduser(one)) == os.path.realpath(other)


def _account_home():
    """The home of the user in the system, whatever $HOME says."""
    try:
        return pwd.getpwuid(os.getuid()).pw_dir
    except (KeyError, OSError):
        return os.path.expanduser("~")


def _runs_tests(words):
    """True for the command line of a Python that runs tests: `-m unittest`, `-m pytest`, `pytest`, `test_x.py`, or a runner that is
    given test modules by name, `some.package.test_x`."""
    names = [os.path.basename(word) for word in words[:12]]
    if not names or not names[0].startswith(("python", "pytest", "py.test")):
        return False
    return any(name in ("unittest", "pytest", "py.test") or re.fullmatch(r"test_\w+\.py|(\w+\.)+test_\w+", name) for name in names)


def under_tests():
    """True in a test run: a test framework is loaded here, or one of the processes this one descends from runs it. A process
    detached from its test run is not seen, unless pytest left its variable."""
    return "unittest" in sys.modules or "pytest" in sys.modules or bool(os.environ.get("PYTEST_CURRENT_TEST")) or _child_of_tests()


@functools.lru_cache(maxsize=1)
def _child_of_tests():
    pid = os.getpid()
    for _ in range(40):
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as fh:
                words = fh.read().decode("utf-8", "replace").split("\0")
            with open(f"/proc/{pid}/stat", encoding="utf-8", errors="replace") as fh:
                pid = int(fh.read().rpartition(")")[2].split()[1])
        except (OSError, ValueError, IndexError):
            return False
        if _runs_tests(words):
            return True
        if pid <= 1:
            return False
    return False


def refusal(where=None):
    """Why this process may not write in `where`, or "" when it may. Only the folder of a home is guarded: a process that names
    its own folder writes there. A rehearsal or a test reads supervisors, conversations or sessions that are not the
    machine's, and what it concludes from them decides who is woken."""
    where = where or folder()
    home, account = os.path.expanduser("~"), _account_home()
    # The account's first: another home whose `.claude` is a link to the real one is the machine's folder by another name.
    base = next((h for h in (account, home) if _same(where, os.path.join(h, FOLDER))), None)
    if base is None:
        return ""
    for name, usual, what in STORES:
        named = os.environ.get(name)
        if named and not _same(named, os.path.join(base, usual)):
            return f"{what} are those of {name}"
    if _same(base, account):
        if not _same(home, account):
            return "its home is not the one of this user"
        if under_tests():
            return "it runs inside a test"
    return ""


_SAID = set()


def may_write(where=None):
    """Raise NotOurs, and say it once on the error output, when this process may not write in `where`."""
    where = where or folder()
    why = refusal(where)
    if not why:
        return
    told = (f"account-switch: nothing was written in {where}, the state of this machine's account switch: {why}. "
            "Name a folder of your own in ACCOUNT_SWITCH_STATE.")
    if told not in _SAID:
        _SAID.add(told)
        print(told, file=sys.stderr)
    raise NotOurs(told)


def read(where=None, on_damage=None):
    """The record of the switch, its last good copy when it is damaged or lost, or None."""
    event = safe_state.read(where or path(), None, kind=valid, on_damage=on_damage)
    return None if event is None else only_rows(event)


def unknown_since(where=None):
    """When the record was damaged with no good copy left: some switch may have happened up to then. None otherwise."""
    where = where or path()
    if read(where) is not None or not safe_state.damaged(where, valid):
        return None
    try:
        return os.path.getmtime(where)
    except OSError:
        return None


def start(event):
    """When the work of the switch can begin: the switch, or later when the new account has no usage until `not_before`, or had
    none until `back_at`."""
    return max(_number(event.get(key)) for key in ("at", "not_before", "back_at"))


def lift(event, now):
    """Take the noted limit off the event, and keep since when the account answers: the life of the switch counts from there."""
    told = _number(event.get("not_before"))
    if told:
        event["back_at"] = max(_number(event.get("back_at")), min(told, now))
    event["not_before"] = None


def belongs(event, cut, ttl):
    """True when this cut happened while the switch was within its life, counted as `expired` counts it."""
    admission = event.get("admission") if isinstance(event.get("admission"), dict) else {}
    held = _number(admission.get("held_at"))
    return _number(event.get("at")) < cut < max(start(event), held if held <= cut else 0.0) + ttl


def waiting(event):
    """The rows the switch still owes a wake that something holds back."""
    return [s for s in event.get("sessions") or [] if isinstance(s, dict) and s.get("kind") != "remote"
            and s.get("resume_deferred") and s.get("resume_why") in WAITS]


def expired(event, now, ttl):
    """True when nobody may act on the event any more: its lifetime ran out, or it is dated in the future."""
    at = _number(event.get("at"))
    if not 0 < at <= now:
        return True
    begun = start(event)
    if now - begun >= max(MAX_OPEN_S, ttl) or now - at >= max(MAX_TOTAL_S, ttl):
        return True
    if waiting(event):
        return False
    admission = event.get("admission") if isinstance(event.get("admission"), dict) else {}
    held = _number(admission.get("held_at"))
    return now - max(begun, held if held <= now else 0.0) >= ttl


def _epoch(stamp):
    try:
        base, _, fraction = str(stamp).rstrip("Z").partition(".")
        return calendar.timegm(time.strptime(base[:19], "%Y-%m-%dT%H:%M:%S")) + float("0." + (fraction or "0"))
    except ValueError:
        return None


def reset_epoch(text, stamp):
    """The hour a limit error written at `stamp` gives in its words («resets 5pm (<IANA zone>)», with or without a date), or None."""
    found = RESET.search(text or "")
    try:
        from zoneinfo import ZoneInfo
        base = datetime.datetime.fromtimestamp(stamp, ZoneInfo(found["tz"].strip()))
        when = base.replace(hour=int(found["h"]) % 12 + (12 if found["ap"] == "pm" else 0), minute=int(found["m"] or 0),
                            second=0, microsecond=0)
        if not found["mon"]:
            return (when if when > base else when + datetime.timedelta(days=1)).timestamp()
        when = when.replace(year=int(found["y"] or base.year), month=MONTHS.index(found["mon"]) + 1, day=int(found["day"]))
        if not found["y"] and when < base - datetime.timedelta(days=1):
            when = when.replace(year=base.year + 1)
        return when.timestamp()
    except Exception:      # no hour in the text, an unknown zone or month, no such day
        return None


def limit_cut_at(lines):
    """Epoch of the usage-limit error that is the last answer of a transcript, or None."""
    found = limit_cut(lines)
    return found and found[0]


def limit_cut(lines):
    """(epoch, the hour it says the use comes back or None, which window) of the usage-limit error that is the last answer of a
    transcript, or None. `lines`: its raw lines as bytes, last first, so only the end of the file is read."""
    for raw in lines:
        if b'"type":"assistant"' not in raw:
            continue
        try:
            entry = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(entry, dict) or entry.get("type") != "assistant":
            continue
        if not entry.get("isApiErrorMessage"):
            return None
        content = (entry.get("message") or {}).get("content")
        text = content if isinstance(content, str) else " ".join(
            c.get("text") or "" for c in content or [] if isinstance(c, dict))
        if entry.get("error") != "rate_limit" and not LIMIT_TEXT.search(text):
            return None
        at = _epoch(entry.get("timestamp"))
        info = (entry.get("apiErrorParams") or {}).get("rate_limit_info") if isinstance(entry.get("apiErrorParams"), dict) else None
        resets = _number(info.get("resetsAt")) if isinstance(info, dict) else 0
        kind = str(info.get("rateLimitType") or "") if isinstance(info, dict) else ""
        return at and (at, resets or reset_epoch(text, at), "seven_day" if "seven" in kind or "weekly" in text else "five_hour")
    return None


def counted_from(since, cut):
    """The later of the switch and the session's limit cut (`cut`: `limit_cut_at`, or None)."""
    return max(since, cut) if isinstance(cut, (int, float)) and not isinstance(cut, bool) else since
