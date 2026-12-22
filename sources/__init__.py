"""Event sources, in order of preference. Each module has NAME and fetch(today, horizon) -> list[dict].

To add a source: write a module with those two names and add it to SOURCES.
When two sources list the same event, the one earlier in this list wins and later ones only fill gaps.
FILMS is separate: it returns films with all their screenings instead of events.
"""
from . import allevents, bioscopen, bollenstreek, leidencentre, nobel, scheltema, schouwburg, sleutelstad, visitleiden, zzleiden

SOURCES = [visitleiden, leidencentre, schouwburg, scheltema, nobel, zzleiden, bollenstreek, allevents, sleutelstad]
FILMS = bioscopen
# The venue's own page: that's where the tickets are, so it becomes the link of a merged event.
DIRECT = {schouwburg.NAME, scheltema.NAME, nobel.NAME}
