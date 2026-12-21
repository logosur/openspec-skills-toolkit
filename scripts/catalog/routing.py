"""Skill routing, similarity, aliases and frontmatter hygiene."""
from __future__ import annotations

import math
import re
from collections import Counter

from .model import GLOBAL_DIR, Doc, Item, Report

# Routing contract (design of the OpenSpec change toolkit-catalog-validation, D4 and D5).
# The thresholds were measured on this catalog: true duplicates score 0.57-0.66 and
# distinct skills <= 0.29. Changing them is a reviewed change, never a way to get CI green.
COLLISION_ERROR = 0.50
COLLISION_WARN = 0.30
DESCRIPTION_MAX_CHARS = 1024
ALIAS_MAX_BODY_LINES = 15
TRIGGER_RE = re.compile(r'\b(?:use when|use on|auto-invoke on|triggers on)\b', re.IGNORECASE)
ALIAS_RE = re.compile(r'^Deprecated alias of\s+`?([A-Za-z0-9_-]+)`?')
INNER_BLOCK_RE = re.compile(r'\A\s*---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|\Z)', re.DOTALL)
INNER_KEY_RE = re.compile(r'^(?:name|description)\s*:', re.MULTILINE)
TOKEN_RE = re.compile(r'[a-z0-9áéíóúñ]+')

STOP_WORDS = frozenset("""
about above after again against all also and any are around because been before being below
between both but can cannot could did does doing done down during each either else even every
few for from further had has have having her here hers him his how however into its itself just
least less like may might more most much must near need needs neither nor not now off once only
onto other others otherwise our ours out over own per rather same she should since some such
than that the their theirs them then there these they this those though through thus too toward
under until upon very via was way well were what whatever when whenever where whether which
while who whom whose why will with within without would yet you your yours
use uses used using user users want wants asks says auto invoke triggers trigger
que qué los las del por para con sin una uno unos unas como cómo más mas pero sus este esta esto
estos estas ese esa eso esos esas aquel sobre entre hasta desde cuando cuándo donde dónde muy
todo toda todos todas hay ser son está están estar han hace hacer sea les nos algo cada otro
otra otros otras también solo sólo aquí así tras ante bajo cual cuál cuales quien quién quienes
porque pues sino mismo misma mismos mismas tiene tienen tener era eran fue sido
""".split())


def tokenize(text: str) -> list[str]:
    return [t for t in TOKEN_RE.findall(text.lower()) if len(t) > 2 and t not in STOP_WORDS]


def tfidf_vectors(descriptions: list[str]) -> list[dict[str, float]]:
    docs = [tokenize(d) for d in descriptions]
    n = len(docs)
    df = Counter()
    for tokens in docs:
        df.update(set(tokens))
    return [
        {term: count * math.log((1 + n) / (1 + df[term])) for term, count in sorted(Counter(tokens).items())}
        for tokens in docs
    ]


def cosine(a: dict[str, float], b: dict[str, float]) -> float:
    dot = sum(a[t] * b[t] for t in sorted(a.keys() & b.keys()))
    norm_a = math.sqrt(sum(a[t] ** 2 for t in sorted(a)))
    norm_b = math.sqrt(sum(b[t] ** 2 for t in sorted(b)))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def description_similarities(named: list[tuple[str, str]]) -> list[tuple[str, str, float]]:
    """TF-IDF cosine for every pair of (name, description), names in sorted order."""
    named = sorted(named)
    vectors = tfidf_vectors([description for _, description in named])
    pairs = []
    for i in range(len(named)):
        for j in range(i + 1, len(named)):
            pairs.append((named[i][0], named[j][0], cosine(vectors[i], vectors[j])))
    return pairs


class Routing:
    def __init__(self, report: Report):
        self.report = report

    def check_routing(self, tree: str, skills: dict[str, Item]) -> None:
        names = {item.name for item in skills.values()}
        invocable: list[tuple[str, str]] = []
        rel_of = {}
        for key in sorted(skills):
            doc = skills[key].doc
            description = doc.description()
            if not isinstance(description, str):
                continue
            if len(description) > DESCRIPTION_MAX_CHARS:
                self.report.error(doc.rel, 'description-length',
                           f'description has {len(description)} characters (max {DESCRIPTION_MAX_CHARS})')
            exempt = doc.meta.get('disable-model-invocation') is True
            alias = ALIAS_RE.match(description)
            if alias:
                self.check_alias(tree, doc, alias.group(1), exempt, names)
            if exempt:
                continue
            if not TRIGGER_RE.search(description):
                self.report.error(doc.rel, 'trigger-clause',
                           'description has no trigger clause (Use when / Use on / Auto-invoke on / Triggers on)')
            invocable.append((key, description))
            rel_of[key] = doc.rel
        for first, second, score in description_similarities(invocable):
            if score >= COLLISION_ERROR:
                self.report.error(rel_of[first], 'collision',
                           f"descriptions of '{first}' and '{second}' collide in {tree} "
                           f'(TF-IDF cosine {score:.2f} >= {COLLISION_ERROR:.2f})')
            elif score >= COLLISION_WARN:
                self.report.warn(rel_of[first], 'collision',
                          f"descriptions of '{first}' and '{second}' are close in {tree} "
                          f'(TF-IDF cosine {score:.2f} >= {COLLISION_WARN:.2f})')

    def check_alias(self, tree: str, doc: Doc, canonical: str, exempt: bool, names: set[str]) -> None:
        if not exempt:
            self.report.error(doc.rel, 'alias', 'a deprecated alias must set disable-model-invocation: true')
        if canonical not in names:
            self.report.error(doc.rel, 'alias', f"names '{canonical}', which is not a skill in {tree}")
        lines = [line for line in doc.body.splitlines() if line.strip()]
        if len(lines) > ALIAS_MAX_BODY_LINES:
            self.report.error(doc.rel, 'alias',
                       f'alias body has {len(lines)} non-blank lines (max {ALIAS_MAX_BODY_LINES}); '
                       f'point to {canonical} instead of carrying a workflow')

    # -- hygiene warnings ------------------------------------------------------

    def check_global_skills(self, catalog: dict[str, Item], gskills: dict[str, Item]) -> None:
        """Skills in global/ obey the routing rules and do not collide with the catalog they install next to."""
        if not gskills:
            return
        self.check_routing(GLOBAL_DIR, gskills)
        self.check_inner_frontmatter(gskills)
        for key, item in gskills.items():
            if item.name in {c.name for c in catalog.values()}:
                self.report.error(item.doc.rel, 'global-skill', f"skill '{item.name}' is also in the .claude catalog")
            mine = item.doc.description()
            if not isinstance(mine, str) or item.doc.meta.get("disable-model-invocation") is True:
                continue
            pairs = [(f'{GLOBAL_DIR}:{key}', mine)] + [(k, c.doc.description()) for k, c in catalog.items()
                                                      if isinstance(c.doc.description(), str)
                                                      and c.doc.meta.get('disable-model-invocation') is not True]
            for first, second, score in description_similarities(pairs):
                if first == f'{GLOBAL_DIR}:{key}' or second == f'{GLOBAL_DIR}:{key}':
                    other = second if first.startswith(GLOBAL_DIR + ':') else first
                    if score >= COLLISION_ERROR:
                        self.report.error(item.doc.rel, 'collision', f"description collides with '{other}' "
                                   f'(TF-IDF cosine {score:.2f} >= {COLLISION_ERROR:.2f})')

    def check_inner_frontmatter(self, skills: dict[str, Item]) -> None:
        for key in sorted(skills):
            doc = skills[key].doc
            if doc.meta is None:
                continue
            block = INNER_BLOCK_RE.match(doc.body)
            if block and INNER_KEY_RE.search(block.group(1)):
                self.report.warn(doc.rel, 'inner-frontmatter',
                          'body starts with a second frontmatter-like block (stale name/description); remove it')

    def check_homonym_rules(self, rules: dict[str, Doc], skills: dict[str, dict[str, Item]]) -> None:
        for name in sorted(rules):
            rule = rules[name]
            skill = skills['.cursor'].get(name) or skills['.claude'].get(name)
            if rule.meta is None or skill is None or skill.doc.meta is None:
                continue
            if rule.description() != skill.doc.description():
                self.report.warn(rule.rel, 'homonym-rule',
                          f"description differs from its homonym skill {skill.doc.rel}: "
                          f"rule {rule.description()!r} | skill {skill.doc.description()!r}")
