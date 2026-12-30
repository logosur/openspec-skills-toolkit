"""message-triage: the messages of the developer, told apart, and the hydrated version of each order.

  message-triage hydrate <id> [--file PATH]     record the hydrated version of an order (JSON by standard input)
  message-triage reason <id> --why "<text>"     record why there is no version
  message-triage show [<id>]                    the literal words and the version, together
"""
import argparse
import json
import os
import sys

from . import config, judge, orders, store, version as versions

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


def cmd_hydrate(args, cfg):
    raw = open(args.file, encoding='utf-8').read() if args.file else sys.stdin.read()
    try:
        version = json.loads(raw)
    except ValueError:
        raise Refused(f'la versión no es JSON. Forma: {VERSION_SHAPE}')
    with store.session(session_of(args)) as data:
        orders.absorb(data)
        message = message_of(data, args.id)
        found = versions.accept(data, message, version, os.getcwd())
    if found:
        raise Refused('Versión no aceptada:\n- ' + '\n- '.join(found) + f'\nForma: {VERSION_SHAPE}')
    print(f'Versión de {message["id"]} aceptada.\nSus palabras, que mandan: {message["text"]}')


def cmd_reason(args, cfg):
    with store.session(session_of(args)) as data:
        orders.absorb(data)
        message = message_of(data, args.id)
        wrong = versions.give_reason(data, message, args.why)
    if wrong:
        raise Refused(wrong)
    print(f'Razón de {message["id"]} anotada. Díselo en una línea.')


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
