"""Visit Duin- & Bollenstreek (https://www.visitduinenbollenstreek.nl/nl/agenda).

The coast and bulb fields next to Leiden: Noordwijk, Lisse, Sassenheim, Warmond... Same
platform as Visit Leiden. The page keeps these behind its "Nearby" switch.
"""
import re
from datetime import date

from . import plaece

NAME = "Visit Duin- & Bollenstreek"
BASE = "https://www.visitduinenbollenstreek.nl/nl/agenda"
# Addresses the agenda gives without a name.
VENUES = {"Wantveld 2": "De Muze", "Keplerlaan 3": "Space Expo", "Jan Kroonsplein 4": "Museum Noordwijk", "Voorstraat 44": "Oude Jeroenskerk"}
# Neighbourhood meetings and shop promotions.
SKIP = re.compile(r"koffie\+|up! gesprekken|studiekring|de papierwinkel|verhalentafels|taalcaf|openingsdagen|hamburgerdag|kerstshow|duinfit|slowsports|projectdag|ontdek & ontmoet|opbouwdagen", re.I)


def fetch(today: date, horizon: date) -> list:
    events = []
    for num, it in plaece.walk(BASE).items():
        name = it.get("name") or ""
        # The regular film programme of the two cinemas: mostly what Leiden shows too.
        price = next((o.get("price") for o in it.get("offers") or []), None)
        street = ((it.get("location") or {}).get("address") or {}).get("streetAddress")
        if SKIP.search(name) or name.startswith("Cinema Floralis") or "bioscoop" in name.lower() or (street == "Wantveld 2" and price == "12.50"):
            continue
        # "Theater Floralis - Kees Prins - Yesterday" -> the venue is already shown separately.
        it = {**it, "name": re.sub(r"^(Theater Floralis|Museum De Zwarte Tulp|Kasteel Cultureel|Bibliotheek \w+|Volksuniversiteit Lisse|Muziektheater in de Molen|RBO [\d/]+)\s*[-–:]+\s*", "", name)}
        ev = plaece.normalise(num, it, set(), today, horizon, NAME, "db-")
        if not ev:
            continue
        ev["where"] = VENUES.get(ev["where"], ev["where"])
        if name.startswith("RBO"):
            ev.update(t=ev["t"] + " (Royal Ballet & Opera on screen)", cat="Film", catSure=True)
        elif name.startswith("Filmhuis"):
            ev.update(cat="Film", catSure=True)
        events.append(ev)
    return events
