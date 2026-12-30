"""message-triage: the messages of the developer, told apart, and the hydrated version of each order.

  message-triage hydrate <id> [--file PATH]     record the hydrated version of an order (JSON by standard input)
  message-triage answered <id> --why "<text>"  answer the differences that another model saw
  message-triage brief <id> [--agents 3..5]    the fixed text for the agents that vote on an order
  message-triage reason <id> --why "<text>"     record why there is no version
  message-triage show [<id>]                    the literal words and the version, together
  message-triage status | report                how it is set, and what happened by day
  message-triage evaluate --set <file>          how often it is right: the measure without which it only watches
  message-triage off | on | mode observe|act    the switch: only his (a typed sentence of his, or his own terminal)
  message-triage purge                          delete its records, his as well
"""
import argparse
import datetime
import json
import os
import sys

from . import compare, config, evaluate, judge, orders, owner, report, source, store, switch, texts, version as versions, votes

VERSION_SHAPE = ('{"requirements": [{"quote": "<sus palabras>", "requirement": "…", "check": "…", '
                 '"given": "…", "when": "…", "then": "…"}], '
                 '"not_asked": ["…"], "doubts": [{"quote": "…", "assumed": "…"}], '
                 '"not_done": [{"quote": "…", "why": "…"}], "change": "<cambio de OpenSpec, si es feature>"}')


class Refused(Exception):
    pass


def session_of(args):
    sid = args.session or os.environ.get('CLAUDE_CODE_SESSION_ID', '')
    if not sid:
        raise Refused('falta la sesión (CLAUDE_CODE_SESSION_ID o --session)')
    return sid


def message_of(data, mid):
    message = orders.get(data, mid)
    if not message:
        raise Refused(f'no hay ningún mensaje {mid} en esta sesión')
    return message


def show_to_him(cfg, sid, mid):
    """The line that asks the session to show him what it understood, or '' (MT12)."""
    with store.session(sid) as data:
        return versions.shown(cfg, data, message_of(data, mid))


def cmd_hydrate(args, cfg):
    raw = open(args.file, encoding='utf-8').read() if args.file else sys.stdin.read()
    try:
        version = json.loads(raw)
    except ValueError:
        raise Refused(f'la versión no es JSON. Forma: {VERSION_SHAPE}')
    sid = session_of(args)
    with store.session(sid) as data:
        orders.absorb(data)
        message = message_of(data, args.id)
        project = data.get('project')
        found = versions.accept(data, message, version, os.getcwd())
    if found:
        raise Refused('Versión no aceptada:\n- ' + '\n- '.join(found) + f'\nForma: {VERSION_SHAPE}')
    print(f'Versión de {args.id} aceptada.\nSus palabras, que mandan: {message["text"]}')
    if message.get('role') == 'feature by default':
        print('Sin votos válidos ni palabras suyas: queda como feature por defecto. Si cambia el producto, pide los '
              f'votos con `brief {args.id}`.')
    for line in (compare.compare(cfg, sid, args.id, project), show_to_him(cfg, sid, args.id)):
        if line:
            print(line)


def cmd_answered(args, cfg):
    sid = session_of(args)
    with store.session(sid) as data:
        message_of(data, args.id)
        project = data.get('project')
    print(compare.answered(cfg, sid, args.id, args.why, project))


def cmd_brief(args, cfg):
    with store.session(session_of(args)) as data:
        orders.absorb(data)
        message = message_of(data, args.id)
        text = votes.brief(data, message, args.agents)
    print(text)


def cmd_reason(args, cfg):
    sid = session_of(args)
    with store.session(sid) as data:
        orders.absorb(data)
        message = message_of(data, args.id)
        wrong = versions.give_reason(data, message, args.why)
    if wrong:
        raise Refused(wrong)
    print(f'Razón de {args.id} anotada. Díselo en una línea.')
    line = show_to_him(cfg, sid, args.id)
    if line:
        print(line)


def cmd_show(args, cfg):
    with store.session(session_of(args)) as data:
        orders.absorb(data)
        shown = [message_of(data, args.id)] if args.id else [one for one in data['messages'] if one['order']]
    for one in shown:
        print(f'{one["id"]} {one["kind"] or "sin juzgar"}\nSus palabras: {one["text"]}')
        if one.get('version'):
            print('Versión: ' + json.dumps(one['version'], ensure_ascii=False))
        if one.get('reason'):
            print(f'Razón: {one["reason"]}')


def ordered(action, args, cfg):
    """(his words for this action, the mark to spend once it is done), ('', None) from a terminal of his. Raises
    Refused (MT25)."""
    if switch.his_terminal(sys.stdin.isatty(), os.environ, switch.ancestors()):
        return '', None
    sid = os.environ.get('CLAUDE_CODE_SESSION_ID', '')      # «there»: never a session named by hand
    transcript = None
    if sid and args.session in (None, sid):
        transcript = (store.read_session(sid) or {}).get('transcript')
        if not transcript:
            from supervisor import transcripts
            transcript = transcripts.session_files(sid, os.getcwd())[0]
    words, mark = switch.his_order(cfg, transcript, action, sid)
    if not words:
        store.event('refused switch', action=action)
        raise Refused(f'`{action}` solo lo ordena él: en una terminal suya (gnome-terminal, konsole, ssh…), o con una frase '
                      f'escrita por él en esta sesión en los últimos 20 minutos que nombre message-triage y esa acción; cada frase vale para un cambio.')
    return words, (sid, mark)


def done(action, words, mark):
    switch.note(action, words)
    if mark:
        switch.spend(*mark)


def cmd_off(args, cfg):
    words, mark = ordered('off', args, cfg)
    switch.put('enabled', False)
    done('off', words, mark)
    print('message-triage apagado: desde el siguiente evento no juzga, no dice ni retiene nada.')


def cmd_on(args, cfg):
    words, mark = ordered('on', args, cfg)
    switch.put('enabled', True)
    done('on', words, mark)
    print('message-triage encendido.')


def cmd_mode(args, cfg):
    words, mark = ordered(f'mode {args.value}', args, cfg)
    switch.put('mode', args.value)
    done(f'mode {args.value}', words, mark)
    print(f'Modo: {args.value}.')


def cmd_purge(args, cfg):
    ordered('purge', args, cfg)
    switch.purge()
    print('Registros de message-triage borrados. Queda apagado aquí hasta `message-triage on` o el siguiente install.')


def cmd_status(args, cfg):
    acting_mode = config.effective_mode(cfg)
    print(f'message-triage: {"encendido" if cfg["enabled"] else "apagado"}, modo {cfg["mode"]}')
    if cfg['mode'] == 'act' and acting_mode != 'act':
        print('Trabaja como observe: estos modelos y textos no tienen una medida que haya pasado el listón '
              '(`message-triage evaluate`).')
    for path, then in ((switch.installed_path(), 'se trata como apagado'),
                       (os.path.join(store.root(), 'measure.json'), 'trabaja como observe')):
        if store.damaged(path):
            print(f'Fichero ilegible, {then}: {path}')
    spent = store.day()
    if spent.get('damaged'):
        print('El contador del día no se puede leer: hoy no se llama a ningún modelo.')
    print(f'Hoy: {spent.get("calls", 0)} llamadas, {spent.get("cost", 0):.4f} USD de {cfg["max_usd_per_day"]}.')
    changed = switch.last()
    if changed:
        when = datetime.datetime.fromtimestamp(changed['at']).strftime('%Y-%m-%d %H:%M')
        print(f'Último cambio del interruptor: {changed["action"]}, {when}, por: {changed["by"]}')
    if config.past_review(cfg):
        print(f'Pasó la fecha de revisión ({cfg["review_after"]}): toca probar sin él, con `message-triage off`.')


def cmd_report(args, cfg):
    if config.past_review(cfg):
        print(f'Pasó la fecha de revisión ({cfg["review_after"]}): toca probar sin él, con `message-triage off`.')
    print(report.build())


def cmd_evaluate(args, cfg):
    if not args.set:
        raise Refused('falta `--set <fichero>`: el set inventado está en el repositorio del toolkit, en '
                      'scripts/toolkit/tests/fixtures/message_triage/set.json')
    his = switch.his_terminal(sys.stdin.isatty(), os.environ, switch.ancestors())
    passed, lines = evaluate.run(cfg, args.set, args.runs, args.real, his, os.getcwd())
    print('\n'.join(lines))
    return 0 if passed else 1


def parser():
    top = argparse.ArgumentParser(prog='message-triage', description=__doc__,
                                  formatter_class=argparse.RawDescriptionHelpFormatter)
    top.add_argument('--session', help='CLI session id (default: CLAUDE_CODE_SESSION_ID)')
    commands = top.add_subparsers(dest='command', required=True)
    one = commands.add_parser('hydrate')
    one.add_argument('id')
    one.add_argument('--file')
    one = commands.add_parser('answered')
    one.add_argument('id')
    one.add_argument('--why', required=True)
    one = commands.add_parser('brief')
    one.add_argument('id')
    one.add_argument('--agents', type=int, help='3 to 5 (default 3); fixed by the first brief of an order')
    one = commands.add_parser('reason')
    one.add_argument('id')
    one.add_argument('--why', required=True)
    one = commands.add_parser('show')
    one.add_argument('id', nargs='?')
    commands.add_parser('off')
    commands.add_parser('on')
    one = commands.add_parser('mode')
    one.add_argument('value', choices=config.MODES)
    commands.add_parser('purge')
    commands.add_parser('status')
    commands.add_parser('report')
    one = commands.add_parser('evaluate')
    one.add_argument('--set', help='the set of labelled messages and pairs (MT18)')
    one.add_argument('--runs', type=int, default=evaluate.RUNS, help='fewer than 3 measure nothing')
    one.add_argument('--real', action='store_true', help='his own messages: only a private result')
    return top


def main(argv):
    if argv[:1] == ['_judge'] and len(argv) == 2:
        try:
            judge.run(argv[1])
        except Exception as exc:
            store.failed('judge', exc)
        return 0
    if argv[:1] == ['_compare'] and len(argv) == 3:
        try:
            compare.later(argv[1], argv[2])
        except Exception as exc:
            store.failed('compare', exc)
        return 0
    args = parser().parse_args(argv)
    try:
        code = globals()['cmd_' + args.command](args, owner.applied(config.load())[0])
    except Refused as why:
        print(why, file=sys.stderr)
        return 1
    except Exception as exc:
        store.failed('command', exc)
        print(f'message-triage falló ({type(exc).__name__}); no retiene nada.', file=sys.stderr)
        return 3
    return code or 0
