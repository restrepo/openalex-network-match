#!/usr/bin/env python3
"""Build the site: one page per publication day for the last --days days (yesterday back, in --tz) and an index with
the author's main subfields and topics.

  python3 build_site.py --network network_A5049648126.json --site site [--days 5] [--settle 7] [--subfields ...]

OpenAlex keeps adding a day's works for days afterwards, so a day's page is rebuilt at every run until it was
built --settle days after its date; pages made by older code or other settings are rebuilt too.
"""
import argparse, hashlib, html, json, os, shutil, subprocess, sys, time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))


def index(site, man, net, args):
    e = html.escape
    A = net["author"]; c = net["counts"]
    days = sorted(man.values(), key=lambda d: d["date"], reverse=True)
    cards = "".join(
        f'<article class="day"><div class="eyebrow">{e(d["date"])} · {e(time.strftime("%A", time.strptime(d["date"], "%Y-%m-%d")))}</div>'
        f'<h2><a href="{e(d["page"])}">{d["nrel"]} of {d["nlist"]} works match</a></h2><ol>'
        + "".join(f'<li><span class="sc">{x["score"]:.0f}</span><span><a href="{e(x["url"])}">{e(x["title"])}</a></span></li>' for x in d["top"])
        + f'</ol><a class="open" href="{e(d["page"])}">Open the ranked listing →</a></article>' for d in days)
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
network and topics of their work. One page per publication day; recent days are rebuilt for a week while OpenAlex adds works.</p></header>
<section class="days">{cards or "<p>No day built yet.</p>"}</section>
<section class="profile"><h3>Profile</h3>
<p class="dek"><a href="https://openalex.org/{e(A["id"])}">{e(A["name"])}</a>{orcid}{" · " + e(A["institution"]) if A.get("institution") else ""} ·
{A["works"]} works, {A["cited_by"]:,} citations, h-index {A.get("h_index")}. Shares from {c["own"]} works with at most
{net["params"]["max_authors"]} authors, each counting half as much every {net["params"]["half_life"]:g} years.</p>
<div><h3>Subfields</h3><div class="shares">{subs}</div></div>
<div><h3>Topics</h3><div class="shares">{tops}</div></div></section>
<footer><p><b>Network.</b> {c["own"]} of the author's works, the {c["core_refs"]} works they cite at least {net["params"]["min_shared"]} times and
{c["citing"]} works since {int(net["built"][:4]) - net["params"]["recent_years"]} citing them, from OpenAlex on {e(net["built"])}.
File: <a href="{e(os.path.basename(args.network))}">{e(os.path.basename(args.network))}</a>.</p>
<p><b>Method.</b> Made with the tools in <a href="https://github.com/{e(args.repo)}/tree/main/tools">tools/</a>; rebuilt daily by a GitHub
Actions workflow. Updated {time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())}.</p></footer>
</div></body></html>"""
    open(os.path.join(site, "index.html"), "w").write(body)


def man_subs(args, net):
    return [s.strip() for s in args.subfields.split(",") if s.strip()] or [s["id"] for s in net["subfields"] if s["main"]]


def summary(js, th):
    rows = json.load(open(js))
    url = lambda r: f"https://doi.org/{r['doi']}" if r["doi"] else f"https://openalex.org/{r['id']}"
    return {"nlist": len(rows), "nrel": sum(r["score"] >= th for r in rows),
            "top": [{"title": r["title"], "score": r["score"], "url": url(r)} for r in rows if r["score"] >= th][:3]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--network", required=True); ap.add_argument("--site", default="site")
    ap.add_argument("--days", type=int, default=5); ap.add_argument("--settle", type=int, default=7)
    ap.add_argument("--tz", default="America/Bogota"); ap.add_argument("--subfields", default="")
    ap.add_argument("--threshold", type=float, default=15); ap.add_argument("--next", type=int, default=20)
    ap.add_argument("--next-min-score", type=float, default=10)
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
    cand = [today - timedelta(days=i) for i in range(1, args.days + 1)]
    code = hashlib.sha256(b"".join(open(os.path.join(HERE, f), "rb").read() for f in ("oa_match.py", "oa.py", "build_site.py")) +
                          f"{args.threshold:g}|{args.next}|{args.next_min_score:g}|{args.subfields}|{net['built']}".encode()).hexdigest()[:12]
    for d in cand:
        ds = d.isoformat(); page = f"day-{ds}.html"; out = os.path.join(args.site, page)
        old = man.get(ds)
        if old and os.path.exists(out) and old.get("code") == code and (date.fromisoformat(old["built"]) - d).days >= args.settle:
            print(f"{ds}: settled", file=sys.stderr); continue
        p = subprocess.run([sys.executable, "-I", os.path.join(HERE, "oa_match.py"), "--network", args.network, "--date", ds,
                            "--out", out, "--subfields", args.subfields, "--threshold", str(args.threshold), "--next", str(args.next),
                            "--next-min-score", str(args.next_min_score)], stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        sys.stderr.write(p.stderr)
        if p.returncode != 0: print(f"{ds}: not built", file=sys.stderr); continue
        man[ds] = {"date": ds, "page": page, "built": today.isoformat(), "code": code, **summary(os.path.splitext(out)[0] + ".json", args.threshold)}
    keep = {d.isoformat() for d in cand}
    for ds in [k for k in man if k not in keep]:        # only the last --days days are kept
        for f in (f"day-{ds}.html", f"day-{ds}.json"):
            if os.path.exists(os.path.join(args.site, f)): os.remove(os.path.join(args.site, f))
        del man[ds]
    json.dump(sorted(man.values(), key=lambda x: x["date"], reverse=True), open(mpath, "w"), ensure_ascii=False, indent=1)
    index(args.site, man, net, args)
    print(f"index: {len(man)} days -> {args.site}/index.html", file=sys.stderr)


if __name__ == "__main__":
    main()
