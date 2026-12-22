"""Visit Leiden UITagenda (https://www.visitleiden.nl/nl/agenda) and its English edition.

The Dutch agenda is the complete one. The English calendar has the same events under the same
ids for part of them; where it does, the page shows the English title, text and link.
"""
from datetime import date

from . import plaece

NAME = "Visit Leiden"
BASE = "https://www.visitleiden.nl/nl/agenda"
ENGLISH = "https://www.visitleiden.nl/en/event-calendar"


def fetch(today: date, horizon: date) -> list:
    dutch, tags = plaece.tagged(BASE, ["Muziek", "Theater en Toneel", "Tentoonstellingen", "Wandelen", "Wetenschap", "Kids"])
    english, more = plaece.tagged(ENGLISH, ["Exhibitions", "Kids"])
    for num, kws in more.items():
        tags[num] |= kws

    events = []
    for num, it in {**english, **dutch}.items():
        ev = plaece.normalise(num, it, tags[num], today, horizon, NAME)
        if not ev:
            continue
        if num in english:
            en = english[num]
            ev.update(t=plaece.nice_title(en["name"]), url=en["URL"])
            if num in dutch:
                ev["alt"] = [it["URL"]]   # your notes in data/ may be filed under the Dutch address
            if en.get("description"):
                ev["d"] = plaece.excerpt(en["description"])
        events.append(ev)
    return events
