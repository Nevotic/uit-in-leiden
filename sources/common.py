"""Shared helpers for the event sources: polite fetching and text cleanup."""
import html
import json
import re
import time
import unicodedata
import urllib.error
import urllib.request
import urllib.robotparser
from collections import Counter
from datetime import date, datetime, timedelta
from typing import Optional
from urllib.parse import quote, urlsplit

USER_AGENT = "UitInLeiden/1.0 (personal what's-on page; fetches once a day)"
DELAY_SECONDS = 1.5      # pause between requests to the same host
TIMEOUT_SECONDS = 30

_last_request = {}       # host -> time of last request
_robots = {}             # host -> RobotFileParser (or None if robots.txt was unreachable)


class Blocked(Exception):
    """robots.txt disallows this URL."""


def _robots_for(url: str):
    parts = urlsplit(url)
    host = f"{parts.scheme}://{parts.netloc}"
    if host not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            req = urllib.request.Request(host + "/robots.txt", headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as r:
                rp.parse(r.read().decode("utf-8", "replace").splitlines())
        except urllib.error.HTTPError as e:
            # 4xx means "no robots.txt": everything is allowed. 5xx: be careful and stop.
            rp.parse([] if e.code < 500 else ["User-agent: *", "Disallow: /"])
        except (urllib.error.URLError, TimeoutError):
            rp = None
        _robots[host] = rp
    return _robots[host]


def get(url: str, retries: int = 2) -> str:
    """GET a URL as text, respecting robots.txt and a per-host delay."""
    url = quote(url, safe=":/?&=%#+,;@!$'()*~[]")   # addresses with an é in them
    rp = _robots_for(url)
    if rp is not None and not rp.can_fetch(USER_AGENT, url):
        raise Blocked(url)
    host = urlsplit(url).netloc
    wait = DELAY_SECONDS - (time.monotonic() - _last_request.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept-Language": "nl,en;q=0.8"})
    for attempt in range(retries + 1):
        try:
            _last_request[host] = time.monotonic()
            with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as r:
                return r.read().decode(r.headers.get_content_charset() or "utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code < 500 or attempt == retries:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == retries:
                raise
        time.sleep(DELAY_SECONDS * (attempt + 2))
    raise RuntimeError("unreachable")


def get_json(url: str):
    return json.loads(get(url))


def ld_json(page: str) -> list:
    """All JSON-LD objects on a page (lists flattened); malformed blocks are skipped."""
    out = []
    for raw in re.findall(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            continue
        out.extend(data if isinstance(data, list) else [data])
    return out


def clean(text: Optional[str]) -> str:
    """Strip tags, unescape entities (twice: some sites double-escape) and collapse whitespace."""
    if not text:
        return ""
    text = html.unescape(html.unescape(str(text)))
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def nice_title(title: str) -> str:
    """Tame SHOUTING TITLES into sentence case; leave normal titles alone."""
    title = clean(title)
    letters = [c for c in title if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.8 and len(letters) > 6:
        title = title.lower().capitalize()
    return title


def fold(text: str) -> str:
    return unicodedata.normalize("NFD", text.lower()).encode("ascii", "ignore").decode()


def title_key(title: str) -> str:
    """Loose key for spotting the same event listed by two sources."""
    t = fold(title)
    t = re.sub(r"\(.*?\)", " ", t)
    t = re.sub(r"\b(concert|voorstelling|premiere|leiden|live|in|de|het|een|the|a)\b", " ", t)
    return re.sub(r"[^a-z0-9]+", "", t)[:32]


def parse_price(value) -> Optional[float]:
    """'€ 15,00', '12.50 pin/cash', 'Gratis', 'Vanaf € 15' -> number (0 for free)."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    s = str(value).lower()
    if "gratis" in s or "free" in s or s.strip() in ("0", "0.00", "0,00"):
        return 0.0
    m = re.search(r"(\d+)(?:[.,](\d{1,2}))?", s)
    return float(f"{m.group(1)}.{m.group(2) or 0}") if m else None


def town_name(locality: Optional[str]) -> str:
    if not locality or fold(locality).startswith("leide") and fold(locality)[:9] != "leiderdor":
        return "Leiden"   # also "Leide", "Leiden "
    if fold(locality).startswith("noordwijk") and not fold(locality).startswith("noordwijkerhout"):
        return "Noordwijk"   # "Noordwijk aan Zee", "Noordwijk Binnen", "Noordwijk Zh"
    return " ".join(w if w in ("aan", "den", "de", "op") else w.capitalize() for w in locality.strip().lower().split())


# One name per place, however a listing spells it.
PLACES = [
    (r"^nobel\b", "Nobel"), (r"cafe caat", "Café Caat"), (r"aalmarktzaal", "Stadsgehoorzaal (Aalmarktzaal)"), (r"breezaal", "Stadsgehoorzaal (Breezaal)"),
    (r"^(de )?stadsgehoorzaal", "Stadsgehoorzaal"), (r"^scheltema", "Scheltema"), (r"\bq-?bus|^123 middelste|^middelste ?gracht 123", "Qbus"),
    (r"(comedy club|grand cafe) de burcht", "Grand Café De Burcht"), (r"floating ice rink|drijvende ijsbaan", "Drijvende IJsbaan"),
    (r"bib\w*theek nieuwstraat|bplusc,? nieuwstraat", "BplusC, Nieuwstraat"), (r"^theater de generator", "Theater De Generator"), (r"kijkhuis", "Kijkhuis"),
    (r"^hooglandse kerkgracht 17$", "Het Weeshuis"), (r"^rapenburg 19$", "Japanmuseum SieboldHuis"), (r"^kort galgewater 21$", "Stadstimmerwerf"),
]


def place_name(where: str) -> str:
    return next((name for pattern, name in PLACES if re.search(pattern, fold(where))), where)


def iso(d: date) -> str:
    return d.isoformat()


def js_dow(d: date) -> int:
    """Weekday the way the page counts it: Sunday = 0 ... Saturday = 6."""
    return (d.weekday() + 1) % 7


def local(dt: str):
    """'2026-10-11T15:00:00' (+offset or not) -> (date, 'HH:MM' or None)."""
    d = datetime.fromisoformat(dt[:19])
    return d.date(), (d.strftime("%H:%M") if (d.hour, d.minute) != (0, 0) else None)


def shape_dates(sessions, today: date, horizon: date, end: Optional[date] = None, max_dates: int = 8) -> Optional[dict]:
    """Turn (date, "HH:MM" or None) sessions into the page's date fields.

    One day                         -> s == e
    Consecutive days                -> an s..e range
    A few scattered days            -> s..e plus a `dates` list
    Many days on fixed weekdays     -> `days` (weekdays, Sunday = 0): "every Tuesday"
    Many days, nearly every day     -> an s..e range when it ends some time (an ice rink),
                                       None when it doesn't (a museum route: not an event)
    "Many" is more than max_dates in the first three months.
    """
    sessions = sorted({(d, t) for d, t in sessions if today <= d <= horizon}, key=lambda x: (x[0], x[1] or ""))
    if not sessions:
        return None
    days = sorted({d for d, _ in sessions})
    out = {"s": iso(days[0]), "e": iso(days[-1])}
    times = [t for _, t in sessions if t]
    if times:
        out["time"] = times[0]
    soon = [d for d in days if (d - days[0]).days <= 90]
    if len(soon) > max_dates:
        days = soon
        weeks = max(1.0, ((days[-1] - days[0]).days + 1) / 7)
        often = {w: n for w, n in Counter(js_dow(d) for d in days).items() if n >= weeks * 0.6}
        if len(often) <= 5 and sum(often.values()) >= len(days) * 0.8 and (days[-1] - days[0]).days >= 20:
            out["days"] = sorted(often)
            if times:
                out["time"] = Counter(times).most_common(1)[0][0]
            if end and end <= horizon:
                out["e"] = iso(end)
            else:
                out.pop("e")   # no end in sight
            return out
        if not end or (end - days[0]).days > 200:
            return None
        out["e"] = iso(end)
        return out
    if len(days) > 1 and (days[-1] - days[0]).days + 1 != len(days):
        out["dates"] = [iso(d) for d in days[:12]]
    return out


# ---- Categories ----------------------------------------------------------------------------
# The first match wins, so the specific things come before the broad ones. Titles are tried
# first (they say what something is), then the venue's own genre, then the running text.
TITLE_HINTS = [
    ("Exhibition", r"\b(tentoonstelling|expositie|exhibition|expo)\b"),
    ("Comedy", r"\b(comedy|cabaret\w*|stand-?up|comedians?|oneliners|oudejaarsconference|conference|improvisatie(?!workshop)\w*|improv)\b"),
    ("Party", r"\b(silent disco|themafeest|salsa party|dancing party)\b"),
    ("Culture", r"\b(kerstnacht\w*|kerstviering|leger des heils|\w*kerststal)\b"),
    ("Social", r"\b(pub ?quiz\w*|popquiz|quiz|bingo|muziekbingo|swingo|bell hop|tango?gh?\S*|spelletjes\w*|spellen ?avond|game ?night|board ?games?|bordspel\w*|poker\w*|klaverjas\w*|"
               r"book ?club|boekenclub|leesclub|toneelleesclub|silent book|book exchange|taalcafe|language cafe|conversation|cours de|meet ?up|meet ?(&|and|en) ?\w+|meet&mingle|borrel|networking|"
               r"singles|flirt\w*|speed ?dat\w+|repair cafe|crochet|crying club|haken|breien|cafe philo|social creators)\b"),
    ("Social", r"\b(\w*workshops?|cursus\w*|bootcamp|trial class|proefles|masterclass|knutsel\w*|kintsugi|kokedama|tarot|proeverij|tasting|culinair|"
               r"restaurant ?week|dinner ?show|high tea|brunch|salsa|bachata|swing|tango workshop|ceroc|dansworkshop|dansles\w*|dance class|yoga|meditat\w+|"
               r"mantra|open zang|euritmie\w*|atelier|retreat|resetdag|opgieting|wellness|paint on|stem van het hart|meet your match|walk & talk|walking & talking)\b"),
    ("Talks", r"\b(lezing|lecture|talks?|debat|symposium|college|theatercollege|science cafe|filosof\w+|astronomy on tap|biology on tap|on tap|boekpresentatie|podcast|space academy|inspiratieavond)\b"),
    ("Sport", r"\b(basketball|basketbal|zz leiden|run club|parkrun|halve marathon|marathon|hardloop\w*|\w*loop|run|wedstrijd|ice rink|ijsbaan|ijshal|on ice|op het ijs|skating|schaats\w*|\w*zwem\w*|zeezwemmen|nieuwjaarsduik|climbing|boulder\w*|football|voetbal)\b"),
    ("Festival", r"\b(\w*festival|\w*markt|market|fair|beurs|braderie|kermis|\w*corso|intocht|\w*optocht|viering|aftellen|telt af|counts? down|counting down|winter ?wonder(land|weken)|peel slowly and see|pride|\w*parade|"
                 r"avondje uit|koningsdag|bevrijdingsdag|leidens ontzet|gluren bij de buren|cultuurnacht|kunstroute|open monumentendag|\w+week|week 20\d\d|jazz week|blues and jazz week|oliebollenwedstrijd)\b"),
    ("Party", r"\b(party|\w*feest|club ?night|clubnacht|disco|discotheek|discotheque|rave|techno\w*|\w+ party|dansavond|dancing|nye|afterparty|carnaval|beats)\b"),
    ("Outdoors", r"\b(\w*wandel\w*|walk\w*|hike|fiets\w*|bike|\w*vaart|varen|boat|boot|cruise|natuur\w*|vogel\w*|excursie|drakenjacht|storytrail|spooktocht|theatertocht|stadswandeling|speurtocht)\b"),
    ("Film", r"\b(film\w*|cinema|movie|screening|documentaire|documentary|royal ballet (&|and) opera|rbo)\b"),
    ("Music", r"\b(concert\w*|\w+concert|candlelight|koor|choir|orkest|orchestra|ensemble|kwartet|quartet|trio|jazz\w*|blues|band|tribute|unplugged|muziek|music|zang|sings?|"
              r"sonates?|symfonie|symphony|passion|passie|oratorium|requiem|carols|gospel|recital|album)\b"),
    ("Theatre", r"\b(theater\w*|theatre|toneel\w*|voorstelling|musical|dans|dance|ballet|opera|try-out|premiere|reprise|burlesque|oedipus|antigone|shakespeare)\b"),
    ("Culture", r"\b(rondleiding\w*|tours?|observatory|museum|open dag|toren|molen|kerk|bibliotheek)\b"),
]
# What venues call their genres (Schouwburg & Stadsgehoorzaal, Nobel, Ins Blau).
GENRES = {
    "cabaret": "Comedy", "klassieke muziek": "Music", "muziek": "Music", "jazz": "Music", "pop": "Music", "rock": "Music",
    "metal": "Music", "indie": "Music", "punk": "Music", "hiphop": "Music", "hip-hop": "Music", "blues": "Music", "soul": "Music",
    "funk": "Music", "folk": "Music", "country": "Music", "tribute": "Music", "singer-songwriter": "Music", "electronisch live": "Music",
    "afro": "Music", "wereld": "Music", "r&b": "Music",
    "hits": "Party", "house": "Party", "trance": "Party", "techno": "Party", "hardstyle": "Party", "hardcore": "Party", "latin": "Party", "elektronisch": "Party",
    "toneel": "Theatre", "muziektheater": "Theatre", "musical en show": "Theatre", "dans": "Theatre",
    "theatercollege": "Talks", "film": "Film",
}
TEXT_HINTS = [
    ("Comedy", r"\b(comedy|cabaret|cabaretier|stand-?up|comedians?)\b"),
    ("Party", r"\b(dansvloer|dance ?floor|dj'?s?|clubnacht|feestje)\b"),
    ("Music", r"\b(concert\w*|band|koor|choir|orkest|orchestra|jazz|blues|rock|pianist|violist|muzikanten|musicians?|songs?|liedjes|live ?muziek|live music|ensemble|gitarist|guitarist)\b"),
    ("Theatre", r"\b(theater\w*|theatre|toneel\w*|voorstelling|musical|dansvoorstelling|opera|ballet|acteurs?|actors?)\b"),
    ("Talks", r"\b(lezing|lecture|debat|spreker|speaker|in gesprek|filosofie|wetenschappers?)\b"),
    ("Social", r"\b(workshop|cursus|leer je|proeven|quiz|ontmoet\w*|meet new people|meet people)\b"),
    ("Outdoors", r"\b(wandel\w*|walk|natuur|nature|tuin|boot|boat|varen|gids)\b"),
    ("Film", r"\b(film|bioscoop|documentaire|documentary)\b"),
    ("Festival", r"\b(festival|kraampjes|stalls|market)\b"),
]


def _match(hints, blob):
    return next((cat for cat, pattern in hints if re.search(pattern, blob)), None)


# What a place is for, when nothing else says what's on there.
VENUE_HINTS = [("Party", r"\bwibar\b"), ("Music", r"\b(qbus|q-bus|resistor|nobel|muziekhuis|\w*kerk|het weeshuis)\b"), ("Theatre", r"\b(theater|schouwburg|de muze|floralis)\b")]


def classify(title: str, text: str = "", genre: str = "", hint: Optional[str] = None, where: str = "") -> str:
    """Best category for an event. `hint` is what the source filed it under (may be None)."""
    head, genre = fold(clean(title)), fold(genre or "").strip()
    by_title, by_genre = _match(TITLE_HINTS, head), GENRES.get(genre)
    if by_title in ("Exhibition", "Comedy") or by_title == "Culture" and not by_genre and re.search(r"kerst", head):
        return by_title
    if by_title in ("Social", "Talks", "Sport", "Festival"):
        # A venue that says "cabaret" or "klassieke muziek" knows better than a loose word in
        # the title, and a play called "Marathon" isn't a run.
        if by_genre in ("Comedy", "Music", "Theatre") or by_genre == "Talks":
            return by_genre
        if by_title in ("Sport", "Festival") and hint in ("Music", "Theatre") and not re.search(r"week|festival", head):
            return hint
        return by_title
    if by_genre:
        return by_genre
    if by_title == "Party":
        return by_title
    if hint in ("Music", "Theatre", "Talks", "Film", "Outdoors"):
        # Theatre listings file concerts and films under "theatre"; trust a clear title.
        return by_title if hint == "Theatre" and by_title in ("Music", "Film", "Outdoors") else hint
    at = _match(VENUE_HINTS, fold(where))
    return by_title or (at if at != "Theatre" else None) or _match(TEXT_HINTS, fold(clean(text))) or hint or at or "Culture"


def guess_category(*texts: str) -> str:
    return classify(texts[0] if texts else "", " ".join(t for t in texts[1:] if t))


# ---- What doesn't belong on a page for two adults -------------------------------------------
KIDS = re.compile(
    r"\b(kids\w*|kid|kinder\w*|kindjes|natuurclub|peuter\w*|kleuter\w*|baby(s|'s|concert\w*|cafe)|low-stimulus|prikkelarm|voorlees\w*|voorlezen|jeugd\w*|family morning|familievoorstelling|storytime|reading to kids|minilectores|kids academy|kidscollege|"
    r"koffiespeeltuin|dikkie dik|juf braaksel|kom maar, kipjes|zoete zusjes|slijmmusical|slodde|buurman & buurman|kleintjes|kikker is kikker|knutselen voor|speeltuin|jongeren|12 t/m 18|havo\w*|vwo|for children|for kids|with kids)\b")
SERVICE = re.compile(
    r"\b(digicafe|digitaal spreekuur|inloopspreekuur|spreekuur|klik & tik|computercursus|koffie met een cop|wijkagent|taalhuis|taalthuis|taalspreekuur|language consultation|werkcentrum|free consultations?|"
    r"information session|informatiebijeenkomst|open avond|oefencafe|belasting\w*|mortgage|hypotheek|pay transparency|vaccineren|juridisch|rouwcafe|mantelzorg\w*|"
    r"kinderkring|dienst|kerkdienst|alpha|bijbel\w*|openingstijden|vergadering)\b")


def for_adults(title: str) -> bool:
    """False for children's programme and for desks and services (help with your DigiD...)."""
    t = fold(clean(title))
    age = re.search(r"\((\d{1,2})(?:[.,]5)?\s*\+\)|\b(\d{1,2})\s*\+(?!\d)", t)
    if age and int(age.group(1) or age.group(2)) < 8:
        return False
    return not KIDS.search(t) and not SERVICE.search(t)
