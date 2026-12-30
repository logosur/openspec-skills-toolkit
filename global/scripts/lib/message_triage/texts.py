"""What the session is told, in the language of the developer."""

COMMAND = '~/.claude/scripts/message-triage'
HEAD = '[message-triage]'
KINDS = {'direct': 'arreglo directo (propuesta: si hay que cambiar el producto, lo deciden los votos de 3 a 5 agentes)',
         'feature': 'feature (propuesta: lo deciden los votos de 3 a 5 agentes; se hidrata como cambio de OpenSpec)',
         'doubtful': 'una orden (de qué clase, en duda)'}
CAUSES = {'daily bound': 'se alcanzó el tope del día', 'reserve provider': 'hay un episodio del proveedor de reserva',
          'too many judges at once': 'hay demasiados juicios a la vez', 'cli missing': 'no encuentro el CLI',
          'not logged in': 'el CLI no tiene sesión iniciada', 'out of usage': 'no queda uso en la cuenta',
          'no answer in time': 'no contestó a tiempo'}


SHOW = ('Antes de trabajar, enséñale en hasta tres líneas lo que has entendido y tus dudas, y sigue sin esperar '
        'respuesta.')


def quote(stretches):
    return ', '.join(f'«{one[:300]}»' for one in stretches)


def how(mid):
    return (f'Es una orden: antes de cambiar nada escribe su versión hidratada con `{COMMAND} hydrate {mid}` (requisitos '
            f'que puedan fallar, cada uno con su comprobación, lo que no se pide y las dudas con lo que supones). Si no '
            f'la vas a hacer o no era una orden: `{COMMAND} reason {mid} --why "<motivo>"`. Sus palabras mandan sobre '
            f'cualquier versión.')


def about(message, say_cause=True):
    """The context for one message, as far as it is known."""
    doubt = ' (sin confirmar que sea suyo)' if message['sender'] == 'pending' else ''
    head = f'{HEAD} {message["id"]}{doubt}:'
    if message['going_on']:
        return f'{head} solo dice que sigas con lo aceptado: sigue, sin versión nueva.'
    if message.get('image_only'):
        return f'{head} solo una imagen. Cuenta como orden y su versión puede citar «image». {how(message["id"])}'
    if message['status'] == 'not-judged' or message['kind'] is None:
        cause = CAUSES.get(message['cause'], '') if say_cause else ''
        return f'{head} Sin juzgar{f" ({cause})" if cause else ""}: trátalo como una orden. {how(message["id"])}'
    if not message['order']:
        if message['confirmed']:
            return (f'{head} conversación. Nada en este mensaje es ninguna orden: contéstalo y no empieces ningún '
                    f'trabajo a partir de él.')
        return f'{head} parece conversación, sin confirmar todavía por el segundo modelo.'
    return (f'{head} {KINDS.get(message["kind"], KINDS["doubtful"])}. Piden algo: {quote(message["stretches"])}. '
            f'{how(message["id"])}')


def still_open(messages):
    listed = '; '.join(f'{one["id"]} {quote(one["stretches"])[:200]}' for one in messages)
    return (f'{HEAD} Siguen abiertas sin versión ni razón: {listed}. Se piden antes del siguiente cambio '
            f'(`{COMMAND} hydrate <id>` o `reason <id>`).')
