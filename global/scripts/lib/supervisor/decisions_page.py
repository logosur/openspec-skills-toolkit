"""The page of decisions (supervision-hierarchy, I6, I7): what was decided on the developer's behalf, told and not asked.

Each decision has its reason, how to undo it and what undoing it costs; those dear to undo go first. After them, the
questions that are admitted and not due, with the default that applies meanwhile. Pure functions: `ask-queue decide` and
`ask-queue page` keep the register and write the file. The number of a decision is the one he names it by."""
import html
import re

COSTS = ('high', 'low', 'none')
COST_TEXT = {'high': 'Deshacerla cuesta mucho', 'low': 'Deshacerla cuesta poco', 'none': 'Deshacerla no cuesta nada'}
TITLE = 'Lo decidido en {project}'

CSS = '''
:root{color-scheme:light dark;--paper:#fbfbfa;--ink:#1d2125;--soft:#575f67;--rule:#d9dcdf;--dear:#8a3b12;--dear-bg:#fbeee6;--link:#1f5a8a}
@media (prefers-color-scheme:dark){:root{--paper:#17191b;--ink:#e8eaec;--soft:#a9b1b8;--rule:#363b40;--dear:#f3b48f;--dear-bg:#3a2417;--link:#8fc1ea}}
*{box-sizing:border-box}
body{margin:0;background:var(--paper);color:var(--ink);font:1.0625rem/1.6 system-ui,sans-serif;overflow-wrap:anywhere}
main{max-width:46rem;margin:0 auto;padding:2.5rem 1.25rem 4rem}
h1{font-size:1.75rem;line-height:1.2;margin:0 0 .75rem;text-wrap:balance}
h2{font-size:1.25rem;line-height:1.3;margin:3rem 0 .25rem;text-wrap:balance}
p{margin:0 0 .75rem;max-width:68ch}
ol,ul{list-style:none;margin:0;padding:0}
li{border-top:1px solid var(--rule);padding:1.25rem 0}
ol>li{display:grid;grid-template-columns:2.25rem 1fr;column-gap:.5rem}
.n{font-weight:600;font-variant-numeric:tabular-nums;color:var(--soft)}
li h2,h3{font-size:1.0625rem;line-height:1.45;margin:0 0 .5rem}
dl{margin:0;display:grid;grid-template-columns:8.5rem 1fr;gap:.25rem .75rem}
dt{color:var(--soft)}dd{margin:0}
.dear{display:inline-block;background:var(--dear-bg);color:var(--dear);border-radius:.25rem;padding:0 .5rem;font-weight:600}
.small{color:var(--soft);font-size:.9375rem}
a{color:var(--link);text-underline-offset:.15em}a:focus-visible{outline:2px solid var(--link);outline-offset:2px}
::selection{background:var(--dear-bg);color:var(--dear)}
@media (max-width:34rem){dl{grid-template-columns:1fr;gap:0}dd{margin-bottom:.5rem}main{padding-top:1.5rem}}
'''


def problem(fields):
    """What is wrong with a decision to record, or ''."""
    empty = [name for name in ('decision', 'reason', 'undo') if not str(fields.get(name) or '').strip()]
    if empty:
        return 'a decision needs ' + ', '.join('--' + name for name in empty)
    return '' if fields.get('undo_cost') in COSTS else '--undo-cost is one of ' + ', '.join(COSTS)


def standing(decisions):
    """The decisions that hold: one that was decided again stays in the register and leaves the page."""
    replaced = {d['replaces'] for d in decisions if d.get('replaces')}
    return [d for d in decisions if d.get('id') not in replaced]


def rank(decision):
    """Dear to undo first. A cost that is not known counts as dear: nobody may find out late."""
    cost = decision.get('undo_cost')
    return COSTS.index(cost) if cost in COSTS else 0


def unseen(decisions):
    """The decisions he has not been shown, in the order of the page."""
    return sorted((d for d in standing(decisions) if not d.get('shown_ts')), key=lambda d: (rank(d), str(d.get('ts') or '')))


def waiting(items, due_reason):
    """The admitted questions that are not due: radical ones and resumes are shown at once by another way."""
    return [i for i in items if i.get('status') == 'open' and i.get('admitted') and not i.get('radical') and not i.get('resume')
            and not due_reason(i)]


def numbered(rows, first=1):
    return [dict(row, n=n) for n, row in enumerate(rows, first)]


def text(value):
    return html.escape(re.sub(r'\s+', ' ', str(value or '')).strip())


def place(value):
    """Where it can be seen: a link when it is one."""
    shown = text(value)
    return f'<a href="{shown}">{shown}</a>' if re.match(r'(https?|file)://\S+$', str(value or '').strip()) else shown


def pairs(rows):
    return '<dl>' + ''.join(f'<dt>{name}</dt><dd>{value}</dd>' for name, value in rows if value) + '</dl>'


def decision_html(row):
    cost = COST_TEXT.get(row.get('undo_cost'), 'No se sabe qué cuesta deshacerla')
    cost = f'<span class="dear">{cost}</span>' if rank(row) == 0 else cost
    return (f'<li><span class="n">{row["n"]}</span><div><h2>{text(row.get("decision"))}</h2>'
            + pairs((('Por qué', text(row.get('reason'))), ('Para deshacerla', text(row.get('undo'))), ('Coste', cost),
                     ('Dónde se ve', place(row.get('where'))), ('Quién decidió', text(row.get('by'))))) + '</div></li>')


def question_html(item):
    signed = item.get('signed') or {}
    reader = f'Sí ({signed.get("agent") or signed.get("session")}): {signed["why"]}' if signed.get('why') else 'No, solo quien pregunta'
    return (f'<li><h3>{text(item.get("question"))}</h3>'
            + pairs((('Mientras tanto', text(item.get('default'))), ('Por qué te toca', text(item.get('why'))),
                     ('La ha leído otro agente', text(reader)))) + '</li>')


def render(project, rows, questions, made):
    """The whole page: `rows` already in order and with their number."""
    title = text(TITLE.format(project=project))
    body = [f'<h1>{title}</h1>']
    if rows:
        body.append('<p>Está aplicado y el trabajo sigue: no hay que confirmar nada. Si quieres otra cosa en alguna, '
                    'dilo en cualquier sesión del proyecto con su número.</p><ol>' + ''.join(map(decision_html, rows)) + '</ol>')
    else:
        body.append('<p>No hay decisiones nuevas desde la última página.</p>')
    if questions:
        body.append('<h2>Preguntas que esperan sin parar nada</h2><p>Se aplica lo que dice «Mientras tanto». Puedes '
                    'contestarlas ahora en cualquier sesión del proyecto, o cuando se te presenten.</p><ul>'
                    + ''.join(map(question_html, questions)) + '</ul>')
    return ('<!DOCTYPE html>\n<html lang="es"><head><meta charset="utf-8"><meta name="viewport" '
            f'content="width=device-width,initial-scale=1"><title>{title}</title><style>{CSS}</style></head><body><main>'
            + ''.join(body) + f'<p class="small">Página hecha el {text(made)}.</p></main></body></html>\n')
