"""Films at Trianon, Lido and Kijkhuis (https://bioscopenleiden.nl), all three run by one company.

The homepage lists every film (now playing and expected) with its poster and release date; each
film's own page has the full timetable, the credits and a link per screening to buy tickets.
Their robots.txt closes /filmladder, /narrowcasting and /wp-admin to scripts; we don't need
those. If /films/ is ever closed too, the script reports it and keeps the last good list.

Returns films, not events: one entry per film with all its screenings.
"""
import html
import re
import urllib.error
from datetime import date

from .common import clean, get

NAME = "Bioscopen Leiden"
URL = "https://bioscopenleiden.nl/"

MONTHS = {m: i for i, m in enumerate("jan feb mrt apr mei jun jul aug sep okt nov dec".split(), 1)}
GENRES = {
    "actie": "Action", "animatie": "Animation", "avontuur": "Adventure", "avonturenfilm": "Adventure", "biografie": "Biography", "biografisch": "Biography", "documentaire": "Documentary", "docu-fictie": "Docudrama", "cabaret": "Comedy show", "toneel": "Theatre",
    "drama": "Drama", "familie": "Family", "familiefilm": "Family", "fantasy": "Fantasy", "fantasie": "Fantasy", "film noir": "Film noir", "geschiedenis": "History", "historisch": "History", "horror": "Horror",
    "jeugd": "Kids", "kinderfilm": "Kids", "klassieker": "Classic", "komedie": "Comedy", "kort": "Shorts", "misdaad": "Crime", "muziek": "Music", "musical": "Musical",
    "mysterie": "Mystery", "oorlog": "War", "opera": "Opera", "psychologisch": "Psychological", "romantiek": "Romance", "romantisch": "Romance", "sci-fi": "Sci-fi", "sciencefiction": "Sci-fi", "science fiction": "Sci-fi",
    "sport": "Sport", "thriller": "Thriller", "tragikomedie": "Tragicomedy", "western": "Western", "zwarte komedie": "Dark comedy", "arthouse": "Arthouse", "concertfilm": "Concert film",
}
LANGUAGES = {
    "engels": "English", "nederlands": "Dutch", "frans": "French", "duits": "German", "spaans": "Spanish", "italiaans": "Italian", "portugees": "Portuguese", "japans": "Japanese",
    "koreaans": "Korean", "mandarijn": "Mandarin", "chinees": "Chinese", "kantonees": "Cantonese", "noors": "Norwegian", "zweeds": "Swedish", "deens": "Danish", "fins": "Finnish", "ijslands": "Icelandic",
    "roemeens": "Romanian", "pools": "Polish", "russisch": "Russian", "oekraiens": "Ukrainian", "oekraïens": "Ukrainian", "tsjechisch": "Czech", "hongaars": "Hungarian", "grieks": "Greek", "turks": "Turkish",
    "arabisch": "Arabic", "perzisch": "Persian", "farsi": "Persian", "hebreeuws": "Hebrew", "hindi": "Hindi", "vlaams": "Flemish", "catalaans": "Catalan", "georgisch": "Georgian", "servisch": "Serbian", "kroatisch": "Croatian",
    "geen": "None", "zonder dialoog": "No dialogue", "thais": "Thai", "vietnamees": "Vietnamese", "indonesisch": "Indonesian", "latijn": "Latin", "iers": "Irish", "swahili": "Swahili", "tamil": "Tamil",
}
# Labels on single screenings. "ENGLISH SUBS" marks the weekly Expat Cinema showings.
LABELS = {
    "voorpremière": "Preview", "nederlands gesproken": "Dutch dubbed", "laatste kans!": "Last chance", "english subs": "English subtitles",
    "de leidse jazzweek": "Jazz Week", "breibios": "Knitting cinema", "lidotheek": "Lidotheek", "ladies' night": "Ladies' Night", "ladies’ night": "Ladies' Night",
}


def _list(text: str, names: dict) -> list:
    out = []
    for part in re.split(r"\s*(?:,|/|&|\ben\b)\s*", clean(text)):
        name = names.get(part.lower(), part[:1].upper() + part[1:])
        if name and name not in out:
            out.append(name)
    return out


def _film(page: str, today: date) -> dict:
    main = page[page.find("<main"):] if "<main" in page else page
    credits = {clean(k).lower(): v for k, v in re.findall(r"<dt>(.*?)</dt>\s*<dd>(.*?)</dd>", main, re.S)}
    film = {}

    shows = []
    for block in re.split(r'class="timetable__date\b', main)[1:]:
        m = re.search(r'timetable__day">\s*\w+\s+(\d{1,2})\s+(\w{3})', block)
        if not m or m.group(2) not in MONTHS:
            continue
        month = MONTHS[m.group(2)]
        day = date(today.year + (month < today.month - 1), month, int(m.group(1)))
        times = []
        for a in re.findall(r'<a[^>]*btn--schedule".*?</a>', block, re.S):
            t = re.search(r'btn--schedule__time">\s*<span>\s*(\d{1,2}:\d{2})', a)
            room = clean((re.search(r'btn--schedule__venue">(.*?)</div>', a, re.S) or [None, ""])[1])
            ticket = re.search(r'href="[^"]*/tickets/(\d+)', a)
            label = clean((re.search(r'btn__label">(.*?)</span>', a, re.S) or [None, ""])[1])
            label = LABELS.get(label.lower(), label)
            if t and room:
                # "20:30", "Trianon 1", ticket number, "3D"
                times.append([t.group(1).zfill(5), room, ticket.group(1) if ticket else ""] + ([label] if label else []))
        if times and day >= today:
            shows.append([day.isoformat(), sorted(times)])
    film["shows"] = sorted(shows)

    film["dir"] = clean(credits.get("regie"))
    film["cast"] = ", ".join(clean(credits.get("cast")).split(", ")[:4])
    film["genre"] = _list(credits.get("genre"), GENRES)[:3]
    film["lang"] = _list(credits.get("taal"), LANGUAGES)[:3]
    film["subs"] = _list(credits.get("ondertiteling"), LANGUAGES)[:2]
    if re.fullmatch(r"\d+", clean(credits.get("speelduur"))):
        film["dur"] = int(clean(credits["speelduur"]))
    age = re.search(r'kijkwijzer-(\d+)"', credits.get("kijkwijzer", ""))
    if age:
        film["age"] = int(age.group(1))
    lede = re.search(r'intro-text">(.*?)</p>', main, re.S)
    story = re.search(r"Storyline</h3>(.*?)</div>", main, re.S)
    film["nl"] = clean((lede or [None, ""])[1])
    film["story"] = clean((story or [None, ""])[1])[:600]
    stars = [int(n) for n in re.findall(r"calc\(\(100% / 5\) \* (\d)", main)]
    if stars:
        film["stars"] = round(sum(stars) / len(stars), 1)
    # The slider's 1080 pixel version loads much faster than the original behind og:image.
    still = re.search(r'(https://bioscopenleiden\.nl/content/uploads/[^"\')]+-1080x720\.\w+)', main) or re.search(r'<meta property="og:image" content="([^"]+)"', page)
    if still:
        film["still"] = html.unescape(still.group(1))
    return film


def fetch(today: date, horizon: date) -> list:
    films, broken = [], []
    for title, attrs, body in re.findall(r'<li data-title="([^"]*)"\s*class="carousel__item"(.*?)>(.*?)</li>\s*(?=<li|</ul>)', get(URL), re.S):
        link = re.search(r'href="(https://bioscopenleiden\.nl/films/([^"/]+)/)"', body)
        if not link or any(f["url"] == link.group(1) for f in films):
            continue
        poster = re.search(r'<img src="([^"]+)"', body)
        release = re.search(r'data-release="(\d{4})(\d{2})(\d{2})"', attrs)
        filters = (re.search(r'data-filters="([^"]*)"', attrs) or [None, ""])[1]
        film = {"id": "film-" + link.group(2)[:60], "t": clean(title), "url": link.group(1), "src": NAME}
        if poster:
            film["img"] = html.unescape(poster.group(1))
        try:
            film.update(_film(get(link.group(1)), today))
        except (urllib.error.URLError, TimeoutError) as e:   # one page down: do without that film today
            broken.append(f"{film['t']}: {e}")
            if len(broken) > 5:
                raise RuntimeError(f"{len(broken)} film pages failed, last one {broken[-1]}")
            continue
        if not film["shows"]:
            if not release or date(*map(int, release.groups())) < today:
                continue   # neither playing nor announced
            film["from"] = "-".join(release.groups())
        dutch_dub = bool(re.search(r"\(nl\)", film["t"], re.I))
        if dutch_dub or {"Kids", "Family"} & set(film["genre"]) and film["lang"][:1] == ["Dutch"]:
            film["kids"] = 1
        # Followable without Dutch: spoken in English, or subtitled in it.
        if "English" in film["subs"] or (film["lang"][:1] == ["English"] and not dutch_dub):
            film["en"] = 1
        if "special" in filters.split() or "klassieker" in filters:
            film["special"] = 1
        films.append({k: v for k, v in film.items() if v not in (None, "", []) or k == "shows"})
    return films
