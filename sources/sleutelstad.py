"""Sleutelstad (https://sleutelstad.nl/agenda/), the local broadcaster's agenda.

Good for the small places: Wibar, Resistor, De Generator, neighbourhood markets. No feed, so we
read the cards on the agenda page. The times on it can't be trusted: whatever Sleutelstad imports
is shown in UTC, an hour early (two in summer), while hand-typed entries are right. So we take
the date and leave the time to the event's page. It's last in line: other sources win.
"""
import re
from datetime import date

from .common import clean, for_adults, get, nice_title

NAME = "Sleutelstad"
URL = "https://sleutelstad.nl/agenda/"
MONTHS = {m: i for i, m in enumerate("januari februari maart april mei juni juli augustus september oktober november december".split(), 1)}
# These venues have their own source, with the right times.
COVERED = re.compile(r'data-tags="[^"]*(nobel|schouwburg|stadsgehoorzaal|caat|ins blau|scheltema)', re.I)


def _dates(label: str, today: date):
    """'Woensdag 23 december van ...' or '30 december t/m 31 december' -> (first, last)."""
    found = []
    for d, m in re.findall(r"(\d{1,2}) (\w+)", label):
        if m in MONTHS:
            found.append(date(today.year + (MONTHS[m] < today.month - 1), MONTHS[m], int(d)))
    return (found[0], found[-1]) if found else None


def fetch(today: date, horizon: date) -> list:
    events = []
    for card in get(URL).split('programma__item">')[1:]:
        link = re.search(r'href="(https://sleutelstad\.nl/agenda/[^"]+)"', card)
        title = nice_title((re.search(r"<h4>(.*?)</h4>", card, re.S) or [None, ""])[1])
        when = _dates(clean((re.search(r'<div class="label[^>]*>(.*?)</div>', card, re.S) or [None, ""])[1]).lower(), today)
        if not link or not when or not title or not for_adults(title):
            continue
        first, last = when
        nights = (last - first).days
        if nights > 3 or not today <= first <= horizon:   # exhibitions come from Visit Leiden
            continue
        if COVERED.search(card):
            continue
        body = re.search(r"</h4>(.*?)</div>", card, re.S)
        img = re.search(r'<img[^>]*src="([^"?]+)', card)
        tags = clean((re.search(r'data-tags="([^"]*)"', card) or [None, ""])[1])
        town = next((t for t in ("Leiderdorp", "Oegstgeest", "Voorschoten", "Wassenaar", "Zoeterwoude") if t in tags), "Leiden")
        where = re.sub(r"^(Cultuur|Marathon|Leiden|Leiderdorp|Oegstgeest|Voorschoten|Wassenaar|Zoeterwoude|\s)+(?=\S)", "", tags) or town
        events.append({
            "id": "ss-" + link.group(1).rstrip("/").rsplit("/", 1)[-1][:60],
            "t": title,
            "where": where,
            "town": town,
            "url": link.group(1),
            "src": NAME,
            "nl": clean(body.group(1) if body else "")[:700],
            "s": first.isoformat(),
            # "30 december t/m 31 december" is one night out that ends after midnight.
            "e": (last if nights > 1 else first).isoformat(),
            **({"img": img.group(1)} if img else {}),
        })
    return events
