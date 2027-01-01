"""A session that goes to another worktree takes its records to another folder (R0e): what was known of its helpers and of what
they launched goes with them, and nothing of it is told again."""
import json
import os

from scripts.toolkit.tests.pieces.background_world import simulate, simulate_all
from scripts.toolkit.tests.pieces.test_background_attacks import AttackBase, answers, both
from scripts.toolkit.tests.pieces.test_background_share import events

MOVES = {'stays': {}, 'once': {5: 'other'}, 'back': {5: 'other', 9: 'third', 12: ''}}


def state_of(w, change=None):
    path = os.path.join(w.case.env['SUPERVISOR_LOCK_HOME'], 'reviews', 'cli-a.bounded.json')
    with open(path) as fh:
        found = json.load(fh)
    if change:
        change(found)
        w.case.write(path, json.dumps(found))
    return found


def travels(w, moves, also=None):
    """What happens at each minute: the session goes where `moves` says, and then `also`."""
    folders = {name: w.worktree(f'{name}-{len(moves)}') for name in set(moves.values()) if name}

    def script(minute):
        if minute in moves:
            w.moves_to(folders.get(moves[minute], w.case.repo_dir))
        if also:
            also(minute)
    return script


def closes(w, *helpers):
    for helper in helpers:
        w.say(helper, 'hecho')
        w.meta(helper, finished=True)


class MovedFolderTest(AttackBase):
    def moved(self, scenario):
        """The same scenario without a change of folder, with one, and with two and back: what is told is the same."""
        found = {name: simulate_all(self, scenario, [(moves,)])[0][1] for name, moves in MOVES.items()}
        self.assertEqual(found['once'], found['stays'])
        self.assertEqual(found['back'], found['stays'])
        return found['stays']

    def test_r0_13_a_helper_that_had_ended(self):
        def scenario(w, moves):
            helpers = [w.helper(name, f'revisar {name}') for name in ('closed', 'flow')]
            refused = w.helper('refused', 'revisar refused')
            answers(w)

            def also(minute):
                if minute == 2:
                    closes(w, *helpers)
                    w.provider_error(refused, kind='invalid_request')
            w.run(50, travels(w, moves, also))
            state = state_of(w)
            return both(w, 'ayudante'), sorted(h['id'] for h in state['helpers'].values()), state['tasks'], len(events(w, 'ended'))
        told, helpers, tasks, ended = self.moved(scenario)
        self.assertEqual((helpers, tasks, ended), (['closed', 'flow', 'refused'], {}, 3))
        self.assertTrue(told[0])                # the one that failed, once for each of its notices and no more for the change

    def test_r0_13_a_helper_that_goes_on(self):
        def scenario(w, moves):
            goes, fails = w.helper('goes', 'comparar las capturas'), w.helper('fails', 'comparar los textos')
            for helper in (goes, fails):
                w.call(helper, 'Bash', {'command': 'python3 x.py'}, None)
            answers(w)

            def also(minute):
                if minute == 20:
                    w.provider_error(fails, kind='invalid_request')
                if minute == 40:
                    closes(w, goes)
            w.run(60, travels(w, moves, also))
            return both(w, 'ayudante goes'), both(w, 'ayudante fails'), [(e['id'], e['how']) for e in events(w, 'ended')]
        goes, fails, ended = self.moved(scenario)
        self.assertEqual((goes[0][0], ended), (15, [('fails', 'unhealed'), ('goes', 'result')]), fails)

    def test_r0_13_a_command_of_a_helper(self):
        def scenario(w, moves):
            helper = w.helper('owner', 'comparar las capturas')
            works = [w.command(name, f'python3 {name}.py', thread=helper).run() for name in ('ends', 'dies')]
            w.command('wait', 'sleep 3000', thread=helper).run()
            w.say('cli-a', 'espero')

            def also(minute):
                if minute == 8:
                    works[0].end(notify=True)
                if minute == 18:
                    works[1].end()
            w.run(25, travels(w, moves, also))
            state = state_of(w)
            parents = {os.path.basename(t['parent']) for t in state['tasks'].values() if t['type'] == 'command'}
            return [both(w, f'orden {n}') for n in ('ends', 'dies', 'wait')], sorted(parents), \
                [(e['id'], e['how']) for e in events(w, 'ended')]
        told, parents, ended = self.moved(scenario)
        self.assertEqual((parents, ended[0]), (['agent-owner.jsonl'], ('ends', 'result')), told)

    def test_r0_13_a_command_of_the_session(self):
        """The call that launched it is kept with the place of its thread, which is the record of the session."""
        def scenario(w, moves):
            works = [w.command(name, f'python3 {name}.py').run() for name in ('ends', 'goes')]
            w.say('cli-a', 'espero')
            w.run(16, travels(w, moves, lambda minute: works[0].end(notify=True) if minute == 13 else None))
            tasks = state_of(w)['tasks']
            return {name: (t['parent'], bool(t['turn'])) for name, t in tasks.items()}, both(w, 'orden'), [(e['id'], e['how']) for e in events(w, 'ended')]
        tasks, _, ended = self.moved(scenario)
        self.assertEqual((tasks, [e[0] for e in ended]), ({'goes': ('', False)}, ['ends']))

    def test_r0_13_the_minutes_of_a_wait_go_on(self):
        """A wait that gave nothing leaves its minutes to the next one of the same thread, which is the same helper."""
        def scenario(w, moves):
            helper = w.helper('owner', 'comparar las capturas')
            first = w.command('first', 'sleep 900; cat first.txt', thread=helper).run()
            w.say('cli-a', 'espero')

            def also(minute):
                if minute == 4:
                    first.end(said='')
                if minute == 6:
                    w.command('second', 'sleep 900; cat second.txt', thread=helper).run()
            w.run(14, travels(w, moves, also))
            reviews = os.path.join(w.case.env['SUPERVISOR_LOCK_HOME'], 'reviews')
            name = next(n for n in os.listdir(reviews) if n.startswith('goals-') and n.endswith('.json'))
            with open(os.path.join(reviews, name)) as fh:
                goals = json.load(fh)['goals']
            return [(e['id'], e['how']) for e in events(w, 'ended')], \
                sorted((goal.split()[-1], [round(c['seconds'] / 60) for c in e['cuts']]) for goal, e in goals.items() if 'sleep' in goal)
        self.assertEqual(self.moved(scenario), ([('first', 'neither')], [('first.txt', []), ('second.txt', [4])]))

    def test_r0_13_the_earlier_review(self):
        """The review that speaks while these limits only record knows a command of a helper as part of it."""
        def scenario(w, moves):
            helper = w.helper('owner', 'comparar las capturas')
            w.command('runs', 'python3 runs.py', thread=helper).run()
            origins, found = {}, []

            def also(minute):
                cwd = w.rows[0]['cwd']
                tasks = w.reviews.tasks_of('cli-a', cwd, w.now, w.reviews.stalls.Machine(), origins)
                found.append([(t['type'], len(t['commands'])) for t in tasks])
            w.run(14, travels(w, moves, also))
            return found
        self.assertEqual(self.moved(scenario), [[('agent', 1)]] * 15)

    def test_r0_14_a_record_that_is_really_lost(self):
        def scenario(w, moves):
            for name in ('lost', 'closed'):
                w.call(w.helper(name, f'revisar {name}'), 'Bash', {'command': 'python3 x.py'}, None)
            answers(w)

            def also(minute):
                if minute == 3:
                    closes(w, 'cli-a/subagents/agent-closed')
                if minute == 5:
                    os.unlink(w.transcript('cli-a/subagents/agent-lost'))
            w.run(30, travels(w, moves, also))
            return both(w, 'ayudante lost'), both(w, 'ayudante closed'), 'no se puede leer' in w.text('session', 15)
        self.assertEqual(self.moved(scenario), (([15, 20], [30]), ([], []), True))

    def test_r0_15_what_was_already_written_heals(self):
        """The helpers that ended before the change are in the table twice and told as live: the next look takes them out."""
        def scenario(w):
            helpers = [w.helper(name, f'revisar {name}') for name in ('closed', 'refused')]
            kept = {}

            def script(minute):
                if minute == 1:
                    kept.update(json.loads(json.dumps(state_of(w)['tasks'])))
                if minute == 2:
                    closes(w, helpers[0])
                    w.provider_error(helpers[1], kind='invalid_request')
                if minute == 5:
                    old = {name: w.transcript(name) for name in helpers}
                    w.moves_to(w.worktree('other'))
                    w.look()
                    w.log.clear()

                    def fault(state):
                        for name in helpers:
                            mine = state['helpers'][w.transcript(name)]
                            state['helpers'][old[name]] = dict(mine, read=0, done=False)
                            state['tasks'][mine['id']] = dict(kept[mine['id']], path=old[name], looked=w.now)
                    state_of(w, fault)
            w.run(50, script)
            state = state_of(w)
            return w.log, state['tasks'], sorted(h['id'] for h in state['helpers'].values()), len(events(w, 'ended')), \
                [e['how'] for e in events(w, 'case')]
        log, tasks, helpers, ended, cases = simulate(self, scenario)
        self.assertEqual((tasks, helpers, ended, cases), ({}, ['closed', 'refused'], 2, ['unhealed']))
        self.assertEqual([text for _, _, text in log if 'closed' in text], [])
