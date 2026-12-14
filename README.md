# OpenAlex network match

A daily reading list for any researcher with an [OpenAlex](https://openalex.org) author profile. The tools:

1. read the author's works and build their **profile**: OpenAlex topics and **main subfields**, weighted towards
   recent work;
2. build their **citation network**: their own works, the references they cite repeatedly, and the recent works
   that cite them;
3. take every work OpenAlex has **published on a given day** in the author's main subfields, and rank it by how
   strongly it belongs to that network and those topics.

The result is a static site, one page per publication day for the last five days plus an index with the
profile, rebuilt every day by GitHub Actions and published on GitHub Pages:
**https://restrepo.github.io/openalex-network-match/** (for [Diego Restrepo](https://openalex.org/A5049648126)).

This is the OpenAlex sibling of [restrepo/hep-ph](https://github.com/restrepo/hep-ph), which does the same for
the arXiv hep-ph listing with INSPIRE data. It works in any field OpenAlex covers.

## Use it for another author

1. **Fork** this repository (only the `main` branch is needed).
2. Find the author's OpenAlex id: search the name on [openalex.org](https://openalex.org) and open the
   author; the id is the `A…` part of the URL, for example `A5049648126`. An ORCID (`0000-0002-…`) also works.
3. In the fork, **Settings → Secrets and variables → Actions**:
   - *Variables*: add `OPENALEX_AUTHOR` with the id or ORCID.
   - *Secrets*: add `OPENALEX_API_KEY` with your free OpenAlex API key
     ([openalex.org/settings/api](https://openalex.org/settings/api)). Without a key, requests share the
     GitHub runner's IP budget (0.10 USD a day), which other users may already have spent; a daily run uses
     about 20 requests, and rebuilding the network about 10–50.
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
| `SCORE_THRESHOLD` | `15` | score for a work to get a card |
| `NEXT_PAPERS`, `NEXT_MIN_SCORE` | `20`, `10` | folded list under the cards |
| `DAYS` | `5` | publication days shown |
| `SETTLE` | `7` | a day's page is rebuilt until it is this many days old (OpenAlex keeps adding works) |
| `TIMEZONE` | `America/Bogota` | decides which day is "yesterday" |
| `MAX_AUTHORS` | `10` | own works with more authors are left out of the profile |
| `RECENT_YEARS` | `5` | years of citing works kept in the network |
| `MIN_SHARED` | `2` | a reference joins the network if this many own works cite it |
| `HALF_LIFE` | `5` | years for a work's weight in the topic shares to halve |
| `MAIN_SHARE` | `0.25` | subfield share needed to be a main subfield (at most 3; the largest always) |
| `NETWORK_MAX_AGE` | `7` | days before the network is rebuilt |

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

Every page explains, for each work, what made it score.

**Publication days.** OpenAlex adds a day's works over the following days (a day has fewer works when
first listed), so pages are rebuilt until they are `SETTLE` days old.

## Run it locally

```bash
export OPENALEX_API_KEY=...    # or put it in ~/.config/openalex/apikey
python3 tools/build_profile.py --author A5049648126 --out network.json
python3 tools/oa_match.py --network network.json --date 2026-12-09 --out day.html
python3 tools/build_site.py --network network.json --site site
```

Only the Python standard library is needed (3.9 or newer).

## Data

Works, authors and topics come from [OpenAlex](https://openalex.org) (CC0).
