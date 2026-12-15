#!/usr/bin/env python3
"""Build the site: one page per weekday for the last --days weekdays (a Monday page also lists its weekend), in --tz, and an index with
the author's main subfields and topics.

  python3 build_site.py --network network_A5049648126.json --site site [--days 5] [--settle 7] [--subfields ...]

OpenAlex keeps adding a day's works for days afterwards, so a day's page is rebuilt at every run until it was
built --settle days after its date; pages made by older code or other settings are rebuilt too.

Delay: OpenAlex needs at least 3 days to add a day's arXiv preprints, so the newest page is the day --delay weekdays
before today (default 4; 0: the last weekday before today), and the --days pages go back from it, one per weekday:
there are no weekend pages, and each Monday page also lists the works of the Saturday and Sunday before it.

Newly indexed works: a work whose OpenAlex record was created after its day had left the listed days never appeared
on its own day's page. Each run scans the --late-days publication days before the listed ones (id and dates only)
and adds each such work to the page that was the newest when its record was created, in a section of its own.

Topics: with --topics (the citation-topic map of build_topics.py) every score goes through the topic gate of
oa_match.py, and the index links the map's graph of topics in VOSviewer Online.
"""
import argparse, hashlib, html, json, os, shutil, subprocess, sys, tempfile, time, urllib.parse
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import oa  # noqa: E402
from oa_match import load_network, topic_profile  # noqa: E402


def back(d, n):
    """The n-th weekday before d (d itself for n = 0)."""
    for _ in range(n):
        d -= timedelta(days=1)
        while d.weekday() >= 5: d -= timedelta(days=1)
    return d


def newest(t, delay):
    """The newest listed day on date t: the delay-th weekday before t (delay 0: the last weekday before t)."""
    return back(t, max(delay, 1))


def first(d):
    """The first publication day on d's page: the Saturday before a Monday, else d."""
    return d - timedelta(days=2) if d.weekday() == 0 else d


def page_of(p):
    """The page listing works published on p: p itself on a weekday, the next Monday on a weekend."""
    return p + timedelta(days=7 - p.weekday()) if p.weekday() >= 5 else p


def late_works(subs, today, days, late_days, delay):
    """{page day: [work ids]}: works dated in the --late-days days before the listed ones whose record was created when
    their day was no longer listed, each assigned to the newest day listed on the date its record was created."""
    if late_days <= 0: return {}
    oldest = back(newest(today, delay), days - 1)
    lo, hi = first(oldest) - timedelta(days=late_days), first(oldest) - timedelta(days=1)
    out = {}
    for w in oa.works(f"primary_topic.subfield.id:{'|'.join(subs)},from_publication_date:{lo},to_publication_date:{hi},"
                      "type:!paratext,type:!erratum,type:!retraction,is_retracted:false", "id,publication_date,created_date"):
        p, c = date.fromisoformat(w["publication_date"]), date.fromisoformat(w["created_date"][:10])
        pg = newest(c, delay)
        if page_of(p) < back(pg, days - 1) and pg >= oldest:     # its page had left the listing; that page is still listed
            out.setdefault(pg.isoformat(), []).append(oa.short(w["id"]))
    return {k: sorted(v) for k, v in out.items()}


def delay_note(delay):
    if delay:
        return (f"The newest page is the day {delay} weekday{'s' if delay != 1 else ''} before today, because OpenAlex needs at least 3 days "
                "to add a day's arXiv preprints. To list up to the last weekday, set the repository variable <code>DELAY</code> to <code>0</code> "
                "(Settings → Secrets and variables → Actions → Variables); the newest pages then hold mostly journal articles until "
                "the preprints arrive.")
    return ("The newest page is the last weekday before today. OpenAlex needs at least 3 days to add a day's arXiv preprints, so the newest pages hold "
            "mostly journal articles until then; the repository variable <code>DELAY</code> (weekdays, default 4) moves the newest page back.")


def index(site, man, net, args, vos="", tm=None, tvos=""):
    e = html.escape
    A = net["author"]; c = net["counts"]
    days = sorted(man.values(), key=lambda d: d["date"], reverse=True)
    cards = "".join(
        f'<article class="day"><div class="eyebrow">{e(d["date"])} · {e(time.strftime("%A", time.strptime(d["date"], "%Y-%m-%d")))}'
        f'{" (with the weekend)" if d.get("from", d["date"]) != d["date"] else ""}</div>'
        f'<h2><a href="{e(d["page"])}">{d["nrel"]} of {d["nlist"]} works match</a></h2><ol>'
        + "".join(f'<li><span class="sc">{x["score"]:.0f}</span><span><a href="{e(x["url"])}">{e(x["title"])}</a></span></li>' for x in d["top"])
        + "</ol>" + (f'<p class="meta">+ {d["nlate_rel"]} of {d["nlate"]} newly indexed works from earlier days</p>' if d.get("nlate") else "")
        + f'<a class="open" href="{e(d["page"])}">Open the ranked listing →</a></article>' for d in days)
    subs = "".join(f'<div class="share{" main" if s["main"] else ""}"><span>{e(s["name"])}{" (listed)" if s["id"] in man_subs(args, net) else ""}</span>'
                   f'<span class="mb"><i style="width:{round(100 * s["share"])}%"></i></span><span class="n">{100 * s["share"]:.0f}%</span></div>'
                   for s in net["subfields"][:6])
    tops = "".join(f'<div class="share"><span><a href="https://openalex.org/{e(t["id"])}">{e(t["name"])}</a></span>'
                   f'<span class="mb"><i style="width:{round(100 * t["share"] / net["topics"][0]["share"])}%"></i></span><span class="n">{100 * t["share"]:.1f}%</span></div>'
                   for t in net["topics"][:10])
    orcid = f' · <a href="{e(A["orcid"])}">ORCID</a>' if A.get("orcid") else ""
    body = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>OpenAlex Network Match</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Spectral:wght@600&family=IBM+Plex+Sans:wght@400;600&family=IBM+Plex+Mono:wght@400&display=swap">
<link rel="stylesheet" href="style.css">
<script>window.MathJax={{tex:{{inlineMath:[['$','$'],['\\\\(','\\\\)']]}}}};</script>
<script async src="https://cdn.jsdelivr.net/npm/mathjax@3.2.2/es5/tex-chtml.js"></script></head><body><div class="wrap">
<header><div class="eyebrow">OpenAlex network match</div><h1>New works close to {e(A["name"])}</h1>
<p class="dek">Each day's works in {e(A["name"])}'s main subfields, as indexed by OpenAlex, ranked by how strongly they belong to the citation
network and topics of their work. One page per weekday (Monday's also lists the weekend's works); recent days are rebuilt while OpenAlex adds works, and works
it adds too late for their own day appear as "newly indexed" on a later page.</p>
<p class="dek note">{delay_note(args.delay)}</p></header>
<section class="days">{cards or "<p>No day built yet.</p>"}</section>
<section class="profile"><h3>Profile</h3>
<p class="dek"><a href="https://openalex.org/{e(A["id"])}">{e(A["name"])}</a>{orcid}{" · " + e(A["institution"]) if A.get("institution") else ""} ·
{A["works"]} works, {A["cited_by"]:,} citations, h-index {A.get("h_index")}. Shares from {c["own"]} works with at most
{net["params"]["max_authors"]} authors, each counting half as much every {net["params"]["half_life"]:g} years.</p>
<div><h3>Subfields</h3><div class="shares">{subs}</div></div>
<div><h3>OpenAlex topics</h3><div class="shares">{tops}</div></div>
{f'<div><h3>Citation topics</h3><p class="meta">The network and the works it cites, {tm["corpus"]:,} in all, grouped into {len(tm["topics"])} topics by their citation links with <a href="https://github.com/restrepo/citation-topics">citation-topics</a> on {e(tm["built"])} (rebuilt yearly); a work whose references lie outside your topics scores less (topic gate {args.topic_gate:g}). Your largest: '
  + "; ".join(f'{e(short_label(t["label"]))} ({100 * w:.0f}%)' for t, w in tm_top(tm, args.network)) + '.'
  + (f' <a href="{e(vos_url(args, tvos))}">See the graph of topics in VOSviewer Online →</a> One circle per topic, sized by its works and coloured by area; lines join topics as strongly as their works cite each other; <i>Color → Your share</i> colours it by your share.' if tvos else "") + '</p></div>' if tm else ""}
{f'<p class="meta"><a href="{e(vos_url(args, vos))}">See the citation network in VOSviewer Online →</a> One circle per work, sized by its links in the network and grouped into clusters by VOSviewer; lines are citations. <i>Color → Yours</i> marks your works.</p>' if vos else ""}</section>
<footer><p><b>Network.</b> {c["own"]} of the author's works, the {c["core_refs"]} works they cite at least {net["params"]["min_shared"]} times and
{c["citing"]} works since {int(net["built"][:4]) - net["params"]["recent_years"]} citing them, from OpenAlex on {e(net["built"])}.
File: <a href="{e(os.path.basename(args.network))}">{e(os.path.basename(args.network))}</a>.</p>
<p><b>Method.</b> Made with the tools in <a href="https://github.com/{e(args.repo)}/tree/main/tools">tools/</a>; rebuilt daily by a GitHub
Actions workflow. Updated {time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())}.</p></footer>
</div></body></html>"""
    open(os.path.join(site, "index.html"), "w").write(body)


def vosviewer(net):
    """The citation network for VOSviewer Online: one circle per work of its largest connected part (size: its links in
    the network, or its citations with Size -> Citations; the author's works can be coloured apart with Color ->
    Yours), lines for the citations between them. VOSviewer computes the layout and the clusters; hovering shows the
    title and the work's OpenAlex topic."""
    P = net["papers"]; ids = {p["id"]: i for i, p in enumerate(P, 1)}
    ti = net.get("topic_index") or {}
    links = {tuple(sorted((ids[p["id"]], ids[r]))) for p in P for r in p["r"] if r in ids and r != p["id"]}
    adj = defaultdict(set)
    for a, b in links: adj[a].add(b); adj[b].add(a)
    comp, todo = set(), set(adj)            # largest connected part
    while todo:
        c, st = set(), [todo.pop()]
        while st:
            x = st.pop()
            if x in c: continue
            c.add(x); st.extend(adj[x] - c)
        todo -= c
        if len(c) > len(comp): comp = c
    links = {l for l in links if l[0] in comp}
    deg = Counter(x for l in links for x in l)
    e = html.escape
    items = [{"id": ids[p["id"]], "label": f'{p["f"]} {p["y"]}', "url": f"https://openalex.org/{p['id']}",
              "description": f"<b>{e(p['t'])}</b><br>{e(p['f'])}{' et al.' if p['n'] > 1 else ''} {p['y']} · {p['c']:,} citations"
                             f"{'<br>' + e(ti[p['tp']]['name']) if p.get('tp') in ti else ''}{'<br><i>your work</i>' if p['k'] == 'R' else ''}",
              "weights": {"Links": deg[ids[p["id"]]], "Citations": p["c"]},
              "scores": {"Year": p["y"], "Yours": int(p["k"] == "R")}}
             for p in P if deg[ids[p["id"]]]]
    return {"network": {"items": items, "links": [{"source_id": a, "target_id": b, "strength": 1} for a, b in sorted(links)]},
            "config": {"terminology": {"item": "work", "items": "works", "link": "citation", "links": "citations"}},
            "info": {"title": f"Citation network of {e(net['author']['name'])}",
                     "description": f"The {net['counts']['own']} works of {e(net['author']['name'])} used for the profile, the works they cite "
                                    f"at least {net['params']['min_shared']} times and the works since {int(net['built'][:4]) - net['params']['recent_years']} "
                                    f"citing them, from OpenAlex on {net['built']}, with the citations between them."}}


def vos_url(args, name):
    owner, repo = args.repo.split("/", 1)
    return "https://app.vosviewer.com/?json=" + urllib.parse.quote(f"https://{owner.lower()}.github.io/{repo}/{name}", safe="")


def short_label(t, n=60):
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "…"


def tm_top(tm, path, n=5):
    """The author's n largest citation topics: [(topic, share)], as the scorer computes the shares."""
    prof = topic_profile(load_network(path)[1], tm["topic"], int(time.strftime("%Y")))
    return [(tm["topics"][str(t)], w) for t, w in sorted(prof.items(), key=lambda x: -x[1])[:n] if str(t) in tm["topics"]]


def man_subs(args, net):
    return [s.strip() for s in args.subfields.split(",") if s.strip()] or [s["id"] for s in net["subfields"] if s["main"]]


def summary(js, th):
    rows = json.load(open(js)); late = [r for r in rows if r.get("late")]; rows = [r for r in rows if not r.get("late")]
    url = lambda r: f"https://doi.org/{r['doi']}" if r["doi"] else f"https://openalex.org/{r['id']}"
    return {"nlist": len(rows), "nrel": sum(r["score"] >= th for r in rows),
            "nlate": len(late), "nlate_rel": sum(r["score"] >= th for r in late),
            "top": [{"title": r["title"], "score": r["score"], "url": url(r)} for r in rows if r["score"] >= th][:3]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--network", required=True); ap.add_argument("--site", default="site")
    ap.add_argument("--days", type=int, default=5); ap.add_argument("--settle", type=int, default=7)
    ap.add_argument("--tz", default="America/Bogota"); ap.add_argument("--subfields", default="")
    ap.add_argument("--threshold", type=float, default=20); ap.add_argument("--next", type=int, default=20)
    ap.add_argument("--next-min-score", type=float, default=13)
    ap.add_argument("--delay", type=int, default=4, help="the newest page is this many weekdays before today (0: yesterday)")
    ap.add_argument("--topics", default="", help="citation-topic map from build_topics.py (turns on the topic gate)")
    ap.add_argument("--topic-gate", type=float, default=0.1)
    ap.add_argument("--late-days", type=int, default=30, help="publication days scanned for newly indexed works (0: off)")
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "restrepo/openalex-network-match"))
    args = ap.parse_args()
    os.makedirs(args.site, exist_ok=True)
    open(os.path.join(args.site, ".nojekyll"), "w").close()
    shutil.copy(os.path.join(HERE, "style.css"), os.path.join(args.site, "style.css"))
    net = json.load(open(args.network))
    if os.path.dirname(os.path.abspath(args.network)) != os.path.abspath(args.site):
        shutil.copy(args.network, os.path.join(args.site, os.path.basename(args.network)))
    mpath = os.path.join(args.site, "days.json")
    man = {d["date"]: d for d in json.load(open(mpath))} if os.path.exists(mpath) else {}
    today = datetime.now(ZoneInfo(args.tz)).date()
    cand = [back(newest(today, args.delay), i) for i in range(args.days)]      # weekdays only
    tm = json.load(open(args.topics)) if args.topics and os.path.exists(args.topics) and args.topic_gate > 0 else None
    if tm and tm["author"]["id"] != net["author"]["id"]: tm = None
    tvos = ""
    if tm:
        tv = os.path.splitext(args.topics)[0] + "_vosviewer.json"
        if os.path.exists(tv):
            tvos = os.path.basename(tv)
            if os.path.dirname(os.path.abspath(tv)) != os.path.abspath(args.site): shutil.copy(tv, os.path.join(args.site, tvos))
    code = hashlib.sha256(b"".join(open(os.path.join(HERE, f), "rb").read() for f in ("oa_match.py", "oa.py", "build_site.py")) +
                          f"{args.threshold:g}|{args.next}|{args.next_min_score:g}|{args.subfields}|{net['built']}|"
                          f"{tm and tm['built']}|{args.topic_gate:g}|{args.delay}".encode()).hexdigest()[:12]
    late = late_works(man_subs(args, net), today, args.days, args.late_days, args.delay)
    print(f"newly indexed works: {sum(map(len, late.values()))} in the {args.late_days} days before the listed ones "
          f"({oa.requests_made()} requests)", file=sys.stderr)
    tmp = tempfile.mkdtemp()
    for d in cand:
        ds = d.isoformat(); page = f"day-{ds}.html"; out = os.path.join(args.site, page)
        old = man.get(ds)
        # late ids are only ever added (a scan keeps finding them while their date is in range)
        lids = sorted(set(late.get(ds, [])) | set((old or {}).get("late", []))) if old and old.get("code") == code else late.get(ds, [])
        if old and os.path.exists(out) and old.get("code") == code and old.get("late", []) == lids \
                and (date.fromisoformat(old["built"]) - d).days >= args.settle:
            print(f"{ds}: settled", file=sys.stderr); continue
        lf = os.path.join(tmp, f"late-{ds}.json"); json.dump(lids, open(lf, "w"))
        p = subprocess.run([sys.executable, "-I", os.path.join(HERE, "oa_match.py"), "--network", args.network, "--date", ds,
                            "--out", out, "--subfields", args.subfields, "--threshold", str(args.threshold), "--next", str(args.next),
                            "--next-min-score", str(args.next_min_score)] + (["--late", lf] if lids else [])
                           + (["--topics", args.topics, "--topic-gate", str(args.topic_gate)] if tm else [])
                           + (["--note", delay_note(args.delay)] if d == cand[0] else [])
                           + (["--from", first(d).isoformat()] if first(d) != d else []),
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        sys.stderr.write(p.stderr)
        if p.returncode != 0: print(f"{ds}: not built", file=sys.stderr); continue
        man[ds] = {"date": ds, "from": first(d).isoformat(), "page": page, "built": today.isoformat(), "code": code, "late": lids,
                   **summary(os.path.splitext(out)[0] + ".json", args.threshold)}
    keep = {d.isoformat() for d in cand}
    for ds in [k for k in man if k not in keep]:        # only the last --days days are kept
        for f in (f"day-{ds}.html", f"day-{ds}.json"):
            if os.path.exists(os.path.join(args.site, f)): os.remove(os.path.join(args.site, f))
        del man[ds]
    json.dump(sorted(man.values(), key=lambda x: x["date"], reverse=True), open(mpath, "w"), ensure_ascii=False, indent=1)
    vos = vosviewer(net); vname = ""
    if vos:
        vname = f"vosviewer_{net['author']['id']}.json"
        json.dump(vos, open(os.path.join(args.site, vname), "w"), ensure_ascii=False, separators=(",", ":"))
        print(f"VOSviewer: {len(vos['network']['items'])} works, {len(vos['network']['links'])} links -> {vname}", file=sys.stderr)
    index(args.site, man, net, args, vname, tm, tvos)
    print(f"index: {len(man)} days -> {args.site}/index.html", file=sys.stderr)


if __name__ == "__main__":
    main()
