"""What the notice center shows and when (change notice-center, D4, D5): pure rules, with a given clock."""
import os
import sys
import unittest

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', '..', '..'))
LIB = os.path.join(REPO, 'global', 'scripts', 'lib')
if LIB not in sys.path:
    sys.path.insert(0, LIB)

from notices import policy, settings  # noqa: E402
from notices.policy import APPEAR, CHECK, DECISION, NEWS, QUIET, WITHDRAW, Slot, View, plan  # noqa: E402

T0 = 1_900_000_000.0
CFG = {**settings.DEFAULTS, 'texts': dict(settings.TEXTS), 'inhibit': ['account:usage => supervision:*']}


def matter(key, at=T0, needs='hand:x', severity='normal', **extra):
    return {'key': key, 'title': f'Title {key}', 'text': f'Text {key}', 'needs': needs, 'severity': severity, 'state': '',
            'first_at': at, 'last_at': at, 'changed_at': at, 'life_from': at, 'count': 1, 'shown_at': None, 'seen_at': None,
            'ended_at': None, 'expires_at': None, 'ttl': None, 'check': None, 'rev': 1, **extra}


def news(key, at=T0, ttl=600, **extra):
    return matter(key, at, needs='', ttl=ttl, expires_at=at + ttl, **extra)


def view(items, now=T0 + 60, slots=None, **extra):
    fields = {'present': True, 'present_since': T0 - 9999, 'cfg': CFG, **extra}
    return View(items=items, now=now, slots={DECISION: Slot(), NEWS: Slot(), **(slots or {})}, **fields)


def on_screen(items, at=T0, slot=DECISION, critical=False):
    title, body = policy.content(policy.order(items), CFG, slot)
    return {slot: Slot(7, [i['key'] for i in policy.order(items)], title, body, critical, at)}


class Content(unittest.TestCase):
    def test_one_matter_says_itself(self):
        (op,), _ = plan(view([matter('a')]))
        self.assertEqual((op.kind, op.slot, op.title, op.body, op.critical), (APPEAR, DECISION, 'Title a', 'Text a', False))

    def test_forty_matters_are_one_notice(self):
        (op,), _ = plan(view([matter(f'k{n:02}', T0 + n / 10) for n in range(40)]))
        self.assertIn('40', op.title)
        self.assertEqual(op.body.splitlines()[0], '• Title k00')
        self.assertEqual(op.body.splitlines()[-1], 'and 36 more')
        self.assertEqual((len(op.body.splitlines()), len(op.keys)), (5, 40))

    def test_the_same_trouble_of_several_projects_is_one_line(self):
        resumes = [matter(k, title=f'Resumes: {k}') for k in ('shop', 'blog', 'docs')]
        (op,), _ = plan(view(resumes))
        self.assertEqual((op.title, op.body, len(op.keys)), ('Resumes', 'blog, docs, shop', 3))
        (op,), _ = plan(view([*resumes, matter('z')]))
        self.assertEqual((op.title, op.body), ('4 matters need your decision', '• Resumes: blog, docs, shop\n• Title z'))
        many = [matter(f'p{n}', title=f'Resumes: p{n}') for n in range(6)] + [matter(f'k{n}', T0 + 1) for n in range(5)]
        (op,), _ = plan(view(many))
        self.assertEqual(op.body.splitlines(), ['• Resumes: p0, p1, p2, p3, and 2 more', '• Title k0', '• Title k1', '• Title k2', 'and 2 more'])

    def test_one_that_something_is_on_already_is_only_in_the_list(self):
        low = [matter('d', severity='low'), news('n', severity='low')]
        self.assertEqual(plan(view(low)), ([], None))
        self.assertEqual([policy.why(i, view(low)) for i in low], ['only in the list'] * 2)
        (op,), _ = plan(view([*low, matter('a')]))
        self.assertEqual((op.keys, op.body), (['a'], 'Text a'))

    def test_urgent_first_then_age(self):
        items = [matter('old'), matter('new', T0 + 5), matter('urgent', T0 + 9, severity='high')]
        (op,), _ = plan(view(items))
        self.assertEqual(op.keys, ['urgent', 'old', 'new'])
        self.assertTrue(op.critical)

    def test_seen_ones_are_only_counted(self):
        items = [matter('a', shown_at=T0, seen_at=T0), matter('b', shown_at=T0, seen_at=T0), matter('c')]
        (op,), _ = plan(view(items))
        self.assertEqual((op.keys, op.title), (['c'], 'Title c'))
        self.assertEqual(op.body, 'Text c\nand 2 earlier ones you already saw')

    def test_decisions_and_news_go_to_their_own_slot(self):
        ops, _ = plan(view([matter(f'd{n}') for n in range(3)] + [news(f'n{n}') for n in range(5)]))
        self.assertEqual([(o.slot, o.kind, len(o.keys)) for o in ops], [(DECISION, APPEAR, 3), (NEWS, APPEAR, 5)])

    def test_urgent_news_never_stays_until_attended(self):
        (op,), _ = plan(view([news('n', severity='high')]))
        self.assertFalse(op.critical)

    def test_one_resolved_is_a_quiet_change_and_the_last_a_withdrawal(self):
        a, b = matter('a', shown_at=T0), matter('b', shown_at=T0)
        slots = on_screen([a, b])
        b['ended_at'] = T0 + 50
        (op,), _ = plan(view([a, b], slots=slots))
        self.assertEqual((op.kind, op.keys, op.title), (QUIET, ['a'], 'Title a'))
        a['ended_at'] = T0 + 50
        (op,), _ = plan(view([a, b], slots=slots))
        self.assertEqual(op.kind, WITHDRAW)

    def test_urgent_stays_on_screen_only_while_something_urgent_is_left(self):
        a, b = matter('a', shown_at=T0), matter('b', shown_at=T0, severity='high')
        c = matter('c', shown_at=T0)
        slots = on_screen([a, b, c], critical=True)
        a['ended_at'] = T0 + 50
        self.assertTrue(plan(view([a, b, c], slots=slots))[0][0].critical)
        a['ended_at'], b['ended_at'] = None, T0 + 50
        self.assertFalse(plan(view([a, b, c], slots=slots))[0][0].critical)


class Timing(unittest.TestCase):
    def test_groups_before_showing(self):
        ops, at = plan(view([matter('a')], now=T0 + 10))
        self.assertEqual((ops, at), ([], T0 + 30))
        ops, at = plan(view([matter('a', severity='high')], now=T0 + 1))
        self.assertEqual((ops, at), ([], T0 + 5))

    def test_a_steady_stream_does_not_postpone_the_first(self):
        ops, _ = plan(view([matter(f'k{n}', T0 + n * 10) for n in range(4)], now=T0 + 30))
        self.assertEqual(len(ops[0].keys), 4)

    def test_within_the_interval_it_joins_quietly_and_one_banner_comes_later(self):
        a, b = matter('a', shown_at=T0), matter('b', T0 + 60)
        slots = on_screen([a], at=T0)
        (op,), at = plan(view([a, b], now=T0 + 90, slots=slots))
        self.assertEqual((op.kind, op.keys, at), (QUIET, ['a', 'b'], T0 + 300))
        slots = on_screen([a, b], at=T0)
        self.assertEqual(plan(view([a, b], now=T0 + 91, slots=slots)), ([], T0 + 300))
        (op,), _ = plan(view([a, b], now=T0 + 300, slots=slots))
        self.assertEqual(op.kind, APPEAR)

    def test_urgent_does_not_wait_for_the_interval(self):
        a, b = matter('a', shown_at=T0), matter('b', T0 + 60, severity='high')
        (op,), _ = plan(view([a, b], now=T0 + 65, slots=on_screen([a])))
        self.assertEqual((op.kind, op.critical), (APPEAR, True))

    def test_absent_nothing_appears_and_nothing_wakes(self):
        items = [matter('a'), news('n')]
        ops, at = plan(view(items, present=False))
        self.assertEqual((ops, at), ([], T0 + 600))
        self.assertEqual(plan(view([matter('a')], present=False)), ([], None))

    def test_absent_a_resolved_line_goes_but_a_new_one_does_not_join(self):
        a, b, c = matter('a', shown_at=T0), matter('b', shown_at=T0, ended_at=T0 + 9), matter('c', T0 + 20)
        slots = on_screen([a, {**b, 'ended_at': None}])
        (op,), _ = plan(view([a, b, c], present=False, slots=slots))
        self.assertEqual((op.kind, op.keys), (QUIET, ['a']))

    def test_on_return_it_waits_three_seconds(self):
        now = T0 + 9000
        self.assertEqual(plan(view([matter('a')], now=now, present_since=now - 1)), ([], now + 2))
        self.assertEqual(plan(view([matter('a')], now=now, present_since=now - 3))[0][0].kind, APPEAR)

    def test_a_long_absence_brings_back_what_was_not_closed_and_a_short_one_does_not(self):
        now = T0 + 9000
        a = matter('a', shown_at=T0)
        slots = on_screen([a])
        self.assertEqual(plan(view([a], now=now, slots=slots, present_since=now - 5, away_s=600))[0], [])
        self.assertEqual(plan(view([a], now=now, slots=slots, present_since=now - 1, away_s=7200))[0], [])
        (op,), _ = plan(view([a], now=now, slots=slots, present_since=now - 5, away_s=7200))
        self.assertEqual(op.kind, APPEAR)
        a['shown_at'] = now
        self.assertEqual(plan(view([a], now=now + 9, slots=on_screen([a], at=now), present_since=now - 5, away_s=7200))[0], [])

    def test_one_that_got_worse_stays_listed_until_it_appears_again(self):
        a, b = matter('a', shown_at=T0), matter('b', T0 + 100)
        slots = on_screen([a, b])
        self.assertEqual(plan(view([a, b], now=T0 + 101, slots=slots)), ([], T0 + 130))

    def test_old_news_is_not_shown_and_queued_news_is_withdrawn(self):
        self.assertEqual(plan(view([news('n')], now=T0 + 660)), ([], None))
        shown = news('n', shown_at=T0 + 30)
        slots = on_screen([shown], slot=NEWS)
        self.assertEqual(plan(view([shown], now=T0 + 60, slots=slots)), ([], T0 + 600))
        (op,), _ = plan(view([shown], now=T0 + 601, slots=slots))
        self.assertEqual((op.slot, op.kind), (NEWS, WITHDRAW))

    def test_news_keeps_its_own_interval(self):
        items = [news('a', shown_at=T0 + 30), news('b', T0 + 60)]
        slots = on_screen(items[:1], at=T0 + 30, slot=NEWS)
        self.assertEqual(plan(view(items, now=T0 + 100, slots=slots)), ([], T0 + 330))

    def test_seen_and_quiet_for_a_day(self):
        seen = [matter('a', shown_at=T0, seen_at=T0 + 40), matter('b', shown_at=T0, seen_at=T0 + 40)]
        for hours in range(25):
            now = T0 + 60 + hours * 3600
            self.assertEqual(plan(view(seen, now=now, present_since=now - 5, away_s=3000)), ([], None))

    def test_asks_before_showing_and_while_it_is_shown(self):
        a = matter('a', check=['x'])
        (op,), _ = plan(view([a]))
        self.assertEqual((op.kind, op.keys), (CHECK, ['a']))
        (op,), _ = plan(view([a], checked={'a': T0 + 59}))
        self.assertEqual(op.kind, APPEAR)
        a['shown_at'] = T0 + 60
        slots = on_screen([a], at=T0 + 60)
        self.assertEqual(plan(view([a], now=T0 + 70, slots=slots, checked={'a': T0 + 60})), ([], T0 + 360))
        self.assertEqual(plan(view([a], now=T0 + 360, slots=slots, checked={'a': T0 + 60}))[0][0].kind, CHECK)
        self.assertEqual(plan(view([a], now=T0 + 360, slots=slots, checked={'a': T0 + 60}, present=False)), ([], None))

    def test_while_an_explanation_is_prepared_the_decision_slot_is_left_alone(self):
        ops, _ = plan(view([matter('a'), news('n')], frozen=True))
        self.assertEqual([o.slot for o in ops], [NEWS])


class Held(unittest.TestCase):
    def test_an_account_without_usage_holds_the_stopped_supervisions(self):
        account = news('account:usage', ttl=9000)
        items = [account] + [matter(f'supervision:stopped:{n}') for n in range(6)]
        ops, _ = plan(view(items))
        self.assertEqual([(o.slot, o.keys) for o in ops], [(NEWS, ['account:usage'])])
        self.assertEqual(policy.why(items[1], view(items)), 'held by account:usage')
        account['ended_at'] = T0 + 50
        (op,), _ = plan(view(items))
        self.assertEqual((op.slot, len(op.keys)), (DECISION, 6))

    def test_a_held_line_leaves_the_screen(self):
        s, d = matter('supervision:x', shown_at=T0), matter('d', shown_at=T0)
        slots = on_screen([s, d])
        ops, _ = plan(view([s, d, matter('account:usage', seen_at=T0)], slots=slots))
        self.assertEqual((ops[0].kind, ops[0].keys), (QUIET, ['d']))

    def test_muted_is_listed_and_never_shown(self):
        cfg = {**CFG, 'mute': ['noise:*']}
        v = view([matter('noise:1')], cfg=cfg)
        self.assertEqual(plan(v), ([], None))
        self.assertEqual(policy.why(v.items[0], v), 'muted')

    def test_the_reason_of_each_one(self):
        cases = (('on screen', matter('s', shown_at=T0)), ('seen', matter('c', seen_at=T0, shown_at=T0)),
                 ('resolved', matter('r', ended_at=T0)), ('expired', news('e', at=T0 - 900)), ('shown', news('n', shown_at=T0)),
                 ('grouping', matter('g', T0 + 50)))
        v = view([c[1] for c in cases], slots={DECISION: Slot(3, ['s'])})
        self.assertEqual([policy.why(i, v) for _, i in cases], [w for w, _ in cases])
        v.present = False
        self.assertEqual(policy.why(cases[-1][1], v), 'waiting for the return')


if __name__ == '__main__':
    unittest.main()
