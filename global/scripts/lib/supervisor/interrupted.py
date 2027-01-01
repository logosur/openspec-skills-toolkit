"""Sessions cut by a usage limit or an API error, and their resumption."""
import glob
import json
import os
import time

from . import census, closable, lock as lock_mod, projects, providers, transcripts, util


# A session cut by a usage limit or an API error (its transcript ends in an API error record) looks finished ("no
# process") but is not: once the limit lifts, nothing resumes it. A session whose newest record is an API error is CUT:
# never closable, and `wait --owner` says CUT once it can be resumed.
CUT_API_MIN_S = 120          # an API error older than this is not a blip the CLI retries: resume it
# A transient API error (transcripts.TRANSIENT_API_ERRORS: a network drop, an overloaded server) is written only after
# the CLI gave up retrying, so it is resumable sooner; `wait --owner` announces it as APIERR, and only once the API
# answers again (see watch.py), never as CUT.
APIERR_WAKE_MIN_S = 20
CUT_RESUME_MAX_S = 48 * 3600  # a cut older than this is no longer announced (the announced pairs are pruned at 48 h)
CUT_BLOCK_EVERY_S = 600


def cut_info(row):
    """{reason, since, text} when the newest record of the session's main transcript is an assistant API error (a usage
    limit or an API failure cut its turn), else None. reason is 'limit' for error == 'rate_limit', else 'api'."""
    main = transcripts.session_files(row.get('cli'), row.get('cwd'))[0] if row.get('cli') else None
    recs = transcripts.conv_records(main) if main else []
    if not recs or recs[-1]['type'] != 'assistant' or not recs[-1].get('isApiErrorMessage'):
        return None
    text = next((it.get('text') for it in transcripts.content_items(recs[-1]) if it.get('type') == 'text'), '')
    return {'reason': 'limit' if recs[-1].get('error') == 'rate_limit' else 'api', 'since': recs[-1]['_ts'],
            'text': str(text or '').strip()[:100], 'error': recs[-1].get('error'),
            'transient': transcripts.transient_error(recs[-1])}


def is_transient(cut):
    """True for a cut whose API error is transient (transcripts.transient_error: announced as APIERR, never as CUT)."""
    return cut.get('reason') == 'api' and bool(cut.get('transient'))


def resumable_cuts(cuts, now=None):
    """The cut sessions that can be resumed now: an API error older than CUT_API_MIN_S, or a usage limit while the
    account has usage again. The network is asked (cached) only when a limit cut exists. Cuts older than
    CUT_RESUME_MAX_S are left out: they were announced long ago and would repeat for ever."""
    now = time.time() if now is None else now
    usage = []   # asked lazily, once
    out = []
    for e in cuts:
        age = now - e['since']
        if age > CUT_RESUME_MAX_S:
            continue
        if e['reason'] == 'switch':      # an account switch: its supervisor decides, whatever the use
            out.append(e)
            continue
        if e['reason'] == 'api':
            if age > (APIERR_WAKE_MIN_S if is_transient(e) else CUT_API_MIN_S):
                out.append(e)
            continue
        if not usage:
            usage.append(providers.account_has_usage())
        if usage[0] is True:
            out.append(e)
    return out


def pair_of(cut):
    """What one line is known by: a session cut again later has a new `since`. That of an account switch is told apart, so an error
    of the same second never passes for it."""
    return f'{cut["id"]}@{int(cut["since"])}' + ('@switch' if cut['reason'] == 'switch' else '')


def announced():
    """{pair: when its line was last given out}, whichever project's watcher it was (`note_given`)."""
    said = {}
    for path in glob.glob(os.path.join(util.home(), 'cuts', '*.json')):
        for pair, at in read_given(path).items():
            said[pair] = max(said.get(pair, 0), at)
    return said


def given(cuts):
    """The ids of these account-switch cuts whose own line a supervisor was given. A line of another reason says nothing of them."""
    said = announced()
    return {e['id'] for e in cuts if pair_of(e) in said}


def why_stopped(row, switch, said):
    """The cut of this session, or None. That an account switch gave it up goes before whatever its conversation ends in, until its
    line has been given (`said`): an error of after that is a new stop."""
    error = cut_info(row)
    return error if error and (not switch or error['since'] > said.get(pair_of(switch), float('inf'))) else switch


def hers_to_hear(owner, cuts, now=None):
    """The ids of these account-switch cuts that the watcher of this lock announces in its next pass: what its own report and
    census say (`closable_report`), asked about these sessions only, so nobody else has to work out whose a session is."""
    now = time.time() if now is None else now
    by_switch = {e['id']: e for e in cuts}
    if not by_switch or not os.path.isdir(str(owner.get('checkout'))):
        return set()
    try:
        project = projects.project_of_lock(owner)
    except SystemExit:      # the folder is no project any more: no watcher runs there
        return set()
    rows = [r for r in census.collect_sessions(project, False, {}) if r['id'] in by_switch]
    found = closable.closable_report(project, owner, rows=rows, now=now, by_switch=by_switch)[3] if rows else []
    return {e['id'] for e in resumable_cuts([e for e in found if e['reason'] == 'switch'], now)}


def read_given(path, now=None):
    """{pair: when its line was given out} of one project; with `now`, without those older than 48 h."""
    try:
        with open(path) as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        data = {}
    return {k: util.num(v) for k, v in (data if isinstance(data, dict) else {}).items()
            if util.num(v) is not None and (now is None or now - util.num(v) < closable.HOLD_HISTORY_S)}


def lines_due(key, cuts, now=None):
    """{line: pair} for the resumable cut sessions of which this project was given no line yet: `CUT <id> <reason>`, or the entry's
    own `line`. Each pair is given once (`note_given`): a session cut again later has a new `since`."""
    said = read_given(os.path.join(util.home(), 'cuts', key + '.json'), time.time() if now is None else now)
    return {e.get('line') or f'CUT {e["id"]} {e["reason"]}': pair_of(e) for e in cuts if pair_of(e) not in said}


def note_given(key, pairs, now=None):
    """Write down that the lines of these pairs were given out, once they have been: one that nobody could read is given again."""
    now = time.time() if now is None else now
    path = os.path.join(util.home(), 'cuts', key + '.json')
    with lock_mod.Store():
        data = dict(read_given(path, now), **dict.fromkeys(pairs, now))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + f'.{os.getpid()}.tmp'
        with open(tmp, 'w') as fh:
            json.dump(data, fh)
        os.replace(tmp, path)


def cut_block(owner, local):
    """Stop-hook reason when sessions of the project are cut (usage limit or API error) and can be resumed now, or ''.
    Reads the same cache as closable_block (resumable cuts, written by `wait`), re-checks holds, the app's archived
    flag and that the transcript still ends in the error; at most one block per CUT_BLOCK_EVERY_S per lock (its own
    stamp). A transient API cut (APIERR) goes the one way every wake of it goes: nothing while the API does not answer
    (revival.api_answers, the same double probe as the app task and the watcher), and then `revive --text <id>`, whose
    text the supervisor sends, and `revive --sent <id>`: one counter, never a message of its own."""
    key = owner.get('key')
    cache = closable.read_closable_cache(key, local)
    if cache is None:
        return ''
    stamp = os.path.join(util.home(), 'closable', key + '.cutblocked')
    if time.time() - util.file_mtime(stamp) < CUT_BLOCK_EVERY_S:
        return ''
    holds = closable.read_holds(key)
    pending = []
    for e in cache.get('cut') or []:
        if not isinstance(e, dict) or e.get('id') in holds or e.get('reason') == 'switch':   # that one is hers to decide
            continue
        recs = list(census.read_json_files(os.path.join(os.path.dirname(census.app_glob()), glob.escape(str(e.get('id'))) + '.json')))
        if any(rec.get('isArchived') for rec in recs):
            continue
        if recs and cut_info({'cli': recs[0].get('cliSessionId'), 'cwd': recs[0].get('cwd')}) is None:
            continue  # it moved on since the cache was written (the supervisor or the developer resumed it)
        pending.append(e)
    plain = [e for e in pending if not is_transient(e)]
    transient = [e for e in pending if is_transient(e)]
    if transient:
        from . import revival   # revival reads this package's siblings at import time: imported when needed
        transient = [e for e in transient if not revival.is_questions_title(e.get('title'))]
        if transient and not revival.api_answers()[0]:
            transient = []   # the network is not back: the watcher (APIERR) or the app task names them later
    if not plain and not transient:
        return ''
    os.makedirs(os.path.dirname(stamp), exist_ok=True)
    open(stamp, 'w').close()
    parts = [f'Eres la supervisora de {owner.get("project")} y vas a terminar el turno con sesiones del proyecto cortadas que ya pueden seguir.']
    if plain:
        names = ', '.join(f'«{e.get("title")}» ({e.get("id")})' for e in plain)
        usage = ' La cuenta tiene uso ahora.' if any(e.get('reason') == 'limit' for e in plain) else ''
        parts.append(f'Por el límite de uso o por un error de la API: {names}.{usage} Antes de terminar, mira '
                     '`get_usage` y envía a cada una un mensaje (SendMessage) para que retome lo que hacía; todas, sin '
                     'escalonarlas por tu cuenta: una sesión cortada no se reanuda sola.')
    if transient:
        names = ', '.join(f'«{e.get("title")}» ({e.get("id")})' for e in transient)
        parts.append(f'Por un error de conexión con la API, que ya vuelve a responder: {names}. A cada una no le '
                     'escribas tu propio mensaje: ejecuta `supervisor-lock revive --text <id>`, envíale con SendMessage '
                     'exactamente lo que imprime y después `supervisor-lock revive --sent <id> --delivery <delivered|'
                     'queued|error>`. Si imprime NOT-CUT o GIVEUP-APIERR, no le envíes nada: ya siguió o se dio por '
                     'perdida.')
    parts.append(f'Si alguna no debe seguir todavía por una regla escrita, apártala con `supervisor-lock hold --session '
                 f'{local} --target <id> --reason \'<la regla>\'`. Una sesión cortada no se cierra: no ha terminado.')
    return ' '.join(parts)
