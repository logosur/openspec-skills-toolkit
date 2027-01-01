"""First part of the hook `recovery-hold` (design D22): whether a prompt of a held session was typed, which lets it pass
before anything that can fail, and the start of the second part for the rest. Run with the file of the hold as argument
and the event on stdin; it prints what the hook answers. `line_of` is also what the probe passes over the records."""
import json, os, re, subprocess, sys, time

LIB = os.path.dirname(os.path.realpath(__file__))
proc = os.environ.get("RECOVERY_HOLD_PROC") or "/proc"


def strip(text):
    out, depth, pos = [], 0, 0
    for tag in re.finditer("</?system-reminder\\b[^>]*>", text):
        if depth == 0:
            out.append(text[pos:tag.start()])
        depth = max(0, depth - 1) if tag.group().startswith("</") else depth + 1
        pos = tag.end()
    if depth == 0:
        out.append(text[pos:])
    return "".join(out).strip()


def norm(text):
    """A prompt as the comparison with what was scheduled sees it: a command by its name and arguments."""
    text = strip(text)
    name = re.search("<command-name>\\s*/?([^<]*?)\\s*</command-name>", text) if text.startswith("<command-") else None
    if name:
        args = re.search("<command-args>(.*?)</command-args>", text, re.S)
        text = "/" + name.group(1) + " " + (args.group(1) if args else "")
    return " ".join(text.split())


def stat(pid):
    with open(os.path.join(proc, str(pid), "stat")) as fh:
        line = fh.read()
    rest = line[line.rindex(")") + 2:].split()
    return line[line.index("(") + 1:line.rindex(")")], int(rest[1]), int(rest[4]), rest[19]


def cli_process():
    """The first process of the CLI above this one, as (pid, start, controlling terminal, [(name, pid) above it])."""
    try:
        pid, chain = stat("self")[1], []
        while pid > 1 and len(chain) < 40:
            name, parent, tty, start = stat(pid)
            chain.append((name, pid, tty, start))
            pid = parent
    except (OSError, ValueError, IndexError):
        return None
    for position, (name, pid, tty, start) in enumerate(chain):
        if name == "claude":
            return pid, start, tty, [(one[0], one[1]) for one in chain[position + 1:]]
    return None


def served_for_him(pid):
    """A CLI that serves remote control: what hangs from it was typed by a person somewhere else."""
    try:
        with open(os.path.join(proc, str(pid), "cmdline"), "rb") as fh:
            return b"remote-control" in fh.read()
    except OSError:
        return False


def from_program(found):
    """A program that resumed the conversation, only when that is recognised: started inside another session, or with no
    application above and neither its entrypoint nor a person at a terminal."""
    if not found:
        return False
    for name, pid in found[3]:
        if name == "claude-desktop":
            return False
        if name == "claude":
            return not served_for_him(pid)
    entry = os.environ.get("CLAUDE_CODE_ENTRYPOINT")
    return entry != "claude-desktop" and not (entry == "cli" and found[2] != 0)


def phrases():
    lines = ["This session is being continued from a previous conversation", "Background (from the session",
             "Another Claude session sent a message"]
    try:
        with open(os.path.join(LIB, "recovery_hold.phrases"), encoding="utf-8") as fh:
            lines += [one.rstrip("\n") for one in fh if one.strip() and not one.startswith("#")]
    except OSError:
        pass
    return lines


def fixed(text):
    return text.startswith(MARKS) or any(text == one[1:] if one.startswith("=") else text.startswith(one)
                                         for one in phrases())


# How the application and the toolkit open a turn by themselves. Only what is recognised here, by the phrases or by what
# the session scheduled is held: anything else goes in, because a message of his must never be blocked.
MARKS = ("<task-notification", "<agent-message", "<cross-session-message", "<scheduled-task", "<local-command",
         "<side-sessions-event", "<ci-monitor-event", "<monitor-event", "<teammate-message", "[SYSTEM NOTIFICATION",
         "[Subagent hand-back]", "[Request interrupted", "[cambio de cuenta]", "[reanudar proyecto]",
         "[reanimar supervisora]", "[activar Remote Control]", "[informe de supervisión]")
TYPED = (4, 5, 6)
OPENERS = '/!\u00bf\u00a1\u00ab\u201c"\'('
FORMS = ("<command-message>", "<command-name>", "<!--", "<pasted", "[Pasted", "[Image")


def line_of(raw, attached=False, scheduled=(), found=None):
    """Why a prompt is held, or why it goes in: 1 a program, 2 what the session scheduled, 3 a recognised automatic
    opening; 4 it opens as typed words do, 5 an attachment alone, 6 a form not known, which goes in too."""
    text, said = strip(raw), norm(raw)
    if from_program(found):
        return 1
    if said and said in [norm(str(one)) for one in scheduled]:
        return 2
    if fixed(text):
        return 3
    if text and (text[0].isalnum() or text[0] in OPENERS or text.startswith(FORMS)):
        return 4
    return 5 if not text and attached else 6


def shape(raw):
    """What a form not known looks like, without any of its words."""
    text = strip(raw)
    if not text:
        if not raw.strip():
            return "empty"
        tag = re.match("\\s*<([A-Za-z][A-Za-z0-9_-]{0,30})", raw)
        return "reminders only" if not tag or tag.group(1) == "system-reminder" else "<" + tag.group(1) + ">"
    tag = re.match("<([A-Za-z][A-Za-z0-9_-]{0,30})", text)
    if tag:
        return "<" + tag.group(1) + ">"
    return re.sub("[^\\W\\d_]", "a", re.sub("\\d", "9", " ".join(text[:24].split())))


def note_unknown(hold_path, raw):
    """One line for each new shape, so that the lists can grow."""
    path = os.path.join(os.path.dirname(os.path.dirname(hold_path)), "unknown-forms.log")
    form = shape(raw)
    try:
        try:
            with open(path, encoding="utf-8") as fh:
                known = [json.loads(line)["shape"] for line in fh]
        except (OSError, ValueError, KeyError):
            known = []
        if form not in known and len(known) < 100:
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps({"at": time.time(), "shape": form}) + "\n")
    except OSError:
        pass


def over(hold_path):
    """A hold lasts one day, whatever became of who set it; one that cannot be read, a day from its last change."""
    try:
        with open(hold_path, encoding="utf-8") as fh:
            since = float(json.load(fh)["since"])
    except (OSError, ValueError, KeyError, TypeError):
        try:
            since = os.path.getmtime(hold_path)
        except OSError:
            return False
    return time.time() - since > 86400


def main():
    hold_path = sys.argv[1]
    if over(hold_path):
        try:
            os.remove(hold_path)
        except OSError:
            pass
        return
    data = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace"))
    raw = data.get("prompt") if isinstance(data.get("prompt"), str) else ""
    try:
        with open(hold_path, encoding="utf-8") as fh:
            scheduled = list(json.load(fh)["scheduled"])
    except (OSError, ValueError, KeyError, TypeError):
        scheduled = []
    found = cli_process()
    attached = any(kind in json.dumps(data.get("attachments") or []) for kind in ("image", "document"))
    line = line_of(raw, attached, scheduled, found)
    text = strip(raw)
    typed, now = line in TYPED, time.time()
    if line == 6:
        note_unknown(hold_path, raw)
    try:
        with open(hold_path[:-len(".json")] + ".log", "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"at": now, "line": line, "passed": typed, "second": False}) + "\n")
    except OSError:
        pass

    second = None
    try:
        with open(hold_path, encoding="utf-8") as fh:
            alone = json.load(fh).get("without_second") is True      # the probe: as if it were missing
    except (OSError, ValueError, AttributeError):
        alone = False
    try:
        if alone:
            raise RuntimeError("held without the second part")
        limit = min(30.0, float(os.environ.get("RECOVERY_HOLD_LIMIT") or 30))
        ask = {"payload": data, "text": text, "line": line, "typed": typed, "at": now,
               "process": [found[0], found[1]] if found else None}
        run = subprocess.run([sys.executable, "-I", os.path.join(LIB, "recovery_hold_second.py"), hold_path],
                             input=json.dumps(ask), capture_output=True, text=True, timeout=limit)
        if run.returncode == 0:
            second = json.loads(run.stdout)
    except Exception:
        pass

    if typed or (second or {}).get("pass") is True:
        context = (second or {}).get("context")
        if context:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext": context}}))
    else:
        print(json.dumps({"decision": "block", "reason": (
            "This session is being recovered after it hung: a notice that would open an expensive turn is held. "
            "If you wrote this, put a word before it, or have any session release the hold: "
            "supervisor-lock recover --release " + os.path.basename(hold_path)[:-len(".json")] + " --order <your words>.")}))


if __name__ == "__main__":
    main()
