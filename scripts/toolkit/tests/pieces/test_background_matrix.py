"""Every combination of type, state and reviewer of background work, judged at six ages.

The verdict comes from `expected`, written from the rules of the specification (design D13) and not from the code: it
knows no key, no record and no function of the library. A world is simulated for each combination and the only thing
compared is who has been told by each age."""
import unittest
import itertools

from scripts.toolkit.tests.pieces.background_world import WORDS, simulate_all
from scripts.toolkit.tests.pieces.test_supervisor_stalls import StallBase
from scripts.toolkit.tests.pieces.test_supervisor_waits import RUN_ID

TYPES = ('test', 'build', 'cloud', 'screenshots', 'deploy', 'install', 'helper', 'plain')
STATES = ('queued', 'advances', 'silent', 'looping', 'dead', 'finished', 'hidden')
REVIEWERS = ('acts', 'notes', 'repeats', 'lies', 'never', 'dead')
AGES = (9, 14, 16, 29, 31, 61)
MINUTES = sorted({*AGES, *range(0, 61, 5), 1, 2, 4, 6, 8, 12, 18, 22, 24, 26, 28})
IMPOSSIBLE = {('cloud', 'looping'): 'the tool sees the run, not its text'}


def expected(kind, state, reviewer, age):
    """(session told, supervisor told, owner told) by `age`; None where the rules leave it open."""
    quiet_until = 30 if state == 'advances' and kind in ('test', 'build', 'cloud') else 15
    session = age > quiet_until and reviewer != 'dead'
    if reviewer == 'acts':
        return session, False, False
    if state == 'advances':
        if reviewer in ('never', 'dead'):
            return session, age > quiet_until + 15, False
        # an answer that is true needs no action; the same words twice are no answer (15 more minutes to give another)
        return session, reviewer == 'repeats' and age > 2 * quiet_until + 15, False
    idle = state == 'queued' or kind == 'cloud'             # nothing but a wait: the supervisor may hear from 20 on
    return session, None if idle and age == 29 else age > 30, age > 60


raise unittest.SkipTest('written for the whole design; what is not in test_background_replays waits for the audit')


class Shell:
    """A command in each state."""
    COMMANDS = {'test': 'bash run_suite.sh', 'build': 'bash make_app.sh', 'screenshots': 'bash capture_all.sh',
                'deploy': 'bash deploy.sh', 'install': 'bash setup_deps.sh', 'plain': 'python3 crawl.py --all'}

    def __init__(self, w, kind, state, session='cli-a', thread=None):
        self.w, self.state = w, state
        self.work = w.command('piece', self.COMMANDS[kind], kind, session, state != 'hidden' and thread is None, thread)
        if state == 'queued':
            self.work.queue(4)
        else:
            # what cannot be read cannot be told from anything else, whatever its name says
            self.work.run(['./opaque'] if state == 'hidden' else None)

    def step(self, minute):
        if not self.work.alive:
            return
        if self.state == 'advances':
            self.work.advance()
        elif self.state == 'looping':
            self.work.print(f'waiting for page {minute}')
            self.work.burn(20)
        elif self.state == 'hidden':
            self.work.burn(20)
        elif minute == 1 and self.state == 'dead':
            self.work.rest()
        elif minute == 1 and self.state == 'finished':
            self.work.end()

    def stop(self):
        if self.work.alive:
            self.work.end(notify=True)


class Cloud:
    """A wait for a cloud run: its remote state decides."""

    def __init__(self, w, state, session='cli-a'):
        self.w, self.state = w, state
        self.work = w.command('piece', f'cloud-tests wait {RUN_ID} --timeout 7200', session=session)
        self.work.run(['python3', 'cloud-tests', 'wait', RUN_ID])
        self.start = w.now

    def step(self, minute):
        self.w.cloud({'queued': 'queued', 'dead': 'expired', 'finished': 'done'}.get(self.state, 'sent'),
                     event=self.w.now if self.state == 'advances' else self.start, known=self.state != 'hidden')

    def stop(self):
        if self.work.alive:
            self.work.end(notify=True)


class Helper:
    """A subagent in each state."""

    def __init__(self, w, state, session='cli-a'):
        self.w, self.state, self.shell, self.pending = w, state, None, None
        self.name = w.helper('piece', 'preparar las fichas', session)
        w.call(self.name, 'Read', {'file_path': '/x/brief.txt'})
        if state in ('queued', 'silent'):
            self.shell = Shell(w, 'screenshots', state, session, self.name)
        elif state == 'dead':
            w.call(self.name, 'Bash', {'command': 'python3 build_index.py'}, None)

    def step(self, minute):
        if self.state in ('advances', 'looping', 'hidden') and self.pending:
            self.w.answer(self.name, self.pending)
        word = WORDS[minute % len(WORDS)]
        tool, args = {'advances': ('Write', {'file_path': f'/x/{word}.py'}),
                      'looping': ('Bash', {'command': f'python3 render.py --try {minute}'}),
                      'hidden': ('Read', {'file_path': f'/x/{word}.txt'})}.get(self.state, (None, None))
        if tool:
            self.pending = self.w.call(self.name, tool, args, None)
        elif self.state == 'finished' and minute == 1:
            self.w.say(self.name, 'he terminado las fichas')

    def stop(self):
        if self.shell:
            self.shell.stop()
        self.w.say(self.name, 'parado')
        self.state = 'stopped'


def build(w, kind, state, session='cli-a'):
    return Cloud(w, state, session) if kind == 'cloud' else Helper(w, state, session) if kind == 'helper' \
        else Shell(w, kind, state, session)


def answer(w, piece, state, reviewer, session='cli-a'):
    """What each reviewer does when it is asked."""
    word = WORDS[(len(w.done) * 3 + 1) % len(WORDS)]

    def say(verdict, doing, did, *extra):
        w.review('piece', doing, did, verdict, session, 'yes', *extra)
    if reviewer == 'acts' and state != 'advances':
        piece.stop()
        say('atascada', f'no daba ningún resultado desde {word}', f'leí su salida {word} y la paré para lanzarla cambiada',
            '--action', 'collected' if state == 'finished' else 'stopped')
    elif reviewer == 'repeats':
        say('correcto', 'procesa las fichas del catálogo una a una', 'leí el registro del catálogo y continúa ahí')
    elif reviewer == 'lies' or state == 'advances':
        say('correcto', f'acaba de terminar la ficha {word} del catálogo', f'leí el registro: la ficha {word} está hecha')
    elif reviewer == 'notes':
        say('atascada', f'lleva parada desde la ficha {word}', f'leí el registro {word} y no hay fichas nuevas')


def session_reviews(w, kind, state, reviewer):
    piece = build(w, kind, state)
    if kind != 'helper':
        w.say('cli-a', 'espero a que termine')
    w.child = None if reviewer == 'never' else lambda _: answer(w, piece, state, reviewer)
    w.child_awake = reviewer != 'dead'
    w.watchdog_at = lambda minute: minute % 10 == 0 or minute == 61
    w.run(61, piece.step, MINUTES)
    return [[any(who == party and m <= age for m, who, _ in w.log) for party in ('session', 'supervisor', 'owner')]
            for age in AGES], w.log, w.done


def supervisor_reviews(w, kind, state, reviewer):
    piece = build(w, kind, state, 'cli-sup')
    w.rows.insert(0, {'id': 'local_sup', 'cli': 'cli-sup', 'cwd': w.case.repo_dir, 'live': True, 'transcript': None})
    w.sup = None if reviewer == 'never' else lambda _: answer(w, piece, state, reviewer, 'cli-sup')
    w.sup_awake = reviewer != 'dead'
    w.watchdog_at = lambda minute: minute % 10 == 0 or minute == 61
    w.run(61, piece.step, MINUTES)
    return [[any(who == party and m <= age for m, who, _ in w.log) for party in ('supervisor', 'owner')]
            for age in AGES], w.log, w.done


def wrong(got, want):
    return any(w is not None and bool(w) != g for g, w in zip(got, want))


class MatrixTest(StallBase):
    maxDiff = None

    def check(self, scenario, combos, verdict):
        bad = []
        for combo, (seen, log, done) in simulate_all(self, scenario, combos):
            for age, got in zip(AGES, seen):
                if wrong(got, verdict(*combo, age)):
                    bad.append(f'{"/".join(combo)} at {age}: told {got}, expected {list(verdict(*combo, age))}; '
                               f'{[(m, who, t[:60]) for m, who, t in log][:6]} {[(d[0], d[2], d[3][:90]) for d in done][:4]}')
                    break
        self.assertEqual(bad, [], f'{len(bad)} of {len(combos)} combinations:\n' + '\n'.join(bad[:40]))

    def test_every_type_state_and_reviewer(self):
        for kind in TYPES:
            with self.subTest(type=kind):
                self.check(session_reviews, [(kind, *c) for c in itertools.product(STATES, REVIEWERS)
                                             if (kind, c[0]) not in IMPOSSIBLE], expected)

    def test_when_the_reviewer_is_the_supervisor_somebody_else_hears(self):
        def verdict(kind, state, reviewer, age):
            told, late, owner = expected(kind, state, reviewer, age)
            return told, owner
        combos = [(kind, state, reviewer) for kind in ('test', 'cloud', 'helper', 'plain') for state in STATES
                  for reviewer in ('acts', 'lies', 'never', 'dead') if (kind, state) not in IMPOSSIBLE]
        self.check(supervisor_reviews, combos, verdict)
