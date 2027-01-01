"""Whether an answer about a piece of work is true (R5 to R8)."""
import re

from .. import settings, util
from . import limits

GENERIC = set('''sigue siguen seguir en marcha trabajando trabaja trabajo ok vale bien todo toda correcto correcta esta estan
haciendo hace lo que debe normal avanza avanzando progresa activo activa tarea task ayudante agente proceso orden comando
de del la el los las un una su sus se con por para es son va y a sin problema problemas nada mas aun still running run
working works work fine good done doing its the is are it to of and on no issue issues progress normally expected revisado
revisada comprobado comprobada mirado visto checked reviewed looked at'''.split())


def words(text):
    plain = text.lower().translate(str.maketrans('áéíóúüñ', 'aeiouun'))
    return [w for w in re.findall(r'[^\W_]{2,}', plain) if w not in GENERIC]


def vague(text):
    """True for a text that says nothing about the task: too short, or only made of words that fit any task."""
    return len(text.strip()) < 25 or len(set(words(text))) < 4


def badly_written(args, texts):
    """Why a review is not well formed, or ''. `texts` are the marks of those already used for this work."""
    if not all((args.doing, args.as_ordered, args.verdict, args.did)):
        return 'faltan datos: hacen falta --doing, --as-ordered, --verdict y --did'
    for name, text in (('--doing', args.doing), ('--did', args.did)):
        if vague(text):
            return (f'{name} no dice nada concreto: nombra el paso, el fichero, la orden o la respuesta que has visto, con '
                    f'palabras que solo sirvan para esta tarea')
    if mark(args) in texts:
        return 'es el mismo texto que el de una revisión anterior: di qué has comprobado esta vez'
    if args.verdict == 'correcto' and args.as_ordered == 'no':
        return 'si no hace lo que encargaste, el veredicto no puede ser «correcto»'
    return ''


def mark(args):
    """What tells whether a text was used before."""
    return ' '.join(words(args.doing) + ['/'] + words(args.did))[:600]


def untrue(clock, view, seen, loop, gone, now):
    """Why `correcto` is not true of this work, compared with what the machine measured, or '' (R5). `seen` is the
    measure of its progress, `loop` what it repeats and `gone` whether its processes are gone."""
    advanced, served = seen.get('advanced') or 0, view['mode'] == 'service'
    if view['aside']:
        return ''
    if view['old'] and not view.get('allowed'):
        return (f'lleva {util.span(view["counted"])}, más de lo que se puede aprobar: llévala a la nube, párala y rehazla de '
                'otra forma, o registra una salida')
    if loop:
        return loop
    if gone:
        return 'sus procesos ya no existen: lee su salida y relánzala o di que no hace falta'
    if view.get('allowed'):
        return ''                   # somebody with the right to say so let it go on until that hour (R16e)
    if not served and clock.get('reviewed') and advanced <= clock['reviewed']:
        return 'el programa no ha medido ningún avance desde la revisión anterior (actividad no es avance)'
    if view['past'] and (served or now - advanced > settings.TASK_REVIEW_MIN * 60):
        return (f'{limits.why_past(view)} y una respuesta no lo alarga: llévala a la nube, '
                'párala y rehazla de otra forma, o registra una salida')
    return ''
