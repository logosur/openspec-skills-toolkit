"""Second refutation of the limits of background work: the cases that broke it, kept as tests."""
import os

from scripts.toolkit.tests.pieces.background_world import WORDS, simulate, unreadable
from scripts.toolkit.tests.pieces.test_background_replays import ReplayBase, answering

DAY = 86400
# twelve hours, minute by minute for the first two and a half and then every five
NIGHT = list(range(0, 151)) + list(range(155, 721, 5))
REASON = 'leí sus tres últimas capturas y el listado: quedan dos pantallas del lote de comparación'


def heard(w):
    """Who was told anything at all."""
    return sorted({party for _, party, _ in w.log})


def justified(w, task, ahead):
    """The supervisor says `justified` for `ahead` minutes the first time it is told of `task`, and again when told."""
    answers = []

    def supervisor(lines):
        if not any(task in line for line in lines):
            return
        os.environ['CLAUDE_CODE_SESSION_ID'] = 'cli-sup'
        code, _ = w.cli_call('review', '--session', 'cli-a', '--dir', w.case.repo_dir, '--task', task, '--decide',
                             'justified', '--reason', REASON, '--until', w.case_time(w.minute + ahead))
        os.environ['CLAUDE_CODE_SESSION_ID'] = 'cli-a'
        answers.append((w.minute, code))
    w.sup = supervisor
    return answers


def long_work(w):
    """A healthy command past 120 minutes, which prints what it does."""
    work = w.command('shots', 'bash capture_all.sh', 'screenshots').run()
    answering(w, 'shots')
    w.say('cli-a', 'espero')
    return lambda m: m and work.append(work.output, f'shot {m} {WORDS[m % len(WORDS)]}')


class StaleRecordsFolderTest(ReplayBase):
    """`reviews/` holds a folder since the limits keep their records there, and `sweep` removes what is old with
    `unlink`. Its date only moves when a file is born in it, so after two days in which nobody looked, the watcher of
    every session dies before it looks: no text, exit 0, nothing told."""

    def test_the_sweep_survives_a_records_folder_nobody_touched_for_three_days(self):
        def scenario(w):
            reviews = os.path.join(w.case.env['SUPERVISOR_LOCK_HOME'], 'reviews')
            records, stale = os.path.join(reviews, 'limits'), os.path.join(reviews, 'gone-session.json')
            os.makedirs(records, exist_ok=True)
            with open(stale, 'w') as fh:
                fh.write('{}')
            for path in (records, stale):
                os.utime(path, (w.now - 3 * DAY, w.now - 3 * DAY))
            try:
                w.reviews.sweep(w.now)
            except OSError as error:
                return type(error).__name__, os.path.isdir(records), os.path.exists(stale)
            return '', os.path.isdir(records), os.path.exists(stale)

        self.assertEqual(self.replay(scenario), ('', True, False))


class NobodyIsToldTest(ReplayBase):
    """As installed: the check of the records has not passed. The machine runs its watchdog every 10 minutes (`w.timer`)."""

    def test_a_detached_loop_past_the_age_of_a_service_is_told_to_someone(self):
        """At the age of a service, 240 minutes, by decision of the one who orders this work, and not at 120."""
        def scenario(w):
            w.call('cli-a', 'Bash', {'command': 'nohup bash -c "while true; do sleep 60; done" &'}, 'ok')
            w.loose(['bash', '-c', 'while true; do sleep 60; done'])
            w.say('cli-a', 'espero')
            w.run(0, minutes=NIGHT)
            return heard(w), min(w.told('session'), default=None)

        self.assertEqual(simulate(self, scenario, speaks=False), (['session', 'supervisor'], 240))

    def test_the_command_of_a_dead_session_without_a_supervisor_is_told_to_someone(self):
        """Of 30 minutes, and of a session that died by itself: any other cut is a line of the periodic report, by decision of the
        one who orders this work (`OwnerTest`, R16.33)."""
        def scenario(w):
            w.command('build', 'python3 build.py', ['python3', 'build.py']).run()
            w.unsupervised()
            w.timer = True
            w.say('cli-a', 'espero')
            w.run(0, lambda m: m == 30 and w.die(alone=True), NIGHT)
            return heard(w)

        self.assertNotEqual(simulate(self, scenario, speaks=False), [])

    def test_the_hung_command_of_a_supervisor_reaches_someone_above_it_within_twelve_hours(self):
        def scenario(w):
            w.command('build', 'python3 build.py', ['python3', 'build.py'], session='cli-sup').run()
            w.say('cli-sup', 'espero')
            told, w.timer, w.child_awake = 0, True, False
            for minute in NIGHT:
                w.now = w.case.now = w.start + minute * 60
                os.environ['CLAUDE_CODE_SESSION_ID'] = 'cli-sup'
                told += bool(w.reviews.due_now('cli-sup', w.case.repo_dir, True, w.now, w.reviews.stalls.Machine())[1])
                w.look()
            return told > 0, w.told('owner') != []

        self.assertEqual(simulate(self, scenario, speaks=False), (True, True))


class HealthyWorkTest(ReplayBase):

    def test_work_the_supervisor_justified_does_not_keep_waking_its_session(self):
        """The question every 15 minutes stays, as the contract of the owner says; what it asks can be answered, and it names
        the hour and never says to cut the work."""
        def scenario(w):
            script = long_work(w)
            answers = justified(w, 'shots', 180)
            w.run(300, script)
            def covered(minute):                                   # a later hour is given after the session was asked
                return minute >= 135 and any(not code and m < minute < m + 180 for m, code in answers)
            woken = [m for m in w.told('session') if covered(m)]
            refused = [m for m, _, code, _ in w.done if code and covered(m)]
            texts = [w.text('session', m) for m in woken]
            return refused, [t for t in texts if 'córtala' in t], [t for t in texts if 'dijo que siga hasta las' not in t]

        self.assertEqual(simulate(self, scenario, speaks=False), ([], [], []))

    def test_with_the_check_passed_the_supervisor_is_not_told_again_before_the_hour_it_gave(self):
        def scenario(w):
            script = long_work(w)
            answers = justified(w, 'shots', 180)
            w.run(300, script)
            return [m for m, code in answers if not code]

        self.assertLessEqual(len(simulate(self, scenario, speaks=True)), 3)


class StillOpenFromTheFirstRefutationTest(ReplayBase):
    """As installed: two breakages of the first delivery that only hold with the check of the records passed."""

    def test_a_transcript_the_session_cannot_read_does_not_end_the_look_of_its_other_work(self):
        def scenario(w):
            helper = w.helper('h1', 'implement it')
            w.call(helper, 'Bash', {'command': 'python3 build.py'}, None)
            w.command('crawl', 'python3 crawl.py').run()
            w.say('cli-a', 'espero')
            w.run(5)
            path = os.path.join(w.transcript('cli-a')[:-len('.jsonl')], 'subagents', 'agent-h1.jsonl')
            unreadable(path)
            w.now = w.case.now = w.start + 20 * 60
            try:
                text = w.reviews.due_now('cli-a', w.case.repo_dir, True, w.now, w.reviews.stalls.Machine())[1]
            except OSError as error:
                return type(error).__name__
            return 'told of the command' if 'crawl' in text else text[:200]

        self.assertEqual(simulate(self, scenario, speaks=False), 'told of the command')

    def test_the_open_case_of_a_dead_session_is_still_told_after_two_days_with_the_machine_off(self):
        def scenario(w):
            w.command('build', 'python3 build.py', 'screenshots').run()
            w.run(60, lambda m: m == 10 and w.die())
            before = w.told('supervisor')
            reviews = os.path.join(w.case.env['SUPERVISOR_LOCK_HOME'], 'reviews')
            for name in os.listdir(reviews):                       # every file is as old as the last poll
                os.utime(os.path.join(reviews, name), (w.now, w.now))
            records = os.path.join(reviews, 'limits')              # step over the folder that stops the sweep
            os.utime(records, (w.start + 60 * 3600,) * 2)
            w.now = w.case.now = w.start + 50 * 3600
            w.reviews.sweep(w.now)
            w.run(0, minutes=[50 * 60 + n for n in range(1, 91)])
            return bool(before), len(w.told('supervisor')) > len(before)

        self.assertEqual(simulate(self, scenario, speaks=False), (True, True))
