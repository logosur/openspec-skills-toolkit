"""message-triage: the messages of the developer, told apart, and the hydrated version of each order.

  message-triage hydrate <id> [--file PATH]     record the hydrated version of an order (JSON by standard input)
  message-triage answered <id> --why "<text>"  answer the differences that another model saw
  message-triage brief <id> [--agents 3..5]    the fixed text for the agents that vote on an order
  message-triage reason <id> --why "<text>"     record why there is no version
  message-triage show [<id>]                    the literal words and the version, together
"""
import argparse
import json
import os
import sys

from . import compare, config, judge, orders, source, store, texts, version as versions, votes

VERSION_SHAPE = ('{"requirements": [{"quote": "<sus palabras>", "requirement": "…", "check": "…"}], '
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
    if cfg['show_understanding'] == 'never':
        return ''
    with store.session(sid) as data:
        message = message_of(data, mid)
        message['voice'] = bool(source.voice_of(data.get('transcript'), message))
        if cfg['show_understanding'] == 'voice' and not message['voice']:
            return ''
    return texts.SHOW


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
    return top


def main(argv):
    if argv[:1] == ['_judge'] and len(argv) == 2:
        try:
            judge.run(argv[1])
        except Exception as exc:
            store.failed('judge', exc)
        return 0
    args = parser().parse_args(argv)
    try:
        globals()['cmd_' + args.command](args, config.load())
    except Refused as why:
        print(why, file=sys.stderr)
        return 1
    except Exception as exc:
        store.failed('command', exc)
        print(f'message-triage falló ({type(exc).__name__}); no retiene nada.', file=sys.stderr)
        return 3
    return 0
