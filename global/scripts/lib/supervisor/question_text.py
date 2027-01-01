"""The two sentences that go beside a question and are not part of it: what goes on meanwhile, and that nobody else read it.

Of its own because the check of the line (`meanwhile`) and the reasons to ask (`interruptions`) both read them."""
import re

# what a question that reaches him with one reader says beside it, letter by letter
UNREAD_NOTICE = 'Aviso: esta pregunta no la ha leído nadie más antes de enseñártela'
# a line of its own: a mention inside a sentence is part of the question
LINE = re.compile(r'^[^\S\n]*[>*_«"•-]*[^\S\n]*[*_«"]*(?:mientras tanto|meanwhile)[^\S\n*_»"]*[*_»"]*[^\S\n]*:[^\S\n]*[*_]*([^\n]*)$', re.I | re.M)


def _wraps(before, line):
    """True when `line` goes on with the sentence of the one `before` it, instead of beginning another."""
    before = before.rstrip()
    return before.endswith(',') or before[-1:] not in '.!:;…' and line.lstrip()[:1].islower()


def strip_line(text, paragraph=False):
    """The question without its declaration, for comparing two questions: the line is the same in very different ones.
    The declaration goes on while its sentence does; what else is glued under it is the context of the question. With
    `paragraph` it goes on until a blank line, or until a line that asks something. A question written whole on that line is
    compared as it is. The notice that nobody else read it goes too (I19)."""
    notice = r'\s+'.join(re.escape(one) for one in UNREAD_NOTICE.split())
    text, rest, inside, before = re.sub(rf'[«*_]*{notice}[»*_]*\.?', '', str(text)), [], False, ''
    for line in text.split('\n'):
        inside = bool(LINE.match(line)) or inside and bool(line.strip()) and not re.search('[?¿]', line) \
            and (paragraph or _wraps(before, line))
        before = line
        if not inside:
            rest.append(line)
    rest = '\n'.join(rest)
    return rest if rest.strip() else text
