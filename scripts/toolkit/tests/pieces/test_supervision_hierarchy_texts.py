"""The text that a supervisor and its sessions read: what each role reads, how long it is and what it may not say (H23).

The first half runs the real `skill-lint` over throwaway skills. The second half reads the shipped texts.
"""
import json
import os
import re
import shutil

from scripts.toolkit.paths import REPO_ROOT
from scripts.toolkit.tests.pieces import test_supervisor_lock as sl

SKILL_DIR = REPO_ROOT / 'global/skills/supervisa-sesiones'
RETIRED = ('f1-f4.md', 'f6-f9.md', 'sesion-supervisada.md', 'subproyectos.md', 'anti-patrones.md', 'modo-publicar-primero.md')
RULES = ('desatencion-sin-preguntas.md', 'supervisor-decide-lo-documentado.md', 'despliegue-y-limites-duros.md',
         'cierre-con-todo-publicado.md', 'modelo-por-rol.md')


def flat(value):
    return ' '.join(value.split())


def read(*parts):
    return (REPO_ROOT.joinpath(*parts)).read_text(encoding='utf-8')


def reference(name):
    return flat((SKILL_DIR / 'reference' / name).read_text(encoding='utf-8'))


class LintTest(sl.Base):
    """`skill-lint` over an invented skill that is sound until each test breaks one thing."""

    def setUp(self):
        super().setUp()
        self.skill = os.path.join(self.mkdir('installed/skills'), 'supervisa-sesiones')
        os.makedirs(os.path.join(self.skill, 'reference'))
        config = json.loads(read('global/config/supervision.json'))
        anchors = config['skill_anchors'] + [config['guard_section']]
        self.put('SKILL.md', '---\nname: x\n---\n' + '\n\n'.join(anchors) + '\n')
        self.put('reference/cambios.md', 'nada\n')

    def put(self, name, text):
        with open(os.path.join(self.skill, name), 'w', encoding='utf-8') as handle:
            handle.write(text)

    def lint(self):
        return self.run_cli('skill-lint', env={'SUPERVISOR_SKILL_FILE': os.path.join(self.skill, 'SKILL.md'),
                                               'SUPERVISOR_LINT_ROOTS': self.skill})

    def assert_fails(self, *needles):
        result = self.lint()
        self.assertEqual(result.returncode, 1, result.stdout)
        for needle in needles:
            self.assertIn(needle, result.stdout)

    def assert_sound(self):
        result = self.lint()
        self.assertEqual(result.returncode, 0, result.stdout)

    def test_the_invented_skill_is_sound(self):
        self.assert_sound()

    def test_a_reference_over_its_limit(self):
        self.put('reference/raiz.md', 'x' * 14001)
        self.assert_fails('REFERENCE_TOO_LONG reference/raiz.md 14001', '14000')

    def test_what_a_role_reads(self):
        self.put('reference/raiz.md', 'x' * 13900)
        self.put('reference/arranque.md', 'x' * 19900)
        self.assert_sound()
        self.put('SKILL.md', 'x' * 16500)
        self.assert_fails('ROLE_READS_TOO_MUCH raíz', '50000')

    def test_the_whole_skill(self):
        for number in range(11):
            self.put(f'reference/extra-{number}.md', 'x' * 19000)
        self.assert_fails('SKILL_TOO_LONG', '205000')

    def test_a_link_to_a_reference_that_was_deleted_or_never_was(self):
        for name in RETIRED:
            with self.subTest(name=name):
                self.put('reference/raiz.md', f'Se lee `{name}`.\n')
                self.assert_fails(f'REFERENCE_RETIRED {name}')
        self.put('reference/raiz.md', 'Se lee `reference/no-existe.md`.\n')
        self.assert_fails('REFERENCE_MISSING reference/no-existe.md')
        # a file that a machine may add in its own overlay, and that the core names «if it is there»
        self.put('reference/raiz.md', 'Si existe `reference/politica-de-la-maquina.md`, se lee.\n')
        self.assert_sound()

    def test_what_may_not_be_said_of_every_supervisor(self):
        """Scenario: An old overlay."""
        for line in ('La supervisora nunca se archiva.',
                     'No se cierra ni se archiva.',
                     'La sesión de preguntas nunca se archiva.',
                     'La supervisora conserva su cerrojo al terminar\nel ciclo.',
                     'Cada supervisora se queda de guardia.',
                     'The supervisor session is never archived.',
                     'En un proyecto supervisado despliega solo la supervisora.',
                     'In a supervised project only the supervisor deploys.',
                     'Do not deploy: the supervisor does.',
                     'Integrar y desplegar es de la supervisora.'):
            with self.subTest(line=line):
                self.put('reference/raiz.md', line + '\n')
                self.assert_fails('STALE ')

    def test_the_same_said_of_the_root_passes(self):
        self.put('reference/raiz.md', 'La supervisora raíz conserva el cerrojo y se queda de guardia.\n'
                                      'Una supervisora de un ámbito no se queda de guardia.\n'
                                      'Una supervisora terminada se archiva.\n')
        self.assert_sound()

    def test_the_sentences_that_led_to_questions_nobody_needed(self):
        for line in ('Si él está escribiendo en tu sesión, le puedes preguntar allí.',
                     'Si te está escribiendo aquí, puedes preguntarle.',
                     'Le presentas cada decisión para confirmar, con «Confirmar» como opción recomendada.',
                     'Cierras con «¿Quieres modificar algo más?».',
                     'Pregunta con las opciones y la que recomiendas.',
                     'Cada decisión tomada en su nombre, con sus alternativas, para que la confirme.',
                     'Ese trabajo necesita una sesión con cometido.',
                     'Tras la segunda orden, toma tú el relevo del trabajo.',
                     'If the intent is ambiguous, ask the user once.'):
            with self.subTest(line=line):
                self.put('reference/raiz.md', line + '\n')
                self.assert_fails('STALE ')


class ShippedTextTest(sl.Base):
    """What the repository ships."""

    def lint_lines(self):
        copy = os.path.join(self.mkdir('installed/skills'), 'supervisa-sesiones')
        shutil.copytree(SKILL_DIR, copy)
        roots = os.pathsep.join([copy, *(str(REPO_ROOT / 'global/rules' / name) for name in RULES),
                                 str(REPO_ROOT / 'global/commands/supervisa-sesiones.md'),
                                 *(str(REPO_ROOT / tree / 'skills' / name) for tree in ('.claude', '.cursor')
                                   for name in ('run-spec', 'multiagente', 'cierra-sesion'))])
        return self.run_cli('skill-lint', env={'SUPERVISOR_SKILL_FILE': os.path.join(copy, 'SKILL.md'),
                                               'SUPERVISOR_LINT_ROOTS': roots}).stdout.splitlines()

    def test_every_file_is_sound(self):
        mine = [line for line in self.lint_lines()
                if not line.startswith(('SKILL_LINT', 'DEADLINES_WITHOUT_DETECTOR'))]
        self.assertEqual(mine, [])

    def test_the_questions_page_asks_only_what_is_admitted(self):
        body = reference('f5-decisiones.md')
        for needle in ('ask-queue decide', 'ask-queue page', 'unarchive_session', '$L closable', 'ask-queue asked',
                       'Sin ninguna, no hay tanda', *(f'| `{reason}` |' for reason in (
                           'authorization', 'datum', 'asked', 'radical', 'undetermined', 'cost'))):
            self.assertIn(needle, body)
        self.assertNotIn('decision:<asunto>', body)

    def test_the_retired_references_are_gone(self):
        self.assertEqual([name for name in RETIRED if (SKILL_DIR / 'reference' / name).exists()], [])

    def test_the_core_opens_with_the_purpose_and_then_the_hierarchy(self):
        body = read('global/skills/supervisa-sesiones/SKILL.md').split('\n---\n', 1)[1]
        self.assertEqual(re.findall(r'^## (.+)$', body, re.M)[:2],
                         ['Para qué estás: lo especificado se resuelve solo', 'Quién manda y quién hace'])
        table = [line for line in body.split('## Quién manda y quién hace', 1)[1].split('\n## ', 1)[0].splitlines()
                 if line.startswith('|')]
        self.assertEqual([c.strip() for c in table[0].strip('|').split('|')],
                         ['Papel', 'Responde ante', 'Su cometido', 'Termina cuando', 'La archiva', 'Lee'])
        for role in ('Raíz', 'Supervisora de un cometido', 'Apoyo', 'Subagente que lleva un cometido', 'Preguntas',
                     'Cierre e informes', 'Supervisora relevada', 'La que abrió él'):
            self.assertEqual(len([row for row in table if row.startswith(f'| **{role}**')]), 1, role)
        self.assertIn('supervisor-lock role', body)
        self.assertIn('reference/politica-de-la-maquina.md', body)

    def test_the_root_page_says_when_its_turn_may_not_end_and_what_to_launch(self):
        body = reference('raiz.md')
        for needle in ('mission open', 'mission list', 'mission step', 'mission wait', 'mission done', 'mission close',
                       'mission reopen', 'Mission: <id>', 'Mission: none', 'due:order', 'due:replace', 'NOMISSION',
                       'Tu turno no acaba', 'root-gate --report', 'ask-queue decide', 'archive_session',
                       '[rol de la sesión]', 'rol=…', 'docs/openspec/reuse.md'):
            self.assertIn(needle, body)

    def test_the_mission_page_takes_the_work_to_the_end(self):
        body = reference('cometido.md')
        for needle in ('supervisor-lock integrate', 'mission done', '--remaining', 'mission wait', 'mission show',
                       'supervisor-lock steps', 'ask-queue decide'):
            self.assertIn(needle, body)

    def test_no_file_says_that_a_scope_needs_its_own_supervisor(self):
        for path in [SKILL_DIR / 'SKILL.md', *(SKILL_DIR / 'reference').glob('*.md')]:
            self.assertNotIn('Supervisoras que faltan', path.read_text(encoding='utf-8'), path.name)

    def test_the_rules_send_to_one_definition(self):
        rule = flat(read('global/rules/desatencion-sin-preguntas.md'))
        for needle in ('hace falta su atención', 'de forma segura', '`authorization`', '`datum`', '`asked`', '`radical`',
                       '`undetermined`', 'ask-queue decide', 'Reanudar una sesión parada no se le pregunta'):
            self.assertIn(needle, rule)
        self.assertNotIn('`cost`', rule)          # a resume is never asked, so it is no admitted reason
        for name in RULES[1:4]:
            self.assertIn('desatencion-sin-preguntas.md', read('global/rules', name), name)

    def test_the_hard_limits_are_as_strict_as_before(self):
        rule = flat(read('global/rules/despliegue-y-limites-duros.md'))
        for needle in ('dinero', 'credenciales', 'reescribir historia', 'push --force', 'que no se puedan recuperar',
                       'Por defecto no se despliega nunca', 'el voto de un panel'):
            self.assertIn(needle, rule)


class BackgroundLimitsTest(sl.Base):
    """The mission of a session and the work it leaves in the background have a clock each: the texts say which one decides what."""

    def test_the_reload_page_gives_the_hierarchy_first(self):
        text = reference('cambios.md')
        entries = re.findall(r'## (2\d{3}-\d\d-\d\d: \S+ \S+ \S+ \S+ \S+)', text)
        self.assertIn('la raíz ya no ejecuta', entries[0])   # a scope hands over before it arms or reviews anything
        self.assertIn('Sustituye a todas las entradas anteriores a esa fecha', flat(text))
        self.assertIn('Las de esa misma fecha siguen debajo y sí se aplican', flat(text))

    def test_the_page_of_a_session_names_the_account_it_gives(self):
        text = flat(reference('cometido.md'))
        for piece in ('`tareas-en-segundo-plano.md`', 'desde los 30 minutos', 'a qué hora acaba', 'no para el reloj de una tarea'):
            self.assertIn(piece, text)

    def test_the_page_of_the_root_separates_the_two_clocks(self):
        text = flat(reference('raiz.md'))
        for piece in ('`TASKOVERDUE`', '`--decide`', 'no mueve el reloj del cometido', 'ni es una espera anotada', 'la firma otro agente'):
            self.assertIn(piece, text)
