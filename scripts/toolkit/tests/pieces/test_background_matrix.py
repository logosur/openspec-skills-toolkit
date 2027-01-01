"""Every combination of kind of work, state, answer and owner, watched for 50 minutes on the simulated machine of
`background_world`. Each one is judged by `expected`, a small table written from the rules of
`openspec/changes/bound-background-work/specs/`: it calls nothing of the program."""
import itertools
import re

from scripts.toolkit.tests.pieces.background_world import WORDS, simulate_all
from scripts.toolkit.tests.pieces.test_background_replays import answer
from scripts.toolkit.tests.pieces.test_supervisor_stalls import StallBase

KINDS = ('command', 'helper', 'test', 'queued')
STATES = ('silent', 'advancing')
ANSWERS = ('none', 'correcto', 'bucle')
OWNERS = ('supervised', 'driven', 'own')     # a supervised session, one the owner writes in, the supervisor itself
IMPOSSIBLE = {('queued', 'advancing'): 'work without a turn produces nothing'}
UNTIL = 50


def expected(kind, state, reply, owner):
    """(minutes the session is told, minutes its supervisor hears)."""
    advances = reply == 'correcto' and state == 'advancing'
    if kind == 'test':                       # a test nobody knows: limit 30 of execution, nothing before (R2b, R3)
        session, supervisor = ([30], []) if advances else ([30, 45], [40])    # approved, it is asked at its hour (R16d)
    elif advances:                           # each approval moves the limit (R2), so it never arrives
        session, supervisor = [15, 30, 45], []
    elif reply == 'correcto':                # the first is accepted, the next look is at 20 (R3)
        session, supervisor = [15, 20, 35, 50], [30, 45]
    elif reply == 'bucle':                   # owed, and answered: the supervisor hears at the limit (R9)
        session, supervisor = [15, 30, 45], [30, 45]
    else:                                    # owed and nobody answers: after the grace (R9)
        session, supervisor = [15, 30, 45], [25, 40]
    if owner != 'supervised':                # the owner's session is not reported; a supervisor is nobody's child (R10)
        supervisor = []
    return session, supervisor


def launch(w, kind, state, session):
    """What happens each minute to one piece of work of this kind."""
    name = 'piece'
    if kind == 'helper':
        helper = w.helper(name, 'comparar las capturas', session)
        if state == 'silent':
            # a command of its own that hangs: it has a live process, so the helper is silent and not dead
            w.command('shots', 'node shots.js', ['node', 'shots.js'], session, visible=False, thread=helper).run()
            return lambda minute: None
        return lambda minute: w.call(helper, 'Write', {'file_path': f'/x/{minute}.md', 'content': f'sobre {WORDS[minute]}'})
    work = w.command(name, 'bash run_suite.sh' if kind == 'test' else 'python3 crawl.py',
                     'test' if kind == 'test' else 'plain', session)
    if kind == 'queued':
        work.queue(2)
        return lambda minute: None
    work.run()

    def step(minute):
        work.burn(30)
        if state == 'advancing' and minute:
            work.print(f'step {minute}/400 {WORDS[minute % len(WORDS)]}')
    return step


def combination(w, kind, state, reply, owner):
    session = 'cli-sup' if owner == 'own' else 'cli-a'
    step = launch(w, kind, state, session)

    def child(text):
        for task in dict.fromkeys(re.findall(r'(?:orden|ayudante) (\S+) «', text)) if reply != 'none' else ():
            answer(w, task, verdict=reply, session=session)

    def owner_writes(minute):
        step(minute)
        if owner == 'driven' and minute % 5 == 0:
            w.record('cli-a', 'user', 'sigue con eso', origin={'kind': 'human'})
    if owner == 'own':
        w.rows.append({'id': 'local_sup', 'cli': 'cli-sup', 'cwd': w.case.repo_dir, 'live': True, 'transcript': None})
        w.child_awake, w.sup = False, lambda lines: child(' '.join(lines))
    else:
        w.child = child
    w.rows[0]['transcript'] = w.transcript('cli-a') if owner == 'driven' else None
    w.run(UNTIL, owner_writes)
    if owner == 'own':
        return w.told('supervisor', 'TASKREVIEW'), w.told('supervisor', 'TASKOVERDUE')
    return w.told('session'), w.told('supervisor', 'TASKOVERDUE')


class MatrixTest(StallBase):
    def test_every_combination(self):
        wanted = [c for c in itertools.product(KINDS, STATES, ANSWERS, OWNERS) if c[:2] not in IMPOSSIBLE]
        wrong = [f'{" ".join(args)}: told {got}, the rules say {expected(*args)}'
                 for args, got in simulate_all(self, combination, wanted, at_once=4) if got != expected(*args)]
        self.assertEqual(wrong, [], f'{len(wrong)} of {len(wanted)}')
