#!/usr/bin/env python3
"""Build the citation-topic map of an author's network from OpenAlex, for the topic gate of oa_match.py.

  python3 build_topics.py --network network_A5049648126.json --out topics_A5049648126.json [--resolution 4] [--min-size 15]

Corpus: the network works plus every work cited by at least --min-cited of them. Their OpenAlex reference lists
are downloaded (100 works per request) and citation-topics (pip install citation-topics python-igraph leidenalg)
clusters the corpus by its citation links (Leiden), as hep-ph does with INSPIRE. OpenAlex's own topics are too
coarse for this (most of a high-energy physicist's network falls in one of them).
Output: one JSON with each corpus work's topic and, per topic, its size and the title of the work most cited inside
it (its label); and next to it <out>_vosviewer.json, the graph of topics for VOSviewer Online
(https://app.vosviewer.com/?json=<public URL of the file>): one circle per topic (size: works; colour: area of
related topics; score: the author's share), one line per pair of topics, as strong as the citation links between
them. The map changes slowly, so it is rebuilt once a year; the author's shares over it are recomputed from the
current network at every scoring run, so new own works count at once.
"""
import argparse, gzip, json, os, re, subprocess, sys, tempfile, time
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import oa  # noqa: E402
from oa_match import load_network, topic_profile  # noqa: E402

GENERIC = re.compile(r"review of particle physics|planck 20\d\d results", re.I)


def vos_path(out):
    """topics_A1.json -> topics_A1_vosviewer.json (also for a temporary name ending in .json.tmp)."""
    base, tmp = (out[:-4], ".tmp") if out.endswith(".tmp") else (out, "")
    return os.path.splitext(base)[0] + "_vosviewer.json" + tmp


def plain(t):
    """Title without HTML or LaTeX markup."""
    t = re.sub(r"<[^>]+>", "", t or "")
    t = re.sub(r"[$^_{}~\\]", "", t)
    return " ".join(t.split())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--network", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--resolution", type=float, default=4)
    ap.add_argument("--min-size", type=int, default=15)
    ap.add_argument("--min-cited", type=int, default=2, help="corpus: works cited by at least this many network works")
    a = ap.parse_args()
    log = lambda s: print(s, file=sys.stderr, flush=True)
    N = json.load(open(a.network))
    works = {p["id"]: {"references": p["r"], "year": p["y"], "title": p["t"], "cites": p["c"]} for p in N["papers"]}
    cnt = Counter(x for p in N["papers"] for x in p["r"])
    todo = sorted(x for x, n in cnt.items() if n >= a.min_cited and x not in works)
    log(f"network: {len(works)} works; {len(todo)} works cited by >= {a.min_cited} of them to download")
    got = oa.by_ids(todo, "id,title,publication_year,cited_by_count,referenced_works")
    for k, w in got.items():
        works[k] = {"references": [oa.short(x) for x in w.get("referenced_works") or []], "year": w.get("publication_year") or 0,
                    "title": w.get("title") or "", "cites": w.get("cited_by_count") or 0}
    log(f"  {len(got)} found ({oa.requests_made()} OpenAlex requests)")
    with tempfile.TemporaryDirectory() as tmp:
        inp = os.path.join(tmp, "works.jsonl")
        with open(inp, "w") as f:   # sorted, so the same corpus always gives the same topics
            for k in sorted(works):
                w = works[k]
                f.write(json.dumps({"id": k, "references": sorted(x for x in w["references"] if x in works), "year": w["year"]}) + "\n")
        exe = os.path.join(os.path.dirname(sys.executable), "citation-topics")
        cmd = [exe if os.path.exists(exe) else "citation-topics", "run", inp, os.path.join(tmp, "out"),
               "--resolution", f"{a.resolution:g}", "--min-size", str(a.min_size), "-q"]
        subprocess.run(cmd, check=True, env={**os.environ, "PYTHONHASHSEED": "0"})
        subprocess.run(cmd[:1] + ["export", os.path.join(tmp, "out"), "--vosviewer", "-q"], check=True)
        topic = {}
        with gzip.open(os.path.join(tmp, "out", "works.jsonl.gz"), "rt") as f:
            for line in f:
                w = json.loads(line)
                if w.get("topic") is not None and w["topic"] >= 0: topic[w["id"]] = w["topic"]
        T = {e["topic"]: e for e in json.load(open(os.path.join(tmp, "out", "topics.json")))}
        vos = json.load(open(os.path.join(tmp, "out", "topics_vosviewer.json")))
    size = Counter(topic.values())
    # label: the work most cited inside the topic (most cited overall when the run lists none), skipping the
    # Review of Particle Physics and Planck, which are cited everywhere
    top = {t: [x["id"] for x in T.get(t, {}).get("most_cited", [])
               if x["id"] in works and not GENERIC.search(works[x["id"]]["title"])] for t in size}
    label = {}
    for k in sorted(topic, key=lambda k: -works[k]["cites"]):
        label.setdefault(topic[k], plain(works[k]["title"]))
    for t, ids in top.items():
        if ids: label[t] = plain(works[ids[0]]["title"])
    # the author's share of each topic, as the daily scorer computes it
    share = topic_profile(load_network(a.network)[1], topic, int(time.strftime("%Y")))
    esc = lambda x: x.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    for it in vos["network"]["items"]:
        t = it["id"] - 1; lab = label.get(t, f"Topic {t}")
        it["label"] = lab if len(lab) <= 60 else lab[:58] + "…"
        e = T.get(t, {})
        years = f", {e['year_p10']}–{e['year_p90']}" if "year_p10" in e else ""
        it["description"] = (f"<b>{esc(lab)}</b><br>{size[t]:,} works{years}; your share {100 * share.get(t, 0):.1f}%"
                             "<br>Most cited inside the topic:<br>" +
                             "<br>".join(f"• {esc(plain(works[k]['title']))}" for k in top.get(t, [])[:5]))
        it["url"] = f"https://openalex.org/{top[t][0]}" if top.get(t) else it.get("url")
        it["scores"] = {**it.get("scores", {}), "Your share (%)": round(100 * share.get(t, 0), 2)}
    vos.setdefault("info", {})["title"] = f"Citation topics around {N['author']['name']}"
    out = {"format": "oa-topics/1", "author": N["author"], "built": time.strftime("%Y-%m-%d"),
           "network_built": N["built"], "params": {"resolution": a.resolution, "min_size": a.min_size, "min_cited": a.min_cited},
           "corpus": len(works), "topics": {str(t): {"size": n, "label": label[t]} for t, n in sorted(size.items())},
           "topic": {k: topic[k] for k in sorted(topic)}}
    with open(a.out, "w") as f: json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    with open(vos_path(a.out), "w") as f: json.dump(vos, f, ensure_ascii=False, separators=(",", ":"))
    log(f"wrote {a.out}: {len(topic)} of {len(works)} corpus works in {len(size)} topics, "
        f"{os.path.getsize(a.out) / 1024:.0f} KB; {oa.requests_made()} OpenAlex requests")


if __name__ == "__main__":
    main()
