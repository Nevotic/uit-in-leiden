"""ZZ Leiden, the city's professional basketball club (https://www.eredivisiebasketballleiden.nl).

The schedule page has a table per month: date, time, venue, and "home - away". Only home games.
"""
import re
from datetime import date

from .common import clean, get

NAME = "ZZ Leiden"
SITE = "https://www.eredivisiebasketballleiden.nl"
URL = SITE + "/wedstrijden/data-eredivisie"
MONTHS = {m: i for i, m in enumerate("januari februari maart april mei juni juli augustus september oktober november december".split(), 1)}


def fetch(today: date, horizon: date) -> list:
    events, games = [], 0
    for month, year, table in re.findall(r"<h3>\s*(\w+) (\d{4})\s*</h3>(.*?)</table>", get(URL), re.S):
        if month.lower() not in MONTHS:
            continue
        for row in re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.S):
            cell = {k: v for k, v in re.findall(r'<td data-label="(\w+)">(.*?)</td>', row, re.S)}
            day = re.search(r"(\d{1,2})", clean(cell.get("Datum")))
            home, _, away = clean(cell.get("Naam")).partition(" - ")
            if not day or not away:
                continue
            games += 1
            when = date(int(year), MONTHS[month.lower()], int(day.group(1)))
            if "Leiden" not in home or not today <= when <= horizon:
                continue
            link = re.search(r'href="([^"]*game=(\d+))"', cell["Naam"])
            time = re.search(r"\d{2}:\d{2}", clean(cell.get("Tijd")))
            events.append({
                "id": "zz-" + (link.group(2) if link else when.isoformat()),
                "t": f"ZZ Leiden – {away}",
                "where": clean(cell.get("Locatie")).split(",")[0] or "Sportcomplex 1574",
                "town": "Leiden",
                "url": SITE + link.group(1) if link else URL,
                "src": NAME,
                "cat": "Sport",
                "catSure": True,
                "d": "Home game of Leiden's professional basketball team in the Dutch-Belgian BNXT League.",
                "s": when.isoformat(),
                "e": when.isoformat(),
                **({"time": time.group(0)} if time else {}),
            })
    if not games:
        raise RuntimeError("found no games; the page layout may have changed")
    return events or [{}]   # a quiet stretch or the summer break isn't an error
