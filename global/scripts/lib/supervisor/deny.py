"""The texts with which the gate denies a question.

What the session reads is short: first what to do, then why. The whole text, when there is more, goes to a file of the gate
that the short one names (`told`): most denials need none of it, and a session read two thousand characters for each."""
import json
import math
import os

from . import ask_gate, interruptions, question_text, session_roles, settings, subprojects

PANEL_SKILL = '~/.claude/skills/panel-de-decision/SKILL.md'
UNATTENDED_RULE = '~/.claude/rules/desatencion-sin-preguntas.md'   # the one definition of when he is interrupted
REASON_TEST = ('Al desarrollador se le interrumpe solo cuando hace falta su atención y ni tú ni tus subagentes podéis saber '
               f'si se puede seguir sin riesgo ({UNATTENDED_RULE}). El miedo a equivocarte no es un motivo, y que esté '
               'delante tampoco. ')


def _deny(reason, short=''):
    """The deny json. `short`: what `told` leaves of the text, which then goes whole to the detail."""
    out = {'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny', 'permissionDecisionReason': reason}}
    return json.dumps({**out, 'short': short} if short else out)


def told(out, session):
    """The deny json as the session receives it: the short text and the command that prints the whole one. The whole one
    stays when it cannot be kept in a file."""
    said = json.loads(out) if out else {}
    short = said.pop('short', None)
    if not short:
        return out
    spec = said['hookSpecificOutput']
    path = os.path.join(ask_gate.ask_gate_dir(), 'why', os.path.basename(str(session or 'unknown'))[:40] + '.txt')
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, 'w', encoding='utf-8') as fh:
            fh.write(spec['permissionDecisionReason'] + '\n')
    except OSError:
        return json.dumps(said)
    spec['permissionDecisionReason'] = f'{short} Detalle: `cat {path}`'
    return json.dumps(said)


def _record():
    return f'`{interruptions.RECORD}`'      # read when it is used: the two modules load each other


def _decide():
    return ('decide esta sesión: primero lo escrito (su orden, las reglas del proyecto, el registro de decisiones) y, si no lo zanja, el '
            f'panel de {PANEL_SKILL}. Aplica lo decidido, anótalo con {_record()} y sigue')


KEEP = 'Déjala en la cola con su valor por defecto y sigue con lo que no dependa de ella'


def deny_reason(code, wrong, card=False, lock=None):
    """Deny json of a question that `ask-queue` has not admitted (`code` and `wrong` come from `interruptions.judge`, or the
    code is `error`). `card`: it is the closing card. `lock`: the one of the supervisor of this session, if it has one."""
    if code == 'error':
        return _deny(f'Aplica la opción por defecto (la que mejor se deshace; en un límite duro, no hacerlo), anótala con {_record()} y '
                     f'sigue. No se ha podido comprobar si esta pregunta le toca al desarrollador ({wrong}), y un fallo nunca '
                     'abre un diálogo: la pregunta y el error quedan en el registro del control. Si de verdad le necesita, '
                     'déjala en la cola con `~/.claude/scripts/ask-queue add`.')
    if code == 'card-repeated':
        return _deny('Haz el paso siguiente que no dependa de ella, o termina el turno solo con el resumen, sin pregunta ni '
                     f'botones: {wrong}. Su valor por defecto sigue aplicado.')
    if code == 'recommended':
        return _deny(f'Aplica esa opción, anótala con `{interruptions.RECORD}` y sigue: esta pregunta {wrong}.')
    if code == 'queue-order':
        return _deny(f'Deja el trabajo en su sitio y sigue con lo demás: esta pregunta {wrong}.')
    if code == 'unsigned':
        return _deny(f'Sigue con lo que no dependa de ella: quien pregunta no decide solo que esta pregunta le toca a él, y la tiene que '
                     f'firmar otro agente ({wrong}). {"La firma la supervisora, que ya la ve en su ronda" if lock else "Lanza un subagente que lea la entrada entera y la firme o la decida"}: '
                     f'`~/.claude/scripts/ask-queue sign <id>` le enseña la entrada y el criterio. Firmada, el mismo diálogo se abre.')
    if code == 'notice':
        return _deny(f'Repite el mismo diálogo con esta frase junto a la pregunta, tal cual: «{question_text.UNREAD_NOTICE}». Se le enseña '
                     f'sin la firma de otro agente ({wrong}), y él tiene que saberlo.')
    if code == 'options':
        return _deny(f'Repite el diálogo con las opciones firmadas, tal cual, y como mucho su valor por defecto y «{interruptions.LATER}»: '
                     f'{wrong}. Deja vacía la `description` que no esté en la firma. Para cambiarlas, antes `~/.claude/scripts/ask-queue '
                     'reword <id> --option "…" --option "…"`, que pide otra firma.')
    if code == 'unlike':
        return _deny(f'Repite el diálogo con el texto de la entrada, letra por letra, y su línea «Mientras tanto: …»: {wrong}. Si ese texto '
                     'no se entiende sin haber seguido la sesión, escríbelo antes de nuevo con `~/.claude/scripts/ask-queue reword <id> '
                     '--question …`, que pide otra firma. Un asunto distinto es otra entrada.')
    where = 'con «[<id>]» en el texto de `ask`' if card else 'con «ask-queue:<id>» en metadata.source'
    boss = ''
    if isinstance(lock, dict):
        boss = (f' Lo que no puedas decidir va a decisiones_abiertas de tu informe a la supervisora '
                f'«{lock.get("title") or lock.get("session_id") or "de este proyecto"}», con lo que aplicas mientras tanto.')
    end = ' Para terminar el turno, haz el paso siguiente o deja solo el resumen, sin `ask` ni `actions`.' if card else ''
    add = '`~/.claude/scripts/ask-queue add --reason authorization|datum|asked|radical|undetermined|cost --tried … --default-kind …`'
    return _deny(f'Pregunta sin un motivo admitido: {wrong}. {REASON_TEST}Por eso, {_decide()}.{boss} Solo si es una autorización '
                 'que una regla o un control le reserva, un dato que solo tiene él, algo que pidió elegir, un rumbo radical, '
                 'algo que un panel no pudo determinar o una reanudación cara, regístrala con `~/.claude/scripts/ask-queue add '
                 '--project "$PWD" --question … --default … --default-kind not-done|gap|as-is-without-publishing --why … --blocks … --reason '
                 'authorization|datum|asked|radical|undetermined|cost --tried …` y su prueba (si falta algo, dice qué campo), '
                 f'y repite la pregunta {where}: se abre en el acto. Repetirla igual no la abre.{end}',
                 f'D{_decide()[1:]}.{boss}{end} Pregunta sin un motivo admitido: {wrong}. Solo si le toca a él, '
                 f'regístrala con {add} y repítela {where}.')


REPEAT = ('Si su último mensaje aquí pide que se le pregunte, repítela. Si no es una pregunta para él (retórica, una cita), '
          'termina igual.')


def prose_reason():
    """Why the turn of a session without a supervisor does not end on a question."""
    return (f'Tu mensaje final termina en una pregunta que no consta que le toque al desarrollador ({UNATTENDED_RULE}): dile la '
            f'lectura que tomas y sigue con el trabajo. Si es una duda, {_decide()}. Si solo la puede contestar él, regístrala con '
            f'`~/.claude/scripts/ask-queue add` y dilo. {REPEAT}')


def supervised_prose_reason(lock):
    """The same for a session with a supervisor: nobody waits for him there, whatever the question is."""
    who = lock.get('title') or lock.get('session_id') or 'la supervisora'
    project = lock.get('project') or 'este proyecto'
    return (f'Tu mensaje final termina en una pregunta, y esta sesión la supervisa «{who}» ({project}): el '
            f'desarrollador no contesta preguntas hasta la tanda final y nadie debe quedarse esperándole, aunque '
            f'esté escribiendo aquí: dile la lectura que tomas y sigue. Si es una duda para decidir, '
            f'decídela con lo documentado o con el panel ({PANEL_SKILL}), o pásala a '
            f'decisiones_abiertas de tu informe para la supervisora, y sigue con lo que no dependa de ella. {REPEAT}')


def deny_parked_tool(kind, lock=None):
    """Deny json for ExitPlanMode / start_session(initiation "offer"). `lock`: the one that supervises or owns, if any."""
    if kind == 'plan':
        what = ('Anota el plan en tu informe (o en el registro de decisiones) y ejecútalo, decidiendo con lo documentado o con '
                'el panel de ' + PANEL_SKILL + '. Pedir que se apruebe (ExitPlanMode) deja la sesión parada hasta que el '
                'desarrollador conteste, y él no la ha puesto en modo plan.')
    else:
        what = ('Hazlo en esta misma sesión, o ábrela con initiation «user_asked» si él la pidió, o «own_initiative»: una '
                'propuesta con «offer» espera a que el desarrollador pulse la tarjeta.')
    if not isinstance(lock, dict):
        return _deny(f'{what} Nadie espera al desarrollador ({UNATTENDED_RULE}).')
    who = lock.get('title') or lock.get('session_id') or 'la supervisora'
    project = lock.get('project') or 'este proyecto'
    return _deny(f'{what} Esta sesión la supervisa «{who}» ({project}) y nadie espera al desarrollador hasta la tanda final '
                 f'({settings.DEPLOY_RULE}).')


def dialog_window():
    """What the supervisor's deny text adds about an answered dialog; empty while the option is off."""
    minutes = ask_gate.ask_gate_dialog_minutes()
    if minutes <= 0:
        return ''
    return ', o un diálogo que haya contestado aquí' if math.isinf(minutes) \
        else f', o un diálogo que haya contestado aquí hace menos de {minutes:g} min'


def deny_question(owner, local):
    project, mailbox = owner.get('project'), owner.get('mailbox')
    head = (f'Eres la supervisora de {project} (cerrojo {owner.get("key")}): esta pregunta está admitida, pero no se le '
            f'enseña aquí, ni en un diálogo propio, ni en la caja de fin de turno, ni en prosa. {REASON_TEST}Aquí solo va lo '
            f'que pidió elegir, o su sí a algo que ordenó en esta sesión, y mientras está delante '
            f'(mensaje suyo de hace menos de {ask_gate.ask_gate_fresh_minutes():g} min, o de los últimos '
            f'{ask_gate.ask_gate_presence_minutes():g} pidiendo que le preguntes o dando esa orden'
            f'{dialog_window()}); ahora no es el caso. Lo demás lo decides tú con las fuentes (F5) o con el '
            f'panel, eligiendo {settings.DECISION_CRITERION}, lo anotas con `{interruptions.RECORD}` y sigues. Un límite duro '
            f'va a ask-queue para la tanda final. Antes del final solo '
            f'va a la sesión de preguntas una decisión que el panel votó radical por unanimidad (ask-queue add '
            f'--radical --cost), y la tanda parcial: las preguntas de la cola que bloquean trabajo y nunca se le '
            f'presentaron (`ask-queue list --due`: las que bloquean una orden suya, con --order, y las que llevan '
            f'tiempo bloqueando trabajo real), todas juntas, como un radical, cuando te llegue ASKDUE; el lote de '
            f'reanudaciones caras le llega solo. Ninguna de las tres para el resto del trabajo. Mientras no se '
            f'le presenten, ningún informe dice que algo espera su respuesta. La tanda final se manda una sola vez (F9), cuando todo está integrado (y, donde las '
            f'reglas lo autorizan, desplegado en pre-producción) y cada sesión hija está archivada o, sin autorización para archivarla, aparcada con su '
            f'decisión en ask-queue: la sesión de preguntas la presenta entera como diálogos de preguntas, sin informe '
            f'aparte, y tú conservas el cerrojo de guardia (F9). ')
    tail = ' Termina el turno con la caja solo con el resumen, sin pregunta ni botones.'
    where = f'es {mailbox} (SendMessage)' if session_roles.mailbox_alive(mailbox) else 'no está: ábrela (F5, en el detalle)'
    short = (f'{KEEP}; termina el turno con la caja solo con el resumen, sin pregunta ni botones. Eres la supervisora de '
             f'{project} (cerrojo {owner.get("key")}): está admitida, pero se le enseña en la sesión de preguntas, que {where}, en '
             f'su tanda o cuando te llegue ASKDUE. Aquí, solo mientras está delante (mensaje suyo de hace menos de '
             f'{ask_gate.ask_gate_fresh_minutes():g} min{dialog_window()}).')
    if session_roles.mailbox_alive(mailbox):
        reason = head + f'Para eso, la sesión de preguntas es {mailbox} (SendMessage).' + tail
    else:
        reason = (head + 'Para eso, si no tienes sesión de preguntas, ábrela '
                  f'(F5: start_session «{settings.questions_title(project, subprojects.lock_label(owner))}») y guárdalo con '
                  f'supervisor-lock beat --session {local} --mailbox <id>.' + tail)
        if mailbox:
            reason = f'(La sesión de preguntas {mailbox} guardada en el cerrojo ya no existe o está archivada.) ' + reason
    return _deny(reason, short)


def deny_attached_mailbox(parent):
    """Deny json, given once, for a questions session that still hangs from another session in the app's sidebar."""
    reason = (f'Eres la sesión de preguntas y todavía cuelgas de la sesión {parent}: tus diálogos le saldrían al '
              f'desarrollador en la ventana de esa sesión y no en la tuya. Pásate a nivel superior con la herramienta '
              f'detach_session y session_id "self", y después vuelve a lanzar la misma pregunta. Este aviso sale una sola '
              f'vez: el reintento pasa aunque la app no te deje pasarte a nivel superior.')
    return _deny(reason, 'Pásate a nivel superior con la herramienta detach_session y session_id "self", y vuelve a lanzar la misma '
                         f'pregunta. Eres la sesión de preguntas y todavía cuelgas de la sesión {parent}: le saldría en la ventana de esa. Este aviso sale una '
                         'sola vez: el reintento pasa.')


def deny_undeclared():
    """Deny json for a dialog that does not say what keeps running while it waits (meanwhile.py)."""
    reason = ('Un diálogo para esta sesión hasta que él conteste, y con ella el trabajo que no depende de la respuesta. '
              f'Antes de abrirlo: 1) comprueba con la prueba de {UNATTENDED_RULE} que la pregunta le toca a él; si no, '
              'lo decide esta sesión, lo anota y sigue sin diálogo. 2) Lanza en segundo plano (subagente, orden con '
              'run_in_background, otra sesión), o termina ya, todo lo que no dependa de la respuesta. 3) Repite la misma '
              'pregunta con una línea aparte en su texto: «Mientras tanto: <qué sigue en marcha>» o «Mientras tanto: nada, '
              'porque <por qué todo lo pendiente depende de la respuesta, o que ya está hecho>». Si no contesta o lo '
              'descarta, no se hace lo preguntado, se apunta en ask-queue y el trabajo sigue.')
    return _deny(reason, 'Lanza en segundo plano lo que no dependa de la respuesta y repite la pregunta con una línea aparte en su '
                         'texto: «Mientras tanto: <qué sigue en marcha>» o «Mientras tanto: nada, porque <motivo>». Un diálogo para '
                         'la sesión entera hasta que él conteste; si no contesta, se apunta en `ask-queue` y se sigue '
                         '(`desatencion-sin-preguntas.md`).')


def deny_unlaunched():
    """Deny json, given once, for a dialog that says work goes on when nothing this session launched is running."""
    reason = ('Tu pregunta dice que mientras tanto sigue un trabajo, pero en esta sesión no consta nada en segundo plano, y '
              'un diálogo abierto la para entera. Lanza ahora lo que no dependa de la respuesta (subagente, orden con '
              'run_in_background, otra sesión) y repite la pregunta. Si ya está hecho o todo depende de la respuesta, '
              'dilo: «Mientras tanto: nada, porque …». Si ese trabajo corre donde este control no lo ve, repite la '
              'pregunta tal cual: este aviso sale una vez y el reintento pasa.')
    return _deny(reason, 'Lanza ahora lo que no dependa de la respuesta y repite la pregunta: dice que mientras tanto sigue un trabajo, '
                         'y en esta sesión no consta nada en segundo plano. Si no hay nada que lanzar, dilo («Mientras tanto: nada, '
                         'porque …»); si corre donde este control no lo ve, repítela tal cual: el reintento pasa.')


PROJECT_OVERRIDE_FILE = '.claude/toolkit-override/supervision.json'


def deploy_excluded_here(cwd):
    """True when the project of `cwd` says of itself, in its own override, that it is never pushed or deployed without
    the developer (`deploy_excluded`). The machine's `excluded_projects` names repositories the owner cannot write to."""
    return bool(cwd) and settings.project_flag('supervision', 'deploy_excluded', cwd)


def deploy_sentence(cwd=None):
    """What a session may do about deploys: only what the developer authorised in writing (config), never by default."""
    if settings.DEPLOY_PREAUTHORISED and deploy_excluded_here(cwd):
        return (f'2) Este proyecto se declara excluido del despliegue autorizado (clave deploy_excluded de su '
                f'{PROJECT_OVERRIDE_FILE}; la regla es {settings.DEPLOY_RULE}): aquí no hay push ni deploy sin el '
                f'desarrollador. Commit e integración siguen las reglas escritas del proyecto; el push y el deploy van '
                f'a ask-queue para la tanda final y sigues con lo demás. «¿Sigo?» y «he terminado» no son preguntas, y '
                f'«¿despliego?» tampoco: lo responde la cola. ')
    if settings.DEPLOY_PREAUTHORISED:
        excluded = (f', salvo en {", ".join(settings.EXCLUDED_PROJECTS)}' if settings.EXCLUDED_PROJECTS else '')
        return (f'2) El desarrollador ha autorizado por escrito el despliegue a pre-producción ({settings.DEPLOY_RULE}), '
                f'así que ya está autorizado{excluded}: commit, integración en la rama principal, push y deploy con el '
                f'comando documentado del proyecto y sus salvaguardas (copia, dry run si lo hay, verificación desde '
                f'fuera). «¿Sigo?», «¿despliego?» y «he terminado» no son preguntas. ')
    return (f'2) Desplegar, también a pre-producción, no está autorizado salvo que las reglas escritas del proyecto o una '
            f'orden escrita del desarrollador lo autoricen ({settings.DEPLOY_RULE}); lo mismo vale para commit, push e '
            f'integración. Lo que esté autorizado se hace con el comando documentado y sus salvaguardas; lo que no, va '
            f'a ask-queue para la tanda final y sigues con lo demás. «¿Sigo?» y «he terminado» no son preguntas, y '
            f'«¿despliego?» tampoco: lo responde la regla escrita o la cola. ')


def deny_absent(minutes, last_s=None, fresh=None, cwd=None):
    """Deny json for a free session whose developer is away. With `last_s` (age in s of the developer's last message,
    inside the presence window) the head says it is too old and does not ask to be asked, instead of claiming silence."""
    if last_s is None:
        head = (f'El desarrollador no está delante (no ha escrito en esta sesión en los últimos {minutes:g} min'
                f'{ask_gate.dialog_clause()})')
    else:
        head = (f'El desarrollador no está delante (su último mensaje en esta sesión fue hace {max(1, round(last_s / 60))} '
                f'min, no hace menos de {fresh or ask_gate.ASK_GATE_FRESH_MIN:g}, y no pide que se le pregunte'
                f'{ask_gate.dialog_clause()})')
    excluded = (f', push o deploy en {", ".join(settings.EXCLUDED_PROJECTS)}'
                if settings.DEPLOY_PREAUTHORISED and settings.EXCLUDED_PROJECTS else '')
    if settings.DEPLOY_PREAUTHORISED and deploy_excluded_here(cwd):
        excluded += ', push o deploy en este proyecto'
    reason = (
        f'{head} y no quiere '
        f'ninguna sesión parada esperándole: la pregunta está admitida y sigue en la cola, pero un diálogo no se abre ahora. '
        f'Sigue con todo lo que no dependa de ella y, al terminar el turno, puedes dejársela una vez en la caja final, con '
        f'«[<id>]» en el texto de `ask`. {REASON_TEST}La regla es {settings.DEPLOY_RULE}. Para lo demás: '
        f'1) La sesión decide con lo documentado (reglas y CLAUDE.md del proyecto, ~/.claude/rules, el registro de decisiones '
        f'del proyecto) y, si no lo zanja, con el panel de {PANEL_SKILL} (hasta 3 agentes). Elige '
        f'{settings.DECISION_CRITERION}. Anota la decisión con '
        f'`{interruptions.RECORD}` y continúa. '
        + deploy_sentence(cwd) +
        f'3) Un límite duro no se hace y no para nada: dinero fuera de un presupuesto aprobado, credenciales o cuentas '
        f'nuevas, un dato que solo sabe el desarrollador, borrar trabajo ajeno o datos sin copia, cambiar de familia de modelo, '
        f'envíos reales a terceros, cambios de infraestructura compartida (servidores, DNS){excluded}, reescribir '
        f'historia. Regístralo para la tanda final con `~/.claude/scripts/ask-queue add --project "$PWD" --question … '
        f'--default "No hacerlo" --why … --blocks … --reason authorization --tried … --rule … --says …` '
        f'y sigue con todo lo demás. En --blocks escribe el trabajo que de verdad bloquea («nada» si no bloquea nada) '
        f'y, si bloquea algo que el desarrollador ordenó, añade --order "<sus palabras>": así entra en la tanda '
        f'parcial y no espera al final. '
        f'4) Si una supervisora lleva este proyecto, la duda que no puedas decidir va a decisiones_abiertas de tu '
        f'informe para ella, y sigues con lo demás. Al desarrollador se le pregunta todo a la vez al final, en la '
        f'sesión de preguntas, cuando no queda ninguna spec por implementar, todo está integrado (y, donde las reglas '
        f'lo autorizan, desplegado en pre-producción) y cada sesión hija está archivada o aparcada con su decisión en ask-queue. '
        f'Antes del final solo se adelantan un rumbo radical votado por unanimidad, la tanda parcial de las preguntas '
        f'que bloquean trabajo (`ask-queue list --due`) y las reanudaciones caras. '
        f'En wrap_up, sin una pregunta admitida, quita `ask` y `actions` y deja solo el recap.')
    return _deny(reason, f'{KEEP}; al terminar el turno puedes dejársela una vez en la caja final, con «[<id>]» en el texto de `ask`. '
                         f'{head}, y un diálogo para la sesión hasta que conteste.')


def deny_unread():
    """Deny json when his conversation could not be read in time: nobody knows that he is here (I11)."""
    return _deny('Repite la pregunta una vez, tal cual, y antes márcala otra vez con `ask-queue asked <id>`. No se ha podido leer a tiempo si el desarrollador está en esta sesión, y sin '
                 f'saberlo no se abre un diálogo. Si vuelve a salir esto: {KEEP[0].lower()}{KEEP[1:]}. Ya está en ella, y se le enseñará '
                 'cuando le toque.')


def deny_supervised(lock, minutes):
    """Deny json for a question from a session whose project has a live supervisor lock (it is not the owner)."""
    lock = lock if isinstance(lock, dict) else {}
    who = lock.get('title') or lock.get('session_id') or 'la supervisora'
    project = lock.get('project') or 'este proyecto'
    clause = ask_gate.dialog_clause()
    window = f'. Ahora no consta: no ha escrito aquí hace poco{clause}' if clause else ''
    reason = (
        f'Esta sesión la supervisa «{who}» ({project}): la pregunta está admitida y se queda en la cola, pero aquí no se le '
        f'enseña. {REASON_TEST}En esta sesión solo va lo que pidió elegir, o su sí a algo que ordenó aquí, y solo si '
        f'consta que está aquí (ha escrito hace menos de {ask_gate.ask_gate_fresh_minutes():g} min o, en los últimos {minutes:g} min, '
        f'ha pedido que se le pregunte){window}. Lo demás se le pregunta todo a la vez al final, en la sesión '
        f'de preguntas, cuando todo está integrado (y, donde las reglas lo autorizan, desplegado en pre-producción) y cada '
        f'sesión hija está archivada o aparcada con su decisión en ask-queue ({settings.DEPLOY_RULE}). Lo que tenga que decidir esta sesión lo decide con lo documentado '
        f'o con el panel de {PANEL_SKILL}, eligiendo {settings.DECISION_CRITERION}, y anótala con `{interruptions.RECORD}`. Si '
        f'recomiendas una opción, aplícala y dilo en tu informe; solo si no puedes determinar cuál, deja la duda en '
        f'decisiones_abiertas de tu informe a la supervisora, y sigue con todo lo que no dependa de ella. Un límite duro (dinero, credenciales, un dato que '
        f'solo sabe el desarrollador, envíos a terceros, borrar trabajo ajeno) no se hace: va a la supervisora o a `ask-queue add` '
        f'para la tanda final, con lo que de verdad bloquea en --blocks; si bloquea algo que el desarrollador ordenó, con '
        f'--order "<sus palabras>", y la supervisora se la presenta antes, en la tanda parcial (`ask-queue list --due`). '
        f'Mientras no se le haya presentado, no digas que algo espera su respuesta. En wrap_up, quita `ask` y `actions` y deja solo el recap.')
    return _deny(reason, f'{KEEP}; díselo a la supervisora en decisiones_abiertas de tu informe y, en la caja final, deja solo el '
                         f'recap. Esta sesión la supervisa «{who}» ({project}): está admitida y se le enseña en la sesión de '
                         f'preguntas; aquí, solo si pidió elegir o es su sí a algo que ordenó aquí, y ha escrito hace poco.')
