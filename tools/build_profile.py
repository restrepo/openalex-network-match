#!/usr/bin/env python3
"""Build the profile and citation network of one OpenAlex author, for oa_match.py.

  python3 build_profile.py --author A5049648126 [--max-authors 10] [--recent-years 5] --out network_A5049648126.json

--author takes an OpenAlex author id (A...), an openalex.org/authors/... URL or an ORCID.

Profile: the author's works with at most --max-authors authors (all works if fewer than 5 qualify). Each work's
OpenAlex topics (up to 3, with their scores) count 0.5**(age/--half-life); the sums, normalised, are the topic
shares, and summed by subfield the subfield shares. The main subfields (at most 3) are those with at least
--main-share of the shares, and always the largest: the daily listing is the works published in them.
Network: the own works (kind R); the works cited by at least --min-shared of them (E); every work from the last
--recent-years years (and the current one) citing an own work (E). Each with its referenced works.
"""
import argparse, json, os, sys, time
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import oa  # noqa: E402

SEL = "id,doi,title,publication_year,publication_date,type,cited_by_count,referenced_works,topics,primary_topic,authorships"
SKIP_TYPES = {"paratext", "erratum", "retraction", "editorial", "letter", "peer-review", "other"}


def author_id(s):
    s = s.strip()
    if "orcid" in s or (len(s) == 19 and s[4] == "-"):
        o = s.rsplit("/", 1)[-1]
        return oa.short(oa.get(f"authors/orcid:{o}", {"select": "id"})["id"])
    return oa.short(s)


def compact(w, kind):
    au = w.get("authorships") or []
    return {"id": oa.short(w["id"]), "k": kind, "t": w.get("title") or "", "doi": (w.get("doi") or "").replace("https://doi.org/", ""),
            "y": w.get("publication_year") or 0, "c": w.get("cited_by_count") or 0,
            "f": (au[0]["author"].get("display_name") or "?").split()[-1] if au else "?", "n": len(au),
            "r": sorted({oa.short(x) for x in w.get("referenced_works") or []}),
            "tp": oa.short((w.get("primary_topic") or {}).get("id"))}


def topic_index(works):
    """{topic id: {name, subfield, subfield_name}} for the primary topics of the works."""
    out = {}
    for w in works:
        t = w.get("primary_topic")
        if t: out[oa.short(t["id"])] = {"name": t["display_name"], "subfield": oa.short(t["subfield"]["id"]),
                                        "subfield_name": t["subfield"]["display_name"]}
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--author", required=True)
    ap.add_argument("--max-authors", type=int, default=10)
    ap.add_argument("--min-shared", type=int, default=2)
    ap.add_argument("--recent-years", type=int, default=5)
    ap.add_argument("--half-life", type=float, default=5)
    ap.add_argument("--main-share", type=float, default=0.25)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    log = lambda s: print(s, file=sys.stderr, flush=True)
    now = int(time.strftime("%Y"))
    A = author_id(a.author)
    au = oa.get(f"authors/{A}", {"select": "id,display_name,orcid,works_count,cited_by_count,summary_stats,last_known_institutions"})
    log(f"{au['display_name']} ({A}): {au['works_count']} works on OpenAlex")
    own = [w for w in oa.works(f"author.id:{A}", SEL) if w.get("type") not in SKIP_TYPES]
    small = [w for w in own if len(w.get("authorships") or []) <= a.max_authors]
    seed = small if len(small) >= 5 else own
    log(f"own works: {len(own)}; with <= {a.max_authors} authors: {len(small)}; profile and network from {len(seed)}")

    # topic and subfield shares
    tsh, names, sub_of, subname = Counter(), {}, {}, {}
    for w in seed:
        ts = w.get("topics") or []
        tot = sum(t.get("score") or 0 for t in ts) or 1
        r = 0.5 ** (max(0, now - (w.get("publication_year") or now)) / a.half_life)
        for t in ts:
            k = oa.short(t["id"]); tsh[k] += r * (t.get("score") or 0) / tot
            names[k] = t["display_name"]; sub_of[k] = oa.short(t["subfield"]["id"]); subname[sub_of[k]] = t["subfield"]["display_name"]
    s = sum(tsh.values()) or 1
    topics = {k: v / s for k, v in tsh.most_common()}
    subs = Counter()
    for k, v in topics.items(): subs[sub_of[k]] += v
    main = [k for k, v in subs.most_common(3) if v >= a.main_share] or [subs.most_common(1)[0][0]]
    log("main subfields: " + "; ".join(f"{subname[k]} ({subs[k]:.0%})" for k in main))

    # network
    ownid = {oa.short(w["id"]) for w in seed}
    cnt = Counter(x for w in seed for x in {oa.short(r) for r in w.get("referenced_works") or []})
    core = [x for x, c in cnt.items() if c >= a.min_shared and x not in ownid]
    E = oa.by_ids(core, SEL)
    log(f"references cited by >= {a.min_shared} own works: {len(core)} ({len(E)} found)")
    since = now - a.recent_years
    ids = sorted(ownid); citing = {}
    for i in range(0, len(ids), 50):
        for w in oa.works(f"cites:{'|'.join(ids[i:i + 50])},from_publication_date:{since}-01-01", SEL):
            citing[oa.short(w["id"])] = w
    citing = {k: w for k, w in citing.items() if k not in ownid and w.get("type") not in SKIP_TYPES}
    log(f"works since {since} citing own works: {len(citing)}")
    E.update(citing)
    co = {}
    for w in seed:
        for x in w.get("authorships") or []:
            k = oa.short(x["author"].get("id"))
            if k and k != A: co[k] = x["author"].get("display_name") or k
    net = {"format": "oa-network/1", "author": {"id": A, "name": au["display_name"], "orcid": au.get("orcid"),
                                                "works": au["works_count"], "cited_by": au["cited_by_count"],
                                                "h_index": (au.get("summary_stats") or {}).get("h_index"),
                                                "institution": ((au.get("last_known_institutions") or [{}])[0] or {}).get("display_name")},
           "built": time.strftime("%Y-%m-%d"), "params": {k: v for k, v in vars(a).items() if k not in ("out", "author")},
           "counts": {"own": len(seed), "external": len(E), "core_refs": len(core), "citing": len(citing)},
           "topics": [{"id": k, "name": names[k], "subfield": sub_of[k], "share": round(v, 5)} for k, v in topics.items()],
           "subfields": [{"id": k, "name": subname[k], "share": round(v, 5), "main": k in main} for k, v in subs.most_common()],
           "coauthors": co,
           "topic_index": topic_index(list(seed) + list(E.values())),
           "papers": [compact(w, "R") for w in seed] + [compact(w, "E") for k, w in E.items() if k not in ownid]}
    with open(a.out, "w") as f: json.dump(net, f, ensure_ascii=False, separators=(",", ":"))
    log(f"wrote {a.out}: {len(seed)} own + {len(net['papers']) - len(seed)} other works, "
        f"{os.path.getsize(a.out) / 1024:.0f} KB; {oa.requests_made()} OpenAlex requests")


if __name__ == "__main__":
    main()
