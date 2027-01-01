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
    """The first process of the CLI above this one, as (pid, start, controlling terminal, the names above it)."""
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
            return pid, start, tty, [one[0] for one in chain[position + 1:]]
    return None


def from_program(found):
    """Neither of the application nor of a person at a terminal. False when it cannot be told."""
    if not found:
        return False
    for name in found[3]:
        if name == "claude-desktop":
            return False
        if name == "claude":
            return True
    return not (os.environ.get("CLAUDE_CODE_ENTRYPOINT") == "cli" and found[2] != 0)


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
    return any(text == one[1:] if one.startswith("=") else text.startswith(one) for one in phrases())


OPENERS = '/!\u00bf\u00a1\u00ab\u201c"\'('
FORMS = ("<command-message>", "<command-name>", "<!--", "<pasted", "[Pasted", "[Image")

def line_of(raw, attached=False, scheduled=(), found=None):
    """The line of the table of design D22 that a prompt fits: 4 and 5 are typed. `found` is what `cli_process` said."""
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


def main():
    hold_path = sys.argv[1]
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
    typed, now = line in (4, 5), time.time()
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
            "If you wrote this, put a word before it.")}))


if __name__ == "__main__":
    main()
