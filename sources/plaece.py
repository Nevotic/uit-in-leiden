"""Shared reader for the regional tourism sites that run on the Plaece platform:
Visit Leiden, Leiden International Centre and Visit Duin- & Bollenstreek.

Every listing page embeds a schema.org ItemList of Events as JSON-LD, with the real show
times (eventSchedule: up to the next 30), the venue and ticket prices. The number in an
event's address is its id in the platform, the same in every language and on every site.
"""
import re
from collections import defaultdict
from datetime import date, timedelta
from urllib.parse import quote

from .common import KIDS, classify, clean, fold, for_adults, get, ld_json, local, nice_title, parse_price, shape_dates, town_name

MAX_PAGES = 60
# The platform's keyword filters, in Dutch and English -> our category.
KEYWORDS = {
    "Muziek": "Music", "Music": "Music",
    "Theater en Toneel": "Theatre", "Theater": "Theatre",
    "Tentoonstellingen": "Exhibition", "Exhibitions": "Exhibition",
    "Wandelen": "Outdoors", "Wetenschap": "Talks", "Science": "Talks",
    "Workshops": "Social", "Kids": "kids",
}


# Listings without a venue usually name it in the text.
HOSTS = re.compile(r"Museum De Lakenhal|Rijksmuseum van Oudheden|Rijksmuseum Boerhaave|Wereldmuseum Leiden|Naturalis|Hortus botanicus|Pieterskerk|Hooglandse Kerk|Marekerk|Stadsgehoorzaal")


def walk(base: str, keyword: str = "") -> dict:
    """{id: item} for a listing: follow the pages until one brings nothing new."""
    out = {}
    query = f"keyword%5B%5D={quote(keyword)}&" if keyword else ""
    for page in range(1, MAX_PAGES + 1):
        new = 0
        for block in ld_json(get(f"{base}?{query}page={page}")):
            if block.get("@type") != "ItemList":
                continue
            for el in block.get("itemListElement", []):
                it = el.get("item") or {}
                num = re.search(r"/(\d{5,})/", it.get("URL") or "")
                if num and num.group(1) not in out:
                    out[num.group(1)] = it
                    new += 1
        if not new:
            break
    return out


def tagged(base: str, keywords: list) -> tuple:
    """All items of a listing plus {id: {keyword, ...}} from its keyword filters."""
    items, tags = walk(base), defaultdict(set)
    for kw in keywords:
        for num, it in walk(base, kw).items():
            tags[num].add(kw)
            items.setdefault(num, it)
    return items, tags


def tidy(text) -> str:
    """Description as plain text: no markup, no *emphasis*, no trailing half sentences."""
    return re.sub(r"[*_]{1,2}(\S.*?\S)[*_]{1,2}", r"\1", clean(text)).strip()


def excerpt(text, limit: int = 170) -> str:
    """The first sentence or two of a description, enough to know what something is."""
    text = tidy(text)
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    return cut[:end + 1] if end > 60 else cut[:cut.rfind(" ")].rstrip(",;:– -") + "…"


def normalise(num: str, it: dict, kw: set, today: date, horizon: date, name: str, prefix: str = "vl-"):
    title = nice_title(it.get("name", ""))
    text = tidy(it.get("description"))
    if not title or not for_adults(title):
        return None
    loc = it.get("location") or {}
    addr = loc.get("address") or {}
    street = clean(addr.get("streetAddress"))
    hints = [KEYWORDS[k] for k in kw if KEYWORDS.get(k) not in (None, "kids")]

    where = clean(loc.get("name")) or street or next((m.group(0) for m in [HOSTS.search(text)] if m), town_name(addr.get("addressLocality")))
    # "Lezing, de erfenis van..." -> the page already says it's a talk.
    title = re.sub(r"^(expositie|tentoonstelling|exhibition|lezing|workshop|film|concert|jazzconcert|klassiek concert|theater)[,:] +(\w)", lambda m: m.group(2).upper(), title, flags=re.I)
    ev = {
        "id": prefix + num,
        "t": title,
        "where": where,
        "town": town_name(addr.get("addressLocality")),
        "url": it["URL"],
        "src": name,
        "nl": text[:700],
    }
    if street:
        ev["addr"] = street
    images = it.get("image") or []
    images = [images] if isinstance(images, str) else images
    if images:
        ev["img"] = images[0]
    prices = [p for p in (parse_price(o.get("price")) for o in it.get("offers") or []) if p is not None]
    if prices:
        ev["price"] = min(prices)

    sessions = [local(s["startDate"]) for s in it.get("eventSchedule") or [] if s.get("startDate")]
    upcoming = sorted({d for d, _ in sessions if d >= today})
    end = None
    if it.get("endDate"):
        d, t = local(it["endDate"])
        end = d if t else d - timedelta(days=1)   # stored as "until midnight of the next day"
        if end < today:
            return None

    cat = classify(nice_title(it.get("name", "")), text, hint=next(iter(hints), None), where=where)
    if "Kids" in kw and "Exhibition" not in hints and cat not in ("Exhibition", "Sport") and (cat != "Social" or KIDS.search(fold(text))):
        return None   # an ice rink or a museum show is for everyone, a treasure hunt in the park isn't
    # An exhibition is open for weeks. A museum night about one is an ordinary event.
    one_off = upcoming and end and (end - upcoming[0]).days <= 3 and len(upcoming) <= 3
    if ("Exhibition" in hints or cat == "Exhibition") and not one_off:
        if not end:
            return None
        ev.update(e=end.isoformat(), cat="Exhibition", catSure=True)
        if upcoming and upcoming[0] > today + timedelta(days=7):
            ev["s"] = upcoming[0].isoformat()   # not open yet
        return ev

    shaped = shape_dates(sessions, today, horizon, end)
    if not shaped:
        return None
    ev.update(shaped, cat=cat if cat != "Exhibition" else "Culture", catSure=bool(hints))
    return ev
