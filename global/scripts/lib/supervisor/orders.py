"""The names other pieces call: `orders.events(project)` in a wait, `orders.may_begin(session, piece)` before a change
and `orders.open_of(session)` before a closing (order-ledger D6, D19, D23)."""
import os

from . import order_ledger, order_place

events = order_ledger.events


def may_begin(session, piece=None, directory=None):
    return order_place.may_begin(directory or os.getcwd(), session, piece)


def open_of(session, directory=None):
    return order_ledger.open_of(session, directory or os.getcwd())
