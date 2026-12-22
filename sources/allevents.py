"""AllEvents (https://allevents.in/leiden): events people post on Facebook, Eventbrite and Fever.

Brings in what the official agendas miss: candlelight concerts, salsa nights, gigs in small
venues. The city page lists them as schema.org Events with a date but no time; the time is on
each event's own page, which is fetched once and remembered in data/allevents.json.
"""
import html
import json
import re
import urllib.error
from datetime import date, datetime, timezone
from pathlib import Path

from .common import clean, for_adults, get, ld_json, nice_title, parse_price

NAME = "AllEvents"
URL = "https://allevents.in/leiden"
TIMES = Path(__file__).resolve().parent.parent / "data" / "allevents.json"
# These have their own source, with better data.
COVERED = re.compile(r"\bnobel\b|scheltema|schouwburg|ins blau", re.I)
VENUES = [   # street address or odd spelling -> the name people use
    (r"middelstegracht 123|q-?bus", "Qbus"), (r"burgsteeg 14|burcht", "Grand Café De Burcht"), (r"middelstegracht 36", "Resistor"),
    (r"rapenburg 28|oudheden", "Rijksmuseum van Oudheden"), (r"stadsgehoorzaal", "Stadsgehoorzaal"), (r"paulus", "Cultuurhuis De Paulus"),
    (r"apothekersdijk 33", "Apothekersdijk 33"),
]


def _venue(name: str) -> str:
    for pattern, venue in VENUES:
        if re.search(pattern, name, re.I):
            return venue
    return re.split(r",| \| ", name)[0].strip()


def _start_time(url: str) -> str:
    try:
        start = re.search(r"start_time\W{1,4}(\d{10})", get(url))
    except (urllib.error.URLError, TimeoutError):
        return ""   # then the page just doesn't show a time
    # The number is the local start time counted as if Leiden were on UTC.
    return datetime.fromtimestamp(int(start.group(1)), timezone.utc).strftime("%H:%M") if start else ""


def fetch(today: date, horizon: date) -> list:
    try:
        known = json.loads(TIMES.read_text(encoding="utf-8"))
    except FileNotFoundError:
        known = {}
    events, times = [], {}
    for it in ld_json(get(URL)):
        if it.get("@type") != "Event" or not it.get("startDate"):
            continue
        day = date.fromisoformat(it["startDate"][:10])
        title = re.sub(r"\s*\*+.*$|\s*\|\s*Leiden\b.*$|[^\w\s&'’!?.,:;+()/–|-]", "", nice_title(it.get("name", ""))).strip(" |-")
        loc = it.get("location") or {}
        place = clean(loc.get("name"))
        town = clean((loc.get("address") or {}).get("addressLocality"))
        if not today <= day <= horizon or not title or not for_adults(title) or (COVERED.search(place + " " + title) and "candlelight" not in title.lower()):
            continue
        if town != "Leiden" or re.search(r"rhenen|den haag|the hague|online", place, re.I):
            continue
        num = it["url"].rstrip("/").rsplit("/", 1)[-1]
        if num not in known:
            known[num] = _start_time(it["url"])
        times[num] = known[num]
        offers = it.get("offers") or []
        offers = [offers] if isinstance(offers, dict) else offers
        ev = {
            "id": "ae-" + num, "t": title, "where": _venue(place), "town": "Leiden", "url": it["url"], "src": NAME,
            "nl": clean(it.get("description"))[:700], "s": day.isoformat(), "e": day.isoformat(),
        }
        if times[num] and times[num] != "00:00":
            ev["time"] = times[num]
        price = next((p for p in (parse_price(o.get("lowPrice") or o.get("price")) for o in offers) if p), None)
        if price:
            ev["price"] = price
        if isinstance(it.get("image"), str):
            ev["img"] = html.unescape(it["image"])
        events.append(ev)
    if events:
        TIMES.write_text(json.dumps(times, indent=1) + "\n", encoding="utf-8")
    return events
