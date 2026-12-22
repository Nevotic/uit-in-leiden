# Uit in Leiden

A one-file website (`index.html`) with everything on in and around Leiden: films with their times, concerts, theatre, comedy, parties, markets, sport, exhibitions and the things that happen every week. Plus a date planner that checks the weather.
`update_events.py` refreshes the events inside `index.html`; upload that file to your host afterwards.

## Hosting (GitHub Pages)

`.github/workflows/publish.yml` runs every morning on GitHub (started by cron-job.org at 05:30 Leiden time; GitHub's own schedule is a backup that stops early if the live page is already up to date): it runs `update_events.py`, commits the new data and publishes `index.html` to GitHub Pages. If GitHub Pages hiccups, it retries twice before the run counts as failed. A push of your own changes republishes the page straight away (without fetching events). To refresh by hand: the repository's **Actions** tab → **Update and publish** → **Run workflow**.

`.github/workflows/venues.yml` runs `update_venues.py` on the 1st of every month (02:00 UTC) and commits `data/venues.json`; the next daily run uses the new names. Run it by hand from the Actions tab → **Refresh venue names**.

For Claude-written descriptions, add your key under **Settings → Secrets and variables → Actions → New repository secret**, named `ANTHROPIC_API_KEY`.

## Update the events

```bash
python3 update_events.py
```

It takes about two minutes: it waits 1.5 seconds between requests to each site and follows their robots.txt. The sites are read side by side. At the end it prints how many events each source returned, how many land in each section of the page, and any source that failed.

Options:

| | |
|---|---|
| `--dry-run` | fetch and report, but don't change any files |
| `--days 120` | how far to look ahead (default 365 days) |
| `--no-ai` | don't use Claude for descriptions (see below) |
| `--debug` | show the full error when a source fails |

No packages are needed; it runs on the Python 3 that comes with macOS.

### Better descriptions (optional)

Where Visit Leiden has an English page, the site shows that text. Other events show the start of the organiser's Dutch text, marked as such. New films only show their facts (genre, length, language) until there's a line for them in `data/descriptions.json`. For an English sentence for every event and film, install the Claude SDK and set an API key:

```bash
pip3 install anthropic
export ANTHROPIC_API_KEY=sk-ant-...
python3 update_events.py
```

Claude (model `claude-opus-5-5`, override with `UIL_MODEL`) writes each description once; they're saved in `data/descriptions.json` and reused on later runs, so a daily update only pays for new events. The first run covers some 700 events and films, so it costs a few dollars; after that it's cents.

## Your own edits: the `data/` folder

The script never overwrites these, except that it adds new entries to `descriptions.json`.

- **`data/evergreen.json`**: the "Always good" places. Same fields as an event, without dates. Optional planner hints: `c` (cost 0–3), `io` (`"in"`/`"out"`), `v` (vibes: `cosy`, `active`, `cultural`, `surprise`), `dry: 1` (only when it's dry), `calm: 1` (only when it's not windy), `months` (0 = January, e.g. `[3,4,5,6,7,8,9]` for April–October).
- **`data/manual.json`**:
  - `events`: events the sources don't have (LIFF, things from other sites). Needs at least `id`, `t` (title), `s`/`e` (dates `YYYY-MM-DD`), `cat`, `where`, `d` (description), `url`. Optional: `time`, `town`, `hl: 1` (show as the pick of the week), `days: [0]` (every Sunday; 0 = Sunday … 6 = Saturday; `[3, 6]` is Wednesday and Saturday), `dates: [...]` (scattered dates), `en: 1` (works without Dutch).
  - `patch`: change something about a scraped event, keyed by its URL or id, e.g. `{"https://www.visitleiden.nl/nl/agenda/123/foo": {"cat": "Comedy", "hl": 1}}`.
  - `hide`: URLs or ids of events to leave out.
- **`data/descriptions.json`**: English one-liners by event or film URL. Edit any text you don't like; your version wins.
- **`data/venues.json`**: street address → venue name. Visit Leiden often only gives an address. `python3 update_venues.py` (about 12 minutes; run it now and then) fills this from Visit Leiden's own venue pages, `update_events.py` also learns names from events that have both, and you can add your own (`"Middelstegracht 123": "…"`). Your entries are never overwritten.
- `data/events.json` and `data/films.json` are generated (the full lists, including the Dutch source text). If a source fails, the script falls back to its events from here. `data/allevents.json` remembers start times that were already looked up.

Categories: `Film`, `Music`, `Party`, `Theatre`, `Comedy`, `Festival`, `Social`, `Talks`, `Sport`, `Outdoors`, `Culture`, `Exhibition`. An event gets one from its title, the venue's own genre and its text, in that order; the rules are at the bottom of `sources/common.py`, next to the ones that leave out children's programme and services like help with your DigiD. A wrong one is quickest fixed with a `patch`.

## How the page is laid out

- **Home**: today, the week ahead (one dot per event, coloured by type), types to browse, and a few rows of the best.
- **Agenda**: by date (7 days, weekend, everything, or any day), by type, plus Exhibitions, Every week and Always good. "Nearby towns" adds places beyond Leiden, Leiderdorp, Oegstgeest, Voorschoten and Zoeterwoude; it's remembered per device.
- **Films**: by day and cinema. "No Dutch needed" keeps films spoken or subtitled in English.
- **Plan a date** and **Saved**.

Every view has its own address, so you can bookmark or send one: `#agenda/weekend`, `#agenda/2026-12-31`, `#agenda/all/Comedy`, `#films/2026-12-31/K` (T = Trianon, L = Lido, K = Kijkhuis), `#expo`, `#regular`, `#always`.

## Sources

One file per source in `sources/`, tried in this order (when two list the same event, the first one wins and the others only fill in missing details; a venue's own page becomes the ticket link):

| File | Site | How |
|---|---|---|
| `visitleiden.py` | Visit Leiden, Dutch and English | schema.org Event data on the agenda pages (shared reader: `plaece.py`) |
| `leidencentre.py` | Leiden International Centre | same platform; weekly things and events that work without Dutch |
| `schouwburg.py` | Leidse Schouwburg & Stadsgehoorzaal | their public WordPress API (`/wp-json/wp/v2/show`) |
| `scheltema.py` | Scheltema | schema.org Event data on the agenda page |
| `nobel.py` | Nobel | the agenda page's HTML |
| `zzleiden.py` | ZZ Leiden basketball, home games | the schedule table |
| `bollenstreek.py` | Visit Duin- & Bollenstreek | same platform as Visit Leiden; behind "Nearby towns" |
| `allevents.py` | AllEvents: Facebook, Eventbrite and Fever events | schema.org data on the city page, start times from the event pages |
| `sleutelstad.py` | Sleutelstad's agenda | the agenda page's HTML; without times, because the site shows some of them an hour off |
| `bioscopen.py` | Trianon, Lido and Kijkhuis | the homepage lists the films, each film's page has the times |

Left out on purpose:

- **DagjeWeg.NL** and **Kinepolis** block automated visitors, and robots.txt closes **Cineville**'s API and **Filmladder**'s new site to scripts. The cinemas' own site allows its film pages (only `/filmladder`, `/narrowcasting` and `/wp-admin` are closed), so that's where the films come from.
- **Universiteit Leiden** and **Den Haag**, by choice. **LVC** closed; Nobel took over.
- The museums' own agendas and **Theater Ins Blau**: Visit Leiden already has what they list for adults.

## When a source breaks

The summary will say e.g. `Nobel FAILED, kept 52 events from the last good run (...)`. The page keeps working with the old data, so there's no rush.

1. Run `python3 update_events.py --dry-run --debug` to see the full error.
2. Open that source's file in `sources/`. The docstring at the top says what the code expects from the site.
3. Open the site in a browser and compare. Usually a class name or URL changed:
   - `visitleiden.py`, `leidencentre.py`, `bollenstreek.py` (all through `plaece.py`), `scheltema.py`, `allevents.py`: view the page source and search for `application/ld+json`.
   - `bioscopen.py`: on a film page, search for `timetable__date` and `btn--schedule`; on the homepage for `carousel__item`.
   - `schouwburg.py`: open the API URL at the top of the file in a browser.
   - `nobel.py`: the `CARD` pattern and the `<h3>`/`<p>`/`genre` lookups.
4. Test just that source:
   ```bash
   python3 -c "from datetime import date,timedelta; from sources import nobel; ev=nobel.fetch(date.today(), date.today()+timedelta(90)); print(len(ev)); print(ev[:2])"
   ```
5. If a site starts forbidding automated access (robots.txt or a bot check), the script reports `robots.txt disallows ...`. Remove the source from `sources/__init__.py` rather than working around it.

To add a source: copy one of the files, keep `NAME` and `fetch(today, horizon)` returning the same kind of dicts, and add it to `SOURCES` in `sources/__init__.py`.
