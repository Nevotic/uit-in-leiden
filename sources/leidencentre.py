"""Leiden International Centre (https://www.leideninternationalcentre.nl/living-here/events).

The calendar for internationals, in English. Same platform and ids as Visit Leiden, plus the
regular things Visit Leiden leaves out: quiz nights, markets, observatory tours, game nights.
Everything on it works without Dutch, so its events get `en`.
"""
from datetime import date

from . import plaece

NAME = "Leiden International Centre"
BASE = "https://www.leideninternationalcentre.nl/living-here/events"


def fetch(today: date, horizon: date) -> list:
    items, tags = plaece.tagged(BASE, ["Exhibitions", "Kids", "Workshops"])
    events = []
    for num, it in items.items():
        ev = plaece.normalise(num, it, tags[num], today, horizon, NAME)
        if ev:
            ev["en"] = 1   # works without Dutch
            if it.get("description"):
                ev["d"] = plaece.excerpt(it["description"])
            events.append(ev)
    return events
