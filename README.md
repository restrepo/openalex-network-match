# OpenAlex network match

A daily reading list for any researcher with an [OpenAlex](https://openalex.org) author profile. The tools:

1. read the author's works and build their **profile**: OpenAlex topics and **main subfields**, weighted towards
   recent work;
2. build their **citation network**: their own works, the references they cite repeatedly, and the recent works
   that cite them;
3. group the network and the works it cites into **citation topics** with
   [citation-topics](https://github.com/restrepo/citation-topics), once a year, as hep-ph does;
4. take every work OpenAlex has **published on a given day** in the author's main subfields, and rank it by how
   strongly it belongs to that network and those topics.

The result is a static site, one page per weekday for five weekdays (no weekend pages: each Monday page also
lists the Saturday and Sunday works) plus an index with the profile, rebuilt every day by GitHub Actions and published on GitHub Pages:
**https://restrepo.github.io/openalex-network-match/** (for [Diego Restrepo](https://openalex.org/A5049648126)).

> **The newest page is 4 weekdays old.** OpenAlex needs at least 3 days to add a day's arXiv preprints, so by
> default the newest page is the day 4 weekdays before today (on a Tuesday, the Wednesday of the week before).
> To list up to the last weekday, set the repository variable `DELAY` to `0` (Settings → Secrets and variables →
> Actions → Variables); the newest pages then hold mostly journal articles until the preprints arrive.

**See the citation topics** of Diego Restrepo
[in VOSviewer Online](https://app.vosviewer.com/?json=https%3A%2F%2Frestrepo.github.io%2Fopenalex-network-match%2Ftopics_A5049648126_vosviewer.json):
one circle per citation topic, sized by its works and coloured by area (groups of related topics); lines join
topics as strongly as their works cite each other. Each topic is named after the work most cited inside it, and
hovering shows the author's share and its most cited works (*Color → Your share (%)* colours the map by it).

**See the citation network** of Diego Restrepo
[in VOSviewer Online](https://app.vosviewer.com/?json=https%3A%2F%2Frestrepo.github.io%2Fopenalex-network-match%2Fvosviewer_A5049648126.json):
one circle per work of the network (own works, references cited at least twice, recent citing works), sized by
its links in the network (*Size → Citations* for its citations), with lines for the citations between them; VOSviewer groups the works into clusters, hovering
shows the title and OpenAlex topic, and *Color → Yours* marks the author's own works. The site's index links to
the graph of whichever author the site is for (`vosviewer_<author id>.json`, rebuilt at every run).

This is the OpenAlex sibling of [restrepo/hep-ph](https://github.com/restrepo/hep-ph), which does the same for
the arXiv hep-ph listing with INSPIRE data. It works in any field OpenAlex covers.

## Use it for another author

1. **Fork** this repository (only the `main` branch is needed).
2. Find the author's OpenAlex id: search the name on [openalex.org](https://openalex.org) and open the
   author; the id is the `A…` part of the URL, for example `A5049648126`. An ORCID (`0000-0002-…`) also works.
3. In the fork, **Settings → Secrets and variables → Actions**:
   - *Variables*: add `OPENALEX_AUTHOR` with the id or ORCID.
   - *Secrets* (required): add `OPENALEX_API_KEY` with your free OpenAlex API key
     ([openalex.org/settings/api](https://openalex.org/settings/api)). OpenAlex needs a key to page through
     results; the free key's daily budget (1 USD) is far more than a daily run (about 20 requests) or a
     network rebuild (about 10–50) uses.
4. **Settings → Pages → Source: GitHub Actions.**
5. **Actions → OpenAlex network pages → Run workflow.** The first run builds the network and creates the
   branch `site`, which holds the network file and the pages; `main` never receives generated files, so the
   fork can "Sync fork" without conflicts.

### Settings

Repository variables, all optional:

| Variable | Default | Meaning |
|---|---|---|
| `OPENALEX_AUTHOR` | `A5049648126` | author id, openalex.org URL or ORCID |
| `SUBFIELDS` | *(main subfields)* | subfield ids to list, comma separated, e.g. `3106,3103` |
| `SCORE_THRESHOLD` | `20` | score for a work to get a card |
| `NEXT_PAPERS`, `NEXT_MIN_SCORE` | `20`, `13` | folded list under the cards |
| `DAYS` | `5` | weekday pages shown (a Monday page includes the weekend) |
| `DELAY` | `4` | the newest page is this many weekdays before today (`0`: the last weekday) |
| `SETTLE` | `7` | a day's page is rebuilt until it is this many days old (OpenAlex keeps adding works) |
| `LATE_DAYS` | `30` | earlier publication days scanned for newly indexed works (`0`: off) |
| `TIMEZONE` | `America/Bogota` | decides which day is "yesterday" |
| `MAX_AUTHORS` | `10` | own works with more authors are left out of the profile |
| `RECENT_YEARS` | `5` | years of citing works kept in the network |
| `MIN_SHARED` | `2` | a reference joins the network if this many own works cite it |
| `HALF_LIFE` | `5` | years for a work's weight in the topic shares to halve |
| `MAIN_SHARE` | `0.25` | subfield share needed to be a main subfield (at most 3; the largest always) |
| `NETWORK_MAX_AGE` | `7` | days before the network is rebuilt |
| `TOPIC_GATE` | `0.1` | topic gate: scores times min(1, topic fit / this) (`0`: no gate, no topic map) |
| `TOPICS_MAX_AGE` | `365` | days before the citation-topic map is rebuilt |

## Method

**Profile.** The author's works (no errata, editorials, paratext…) with at most `MAX_AUTHORS` authors. Each
work's OpenAlex topics count with their scores, times $0.5^{\mathrm{age}/5}$. The normalised sums are the
topic shares; summed by subfield they give the subfield shares.

**Network.** The own works, the works cited by at least two of them, and the works from the last five years
citing them, each with its reference list.

**Score** (0–100) of a work published that day, with the weights of hep-ph:

| Weight | Part |
|---|---|
| 35% | direct citations of network works (own works count 1, other works 0.6, works with over 1000 citations 0.1) |
| 30% | bibliographic coupling with the own works, each shared reference weighted by its rarity (idf) |
| 15% | coupling with the other network works |
| 10% | an author of the work is the author or a co-author |
| 10% | topic overlap: $\sum_t p_t \min(1, s_t/0.05)$, with $p_t$ the work's topic scores and $s_t$ the author's shares |

**Topic gate**, as in hep-ph. The network works and every work cited by at least two of them are grouped into
topics by their citation links with citation-topics (Leiden clustering, resolution 4, smallest topic 15 works).
OpenAlex's own topics are too coarse for this: 710 of the 990 works of Diego Restrepo's network share one. The
map is rebuilt once a year (`TOPICS_MAX_AGE`; about 150 OpenAlex requests and `pip install citation-topics
python-igraph leidenalg`; the daily runs need neither). The author's share of each topic is recomputed at every
run from the current network: for each own work, the fraction of its links (references and network works citing
it) in each topic, recent works weighing more (half-life 5 years). A work's *topic fit* is the cosine between
those shares and its references per topic, times $1-e^{-n/5}$ for its $n$ references with a topic; its score is
multiplied by $\min(1, \mathrm{fit}/0.1)$, unless the author or a co-author wrote it or none of its references
has a topic. The gate is 0.1 here, not hep-ph's 0.05: on 2026-12-08 to 12-10, compared with the hep-ph listings,
0.1 removed 3 of the 8 cards that hep-ph scores below 6 and lost 1 of the 18 it scores 10 or more, while 0.05
changed no card.

Every page explains, for each work, what made it score.

**Publication days.** OpenAlex adds a day's works over the following days (a day has fewer works when
first listed), so pages are rebuilt while the day is listed. arXiv preprints, more than a quarter of the works in
Nuclear and High Energy Physics, arrive at least 3 days after their date; hence `DELAY`: the newest page is the day
4 weekdays before today, and the `DAYS` pages go back from it, one per weekday. Weekend days have about 40% fewer
works, so they get no page of their own: the Monday page lists the Saturday, Sunday and Monday works together.
With `DELAY` 0 the newest one or two pages hold mostly journal articles until the preprints arrive (and say so).

**Newly indexed works.** Some works get their OpenAlex record after their day has left the listed days (with
`DELAY` 0, about 5% of the works, some 15 a day in Nuclear and High Energy Physics, most within 12 days), too
late for their own day's page. Each run scans the `LATE_DAYS` publication days before the listed ones (ids and
dates only, about 50 requests) and shows each such work, scored the same way, in a "Newly indexed" section of
the page that was the newest when its record was created.

**Journal versions.** A journal article that OpenAlex links to an arXiv preprint is marked *journal version*,
with the preprint's id and month: its content was on arXiv before.

## Run it locally

```bash
export OPENALEX_API_KEY=...    # or put it in ~/.config/openalex/apikey
python3 tools/build_profile.py --author A5049648126 --out network.json
python3 tools/oa_match.py --network network.json --date 2026-12-09 --out day.html
pip install citation-topics python-igraph leidenalg     # only for the topic map
python3 tools/build_topics.py --network network.json --out topics.json
python3 tools/build_site.py --network network.json --topics topics.json --site site
```

Apart from the topic map, only the Python standard library is needed (3.9 or newer).

## Data

Works, authors and topics come from [OpenAlex](https://openalex.org) (CC0).
