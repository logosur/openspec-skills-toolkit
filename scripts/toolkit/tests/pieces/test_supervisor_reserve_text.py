"""The shipped text of the reserve mode (supervisor-fallback-relay, section 8): what the supervisor is told to do on
each wake of an episode, and that the text names no provider and no fixed threshold. Only files are read."""
import re
import unittest

from scripts.toolkit.paths import REPO_ROOT

SKILL_DIR = REPO_ROOT / 'global/skills/supervisa-sesiones'
REFERENCE = SKILL_DIR / 'reference/modo-reserva.md'
RULE = REPO_ROOT / 'global/rules/proveedor-de-reserva.md'
MODULE = REPO_ROOT / 'global/modules/provider-fallback.yaml'
# The size of SKILL.md before the row of the reserve mode was rewritten (the core must not grow: spec, «The core does
# not grow»); the previous row named a provider and a percentage.
CORE_MAX_BYTES = 13921
PROVIDER_NAMES = ('kimi', 'ollama', 'moonshot')


def read(path):
    with open(path, encoding='utf-8') as handle:
        return handle.read()


def section(text, heading):
    """The text of the section whose heading starts with `heading`, up to the next heading of any level."""
    match = re.search(r'(^|\n)(#{1,6} ' + re.escape(heading) + r'[^\n]*)\n(.*?)(?=\n#{1,6} |\Z)', text, re.S)
    if not match:
        raise AssertionError(f'no section starts with {heading!r}')
    return match.group(3)


class ReserveReferenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text = read(REFERENCE)

    def test_each_wake_has_an_entry(self):
        table = section(self.text, 'Las señales')
        for wake in ('`FALLBACK <episodio>', '`FALLBACK_RUN <id> done`', '`FALLBACK_RUN <id> failed`',
                     '`FALLBACK_RUN <id> pending credit_refused`', '`FALLBACK_END <episodio>', '`SKILL_CHANGED`'):
            with self.subTest(wake=wake):
                self.assertRegex(table, r'\| ' + re.escape(wake) + r'.*\| .+ \|')
        # the hand-off has its four steps: the budget, one brief per piece, busy sessions left alone, re-arm and end
        handoff = section(self.text, 'Entregar: `FALLBACK`')
        steps = {int(number): body for number, body in re.findall(r'(?m)^(\d)\. (.*?)(?=^\d\. |\Z)', handoff, re.S)}
        self.assertEqual(sorted(steps), [1, 2, 3, 4])
        for number, step in ((1, 'handoff_max_calls'), (2, 'fallback-mode run add'), (3, 'Nada se corta a medias'),
                             (4, 'Rearma el vigilante y termina el turno')):
            with self.subTest(step=number):
                self.assertIn(step, steps[number])

    def test_no_subagent_or_session_in_the_hand_off(self):
        handoff = section(self.text, 'Entregar: `FALLBACK`')
        for tool in ('`Agent`', '`Task`', 'start_session', 'spawn_task', 'SendMessage', 'SendUserMessage'):
            self.assertNotIn(tool, handoff)
        self.assertRegex(handoff, r'(?i)no en subagentes ni en sesiones nuevas')

    def test_a_finished_run_is_checked_before_it_is_integrated(self):
        done = section(self.text, 'Una ejecución terminada')
        lower = done.lower()
        self.assertIn('fallback-mode run result <id> --json', done)
        self.assertRegex(done, r'(?i)encola el brief siguiente de esa pieza')   # the next brief of the piece
        # design D17.1 and D17.6: nothing of the run feeds anything automatic before the review, and then in order:
        # review as data, fast-forward, push, the cloud check, the next brief
        self.assertRegex(done, r'no alimenta nada automático hasta que la supervisora lo revisa')
        order = [lower.index(step) for step in ('revisa solo como datos', 'adelanta la rama', 'publícala',
                                                'cloud-tests', 'encola el brief siguiente')]
        self.assertEqual(order, sorted(order), order)
        self.assertIn('nunca un checkout', lower)
        self.assertIn('push --mirror', done)
        self.assertIn('--no-ext-diff --no-textconv', done)
        self.assertIn('fallback-mode run commits <id>', done)
        self.assertIn('quarantine_ref', done)
        self.assertIn('review_paths', done)
        self.assertRegex(done, r'el lanzador nunca publica')
        self.assertRegex(done, r'nunca\s+en local sin sandbox')
        self.assertRegex(done, r'nunca de la\s+cuarentena de otro')   # each run starts from the published branch
        self.assertIn('[relay-review <id>]', done)   # the one marked review

    def test_the_failed_run_and_the_run_held_for_credit(self):
        failed = section(self.text, 'Una ejecución que no llegó')
        self.assertIn('fallback-mode run logs <id>', failed)
        self.assertRegex(failed, r'(?i)decide con lo documentado')
        self.assertRegex(failed, r'(?i)anota la decisión provisional')
        self.assertRegex(failed, r'(?i)panel .* espera al final del episodio')
        table = section(self.text, 'Las señales')
        self.assertRegex(table, r'`FALLBACK_RUN <id> pending credit_refused`[^\n]*no se lanza nada en el plan')

    def test_the_spend_rules(self):
        still = section(self.text, 'Qué sigue haciendo la supervisora y qué no')
        spent = section(self.text, 'El gasto del plan')
        self.assertRegex(still, r'(?im)^\s*\- \*\*No usa\*\* asesor, subagentes, sesiones nuevas ni mensajes')
        self.assertIn('no se lee ninguna transcripción', self.text)
        self.assertIn('De un registro lee solo el final', still)
        self.assertRegex(still, r'(?i)conserva su modelo')
        # the billed-turn line of the report while the signal says paid=on
        self.assertIn('`paid=on`', spent)
        self.assertRegex(spent, r'(?i)cada informe de estado lleva una línea con las cifras de la señal')
        # only the reserve signals and the skill-change notice wake it
        self.assertRegex(section(self.text, 'Las señales'), r'(?i)solo la despiertan las señales de esta tabla y el '
                                                              r'aviso de que cambió la skill')

    def test_the_threshold_is_not_in_the_text(self):
        self.assertNotRegex(self.text, r'\d+\s?%')
        self.assertIn('`threshold_pct_by_window`', self.text)
        self.assertIn('`fallback-mode status`', self.text)
        self.assertNotIn('Procedimiento manual', self.text)
        core = read(SKILL_DIR / 'SKILL.md')
        self.assertNotRegex(core, r'(?i)reserva[^\n]*\d+\s?%')

    def test_no_provider_name_outside_an_example(self):
        # a provider name may appear only in a sentence that marks it as an example («ejemplo»)
        for path in (SKILL_DIR / 'SKILL.md', REFERENCE, SKILL_DIR / 'reference/vigilancia.md', RULE, MODULE):
            with self.subTest(path=str(path.relative_to(REPO_ROOT))):
                for number, line in enumerate(read(path).splitlines(), 1):
                    for name in PROVIDER_NAMES:
                        if re.search(name, line, re.I):
                            self.assertRegex(line, r'(?i)ejemplo', f'{path}:{number} names a provider')

    def test_the_core_does_not_grow(self):
        self.assertLessEqual(len(read(SKILL_DIR / 'SKILL.md').encode('utf-8')), CORE_MAX_BYTES)


class ReserveChangeLogTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.log = read(SKILL_DIR / 'reference/cambios.md')

    def reserve_entry(self):
        # the reserve-mode entry by its title, not by its position: newer entries go above it
        entries = re.finditer(r'\n## (20[0-9]{2}-[0-9]{2}-[0-9]{2}[^\n]*)\n(.*?)(?=\n## |\Z)', self.log, re.S)
        for match in entries:
            if 'modo reserva' in match.group(1).lower():
                return match.group(1), match.group(2)
        self.fail('no dated entry of cambios.md has «modo reserva» in its title')

    def test_the_entry_exists(self):
        title, body = self.reserve_entry()
        self.assertIn('modo reserva', title.lower())
        self.assertIn('`modo-reserva.md`', body)   # read the reserve reference again
        self.assertRegex(body, r'(?i)para el vigilante .* rearma uno nuevo')   # stop and re-arm the watcher once
        self.assertRegex(body, r'(?i)no hagas nada más en este turno')   # and nothing else

    def test_a_paused_project_only_reloads(self):
        _, body = self.reserve_entry()
        start = body.index('**Proyecto en pausa:**')
        paused = body[start:]
        self.assertRegex(paused, r'(?i)^\*\*Proyecto en pausa:\*\* solo recargas')
        self.assertIn('--skill-seen', paused)
        self.assertRegex(paused, r'(?i)rearma tu vigilante')
        self.assertRegex(paused, r'(?i)no reanudas el trabajo, no abres ni\s+escribes a ninguna sesión y no tocas las '
                                 r'rutinas')


if __name__ == '__main__':
    unittest.main()
