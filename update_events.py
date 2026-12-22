#!/usr/bin/env python3
"""Refresh the agenda in index.html from the event sources.

    python3 update_events.py            # fetch everything, update index.html
    python3 update_events.py --no-ai    # skip Claude, use template descriptions for new events
    python3 update_events.py --dry-run  # fetch and report, but don't write anything

Your own edits live in data/ (see README.md); this script never overwrites them.
"""
import argparse
import json
import re
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

import describe
from sources import DIRECT, FILMS, SOURCES
from sources.common import Blocked, classify, fold, js_dow, place_name, title_key
from sources.plaece import excerpt

ROOT = Path(__file__).resolve().parent
PAGE = ROOT / "index.html"
DATA = ROOT / "data"
EVENTS = DATA / "events.json"              # last generated agenda; also the fallback when a source fails
FILM_LIST = DATA / "films.json"            # last generated film list, with every screening
DESCRIPTIONS = DATA / "descriptions.json"  # event URL -> English one-liner (edit freely)
MANUAL = DATA / "manual.json"              # your own events, tweaks and hidden events
EVERGREEN = DATA / "evergreen.json"        # "Always good" places
VENUES = DATA / "venues.json"              # street address -> venue name (learned automatically; add your own)

# Fields the page uses. Everything else (Dutch text, source name...) stays in data/events.json.
PAGE_FIELDS = ["id", "t", "s", "e", "dates", "days", "time", "cat", "where", "town", "d", "nl", "url", "img", "price", "en",
               "c", "io", "slot", "v", "hl", "isNew", "noIdea", "dry", "calm", "long", "short", "months", "cost", "priceNote"]
FILM_FIELDS = ["id", "t", "url", "img", "still", "d", "dir", "cast", "genre", "lang", "subs", "dur", "age", "stars", "en", "kids", "special", "from"]
START, END = "/* AGENDA:START", "/* AGENDA:END */"


def load(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def days_of(ev):
    """Every day (YYYY-MM-DD) an event is on; exhibitions count as one shared 'day'."""
    if ev.get("dates"):
        return set(ev["dates"])
    if ev.get("cat") == "Exhibition" or not ev.get("s"):
        return {"expo"}
    s = date.fromisoformat(ev["s"])
    if ev.get("days") or ev.get("weekly") is not None:
        on = ev.get("days") or [ev["weekly"]]
        e = min(date.fromisoformat(ev.get("e") or "9999-12-31"), s + timedelta(90))
        return {(s + timedelta(n)).isoformat() for n in range((e - s).days + 1) if js_dow(s + timedelta(n)) in on}
    e = date.fromisoformat(ev.get("e") or ev["s"])
    return {(s + timedelta(n)).isoformat() for n in range(min((e - s).days, 60) + 1)}


# Words that say nothing about which event it is.
FILLER = set("the and van een het met voor over uit aan bij naar live leiden leids leidse concert tribute aan party avond night evening show voorstelling theater "
             "candlelight tentoonstelling expositie exhibition workshop workshops lezing try out tryout premiere reprise special editie edition".split())


def words(text):
    return {w for w in re.findall(r"[a-z0-9]{3,}", fold(text)) if w not in FILLER}


def fingerprint(ev):
    return title_key(ev["t"]), words(ev["t"]), days_of(ev)


def same_event(a, b, fa, fb):
    """Do two listings describe one event? Same id, or the same day with matching title and time."""
    if a["id"] == b["id"]:
        return True
    (ka, ta, da), (kb, tb, db) = fa, fb
    if ka == kb and "Exhibition" in (a.get("cat"), b.get("cat")) and max(len(da), len(db)) > 3:
        return True   # one site calls it an exhibition, the other lists its opening days
    if not da & db:
        return False
    if ka == kb or (min(len(ka), len(kb)) >= 8 and (ka.startswith(kb) or kb.startswith(ka))):
        return True
    shared = ta & tb
    if not shared or max(len(da), len(db)) > 3 * min(len(da), len(db)):
        return False   # "Ice rink" (two weeks) isn't "Silent disco at the ice rink" (one night)
    if a.get("time") and b.get("time"):
        (h1, m1), (h2, m2) = (map(int, ev["time"].split(":")) for ev in (a, b))
        if abs(h1 * 60 + m1 - h2 * 60 - m2) > 30:
            return False
    overlap = len(shared) / min(len(ta), len(tb))
    if overlap >= 0.6 and (len(shared) > 1 or max(map(len, shared)) >= 6):
        return True
    return overlap >= 0.34 and bool(words(a["where"]) & words(b["where"])) and a.get("s") == b.get("s")


def merge(lists):
    """Combine sources in order of preference; a later duplicate only fills in missing details."""
    merged = []   # (event, fingerprint)
    for events in lists:
        for ev in events:
            f = fingerprint(ev)
            twin = next((m for m, fm in merged if same_event(m, ev, fm, f)), None)
            if twin is None:
                merged.append((ev, f))
                continue
            for field in ("time", "price", "genre", "img", "d", "en"):
                if twin.get(field) is None and ev.get(field) is not None:
                    twin[field] = ev[field]
            if len(ev.get("nl") or "") > len(twin.get("nl") or ""):
                twin["nl"] = ev["nl"]
            if not twin.get("catSure") and ev.get("catSure"):
                twin["cat"], twin["catSure"] = ev["cat"], True
            if ev["src"] in DIRECT and twin["src"] not in DIRECT and twin["src"] != "manual":
                twin["alt"] = twin.get("alt", []) + [twin["url"]]
                twin["url"] = ev["url"]   # straight to the venue's tickets
    return [ev for ev, _ in merged]


def cost_level(price):
    if price is None:
        return None
    return 0 if price == 0 else 1 if price <= 15 else 2 if price <= 40 else 3


def windows(today):
    """Same date windows as the page, for the summary."""
    dow = js_dow(today)
    if dow in (5, 6, 0):
        weekend = (today, today + timedelta((7 - dow) % 7))
    else:
        weekend = (today + timedelta(6 - dow), today + timedelta(7 - dow))
    return {"Today": (today, today), "This weekend": weekend, "Next 7 days": (today, today + timedelta(6)), "After that": (today + timedelta(7), date.max)}


def in_window(ev, a, b):
    return any(a.isoformat() <= d <= b.isoformat() for d in days_of(ev) if d != "expo")


def film_row(film):
    """A film the way the page wants it. Screenings get short: "20:30 T1 138003 3D" is 20:30 in
    Trianon 1, ticket 138003, in 3D (T = Trianon, L = Lido, K = Kijkhuis)."""
    row = {k: film[k] for k in FILM_FIELDS if film.get(k) not in (None, "", [])}
    row["shows"] = {day: [" ".join([t, room[0] + room.split()[-1][:1], ticket, *label]).strip() for t, room, ticket, *label in times]
                    for day, times in film["shows"]}
    return row


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--days", type=int, default=365, help="how far ahead to collect events (default 365)")
    ap.add_argument("--no-ai", action="store_true", help="don't call Claude for descriptions")
    ap.add_argument("--dry-run", action="store_true", help="report only, write nothing")
    ap.add_argument("--debug", action="store_true", help="print the full error when a source fails")
    args = ap.parse_args()

    today = date.today()
    horizon = today + timedelta(days=args.days)
    previous = load(EVENTS, [])
    previous_films = load(FILM_LIST, [])
    descriptions = load(DESCRIPTIONS, {})
    manual = load(MANUAL, {"events": [], "patch": {}, "hide": []})
    evergreen = load(EVERGREEN, [])

    print(f"Collecting events from {today} to {horizon}")
    problems = []

    def collect(src):
        """One source's events; when it fails, what we still had from its last good run."""
        try:
            found = src.fetch(today, horizon)
            if not found:
                raise RuntimeError("returned nothing; the page layout may have changed")
            return [x for x in found if x], None   # [{}] means: worked, but nothing on
        except Blocked as e:
            why = f"robots.txt disallows {e}"
        except Exception as e:  # keep going: one broken source shouldn't stop the rest
            why = f"{type(e).__name__}: {e}"
            if args.debug:
                traceback.print_exc()
        return None, why

    # The sources are different sites, so they can be read side by side; `get` keeps its
    # distance per site. The slowest one (Visit Leiden, the cinemas) takes about two minutes.
    with ThreadPoolExecutor(len(SOURCES) + 1) as pool:
        films, *results = pool.map(collect, [FILMS, *SOURCES])
    collected = []
    for src, (events, why) in zip(SOURCES, results):
        if why:
            events = [{k: v for k, v in ev.items() if not (ev.get("auto") and k in ("d", "auto"))} for ev in previous
                      if ev.get("src") == src.NAME and (ev.get("e") or (ev.get("days") and "9999") or ev.get("s") or "") >= today.isoformat()]
            problems.append(f"{src.NAME}: {why}")
            print(f"  {src.NAME:<30} FAILED, kept {len(events)} events from the last good run ({why})")
        else:
            print(f"  {src.NAME:<30} {len(events):>4} events")
        collected.append(events)
    films, why = films
    if why:
        films = previous_films
        problems.append(f"{FILMS.NAME}: {why}")
        print(f"  {FILMS.NAME:<30} FAILED, kept {len(films)} films from the last good run ({why})")
    films = [{**f, "shows": [d for d in f["shows"] if d[0] >= today.isoformat()]} for f in films]
    films = [f for f in films if f["shows"] or f.get("from", "") >= today.isoformat()]
    print(f"  {FILMS.NAME:<30} {len(films):>4} films, {sum(len(d[1]) for f in films for d in f['shows'])} screenings")

    # Venue names: listings often give only a street address. Learn address -> name from events
    # that have both, keep what you've added by hand, and fill in the rest.
    venues = load(VENUES, {})
    numbered = lambda a: bool(a and re.search(r"\d", a))   # "Nieuwe Rijn" alone could be anything
    found = [ev for events in collected for ev in events]
    for ev in found:
        if numbered(ev.get("addr")) and ev["where"] != ev["addr"] and ev["addr"] not in venues:
            venues[ev["addr"]] = ev["where"]
    for ev in found:
        if numbered(ev.get("addr")) and ev["where"] == ev["addr"]:
            ev["where"] = venues.get(ev["addr"], ev["addr"])
        ev["where"] = place_name(ev["where"])

    # Your own events come first, so they win over a scraped duplicate.
    mine = [{"src": "manual", "catSure": True, **ev} for ev in manual.get("events", [])
            if (ev.get("e") or ev.get("s") or "9999") >= today.isoformat() or ev.get("weekly") is not None]
    events = merge([mine] + collected)
    hidden = set(manual.get("hide", []))
    known_as = lambda ev: [k for k in (ev.get("url"), *ev.get("alt", []), ev["id"]) if k]
    events = [ev for ev in events if not hidden & set(known_as(ev))]

    for ev in events:
        # Now that a venue's own genre and all the text are together, settle the category.
        if ev["src"] != "manual" and ev.get("cat") not in ("Exhibition", "Film", "Sport"):
            ev["cat"] = classify(ev["t"], ev.get("nl", "") + " " + (ev.get("d") or ""), ev.get("genre", ""), ev["cat"] if ev.get("catSure") else None, ev["where"])
            if ev["cat"] == "Exhibition":
                ev["cat"] = "Culture"
        # "31 december - 1 januari" is one night out that ends after midnight.
        if ev.get("s") and ev.get("time", "") >= "18:00" and (ev["cat"] == "Party" or ev["s"].endswith("12-31")) \
                and ev.get("e") == (date.fromisoformat(ev["s"]) + timedelta(1)).isoformat():
            ev["e"] = ev["s"]
        if re.search(r"\((en|english)\)|language no problem|\binternational (stand|comedy)|comedy night international", ev["t"], re.I):
            ev["en"] = 1
        if ev.get("weekly") is not None:
            ev["days"] = [ev.pop("weekly")]
    for ev in events:
        patch = next((manual["patch"][k] for k in known_as(ev) if k in manual.get("patch", {})), None)
        if patch:
            ev.update(patch)

    # Descriptions: yours/cached first, then Claude for new events, then templates.
    cached = lambda ev: next((descriptions[k] for k in known_as(ev) if k in descriptions), None)
    for film in films:
        film["cat"], film["where"] = "Film", FILMS.NAME
    need = [ev for ev in events + films if not cached(ev) and not ev.get("d")]
    written = describe.with_claude(need) if need and not args.no_ai and not args.dry_run else {}
    for film in films:
        if film["id"] in written:
            descriptions[film["url"]] = written[film["id"]]["d"]
        film["d"] = cached(film)
    for ev in events:
        w = written.get(ev["id"])
        if w:
            descriptions[ev["url"]] = w["d"]
            if not ev.get("catSure") and w.get("cat"):
                ev["cat"] = w["cat"]
        ev["d"] = cached(ev) or ev.get("d")   # a text you wrote wins over the source's own
        if not ev.get("d"):
            ev["d"], ev["auto"] = describe.template(ev), 1
        level = cost_level(ev.get("price"))
        if level is not None and "c" not in ev:
            ev["c"] = level
        if ev.get("town") == "Leiden":
            ev.pop("town")
    events.sort(key=lambda ev: (ev.get("s") or ev.get("e") or "", ev["t"]))

    # Summary per section, like the page shows it.
    print(f"\n{len(events)} events after merging duplicates")
    for name, (a, b) in windows(today).items():
        print(f"  {name:<14} {sum(1 for ev in events if ev['cat'] != 'Exhibition' and in_window(ev, a, b)):>4}")
    print(f"  {'Exhibitions':<14} {sum(1 for ev in events if ev['cat'] == 'Exhibition'):>4}")
    print(f"  {'Every week':<14} {sum(1 for ev in events if ev.get('days')):>4}")
    print(f"  {'Always good':<14} {len(evergreen):>4}")
    if problems:
        print("\nProblems (see README.md, 'When a source breaks'):")
        for p in problems:
            print("  - " + p)

    if args.dry_run:
        print("\nDry run: nothing written (except newly found start times in data/allevents.json).")
        return
    save(EVENTS, events)
    save(FILM_LIST, films)
    save(DESCRIPTIONS, dict(sorted(descriptions.items())))
    save(VENUES, dict(sorted(venues.items())))

    page = PAGE.read_text(encoding="utf-8")
    a, b = page.find(START), page.find(END)
    if a < 0 or b < 0:
        sys.exit("index.html has no AGENDA:START/AGENDA:END markers; can't update it.")

    def slim(ev):
        """What the page needs. Without an English text it gets the start of the Dutch one, marked as such."""
        row = {k: ev[k] for k in PAGE_FIELDS if ev.get(k) is not None}
        if ev.get("auto"):
            row.pop("d", None)
        if ev.get("auto") and ev.get("nl"):
            row["nl"] = excerpt(ev["nl"], 220)
        else:
            row.pop("nl", None)
        return row

    js = lambda rows: "[\n" + ",\n".join(json.dumps(slim(r), ensure_ascii=False).replace("</", "<\\/") for r in rows) + "\n]"
    sources = ", ".join(src.NAME for src in [*SOURCES, FILMS])
    compact = lambda v: json.dumps(v, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    block = (f"{START} (written by update_events.py; edit data/*.json instead) */\n"
             f"const UPDATED = {json.dumps(today.isoformat())};\n"
             f"const SOURCES = {json.dumps(sources, ensure_ascii=False)};\n"
             f"const AGENDA = {js(events)};\n"
             f"const FILMS = [\n" + ",\n".join(compact(film_row(f)) for f in films) + "\n];\n"
             f"const EVERGREEN = {js(evergreen)};\n")
    PAGE.write_text(page[:a] + block + page[b:], encoding="utf-8")
    print(f"\nUpdated {PAGE.name}. Upload it to your host to publish.")


if __name__ == "__main__":
    main()
