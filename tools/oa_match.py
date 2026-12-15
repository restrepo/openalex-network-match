#!/usr/bin/env python3
"""Rank one day's OpenAlex works in an author's main subfields by how strongly each belongs to the author's citation
network and topics, and write a page.

  python3 oa_match.py --network network_A5049648126.json --date 2026-12-11 --out site/day-2026-12-11.html
         [--subfields 3106,3309] [--threshold 20] [--next 20] [--next-min-score 13]

Listing: works with publication_date = --date whose primary topic is in the author's main subfields (from the
network file, or --subfields), without paratext, errata and retractions. OpenAlex keeps adding a day's works for
days afterwards, so a day's page is rebuilt for a week (see build_site.py).
Score (0-100): 35% direct citations of network works (own works 1, other network works 0.6, works with over
1,000 citations 0.06; saturating as 1 - e^-x); 30% bibliographic coupling with the own works (idf-weighted
cosine of referenced works, 0.6 best + 0.4 mean of the top three, 0.30 = full marks); 15% best coupling with
the other network works (0.35 = full marks); 10% authorship (the author 1, each co-author 0.5); 10% topics: the
work's OpenAlex topics, each counting min(1, the author's share / 0.05). The topics part alone gives 10, so the
default threshold (20) asks for a clear citation link too.
Topic gate (--topics, the citation-topic map of build_topics.py, as in hep-ph): the score is multiplied by
min(1, fit / --topic-gate), fit being how much the work's references lie in the author's citation topics (0 to 1),
unless the author or a co-author wrote it or none of its references has a topic.
Newly indexed works: --late names a JSON list of work ids dated before the listed days that OpenAlex added too
late for their own day's page (build_site.py finds them); they are scored the same way and shown in a section of
their own. Journal articles that OpenAlex links to an arXiv preprint are marked as journal versions.
Writes the page and <out>.json (every work with its score, parts and reasons).
"""
import argparse, html, json, math, os, re, sys, time
from collections import Counter

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import oa  # noqa: E402

SEL = ("id,doi,title,publication_date,type,cited_by_count,referenced_works,topics,primary_topic,authorships,"
       "primary_location,locations,created_date,abstract_inverted_index")
SKIP = "type:!paratext,type:!erratum,type:!retraction,is_retracted:false"
SKIP_TYPES = {"paratext", "erratum", "retraction"}
ARXIV = re.compile(r"arxiv\.org/(?:abs|pdf)/([a-z-]+/\d{7}|\d{4}\.\d{4,5})|10\.48550/arxiv\.([a-z-]+/\d{7}|\d{4}\.\d{4,5})", re.I)
HERE = os.path.dirname(os.path.abspath(__file__))


def listing(subs, date, frm=""):
    """The works published on date (or from frm to date: a Monday page also lists the weekend)."""
    when = f"from_publication_date:{frm},to_publication_date:{date}" if frm and frm != date else f"publication_date:{date}"
    return oa.works(f"primary_topic.subfield.id:{'|'.join(subs)},{when},{SKIP}", SEL)


def load_network(path):
    d = json.load(open(path))
    net = {p["id"]: {"kind": p["k"], "refs": set(p["r"]), "title": p["t"], "year": p["y"], "cites": p["c"],
                     "first": p["f"], "nauth": p["n"], "doi": p.get("doi", "")} for p in d["papers"]}
    return d, net


def topic_profile(net, T, now, half_life=5):
    """The author's share of each citation topic: sum over own works of 2**(-age/half_life) times the fraction of the
    work's links (its references and the network works citing it) that lie in the topic; normalised."""
    cited_by = {}
    for k, v in net.items():
        for x in v["refs"]: cited_by.setdefault(x, []).append(k)
    a = Counter()
    for k, v in net.items():
        if v["kind"] != "R": continue
        links = [T[x] for x in list(v["refs"]) + cited_by.get(k, []) if x in T]
        if not links: continue
        w = 0.5 ** (max(0, now - v["year"]) / half_life)
        for t, n in Counter(links).items(): a[t] += w * n / len(links)
    s = sum(a.values()) or 1
    return {t: x / s for t, x in a.items()}


def topic_fit(prof, refs, T):
    """Cosine between the author's topic shares and the work's references per topic, times 1 - exp(-n/5) for its n
    references with a topic (0 to 1): how much the work's bibliography lies in the author's topics."""
    q = Counter(T[x] for x in refs if x in T); n = sum(q.values())
    if not n or not prof: return 0.0
    dot = sum(prof.get(t, 0) * c for t, c in q.items())
    return dot / (math.sqrt(sum(x * x for x in prof.values())) * math.sqrt(sum(c * c for c in q.values()))) * (1 - math.exp(-n / 5))


def score_all(rows, d, net, topic_full=0.05, topics=None, gate=0.1):
    A = d["author"]["id"]; co = d.get("coauthors", {})
    prof = topic_profile(net, topics, int(time.strftime("%Y"))) if topics and gate > 0 else None
    share = {t["id"]: t["share"] for t in d["topics"]}
    D = len(net); df = Counter()
    for v in net.values(): df.update(v["refs"])
    idf = lambda x: math.log((D + 1) / (df.get(x, 0) + 1)) + 1.0
    NV = {k: {x: idf(x) for x in v["refs"]} for k, v in net.items()}
    NN = {k: math.sqrt(sum(w * w for w in v.values())) or 1 for k, v in NV.items()}
    inv = {}
    for k, v in NV.items():
        for x, w in v.items(): inv.setdefault(x, []).append((k, w))
    for r in rows:
        refs = r["refs"]; v = {x: idf(x) for x in refs}; vn = math.sqrt(sum(w * w for w in v.values())) or 1
        acc = Counter()
        for x, w in v.items():
            for k, wk in inv.get(x, ()): acc[k] += w * wk
        cs = {k: s / (vn * NN[k]) for k, s in acc.items()}
        citR = [k for k in refs if k in net and net[k]["kind"] == "R"]
        citE = sorted((k for k in refs if k in net and net[k]["kind"] == "E"), key=lambda k: -idf(k))
        topR = sorted(((c, k) for k, c in cs.items() if net[k]["kind"] == "R"), reverse=True)[:3]
        topE = sorted(((c, k) for k, c in cs.items() if net[k]["kind"] == "E"), reverse=True)[:3]
        wE = sum(0.1 if net[k]["cites"] > 1000 else 1.0 for k in citE)
        s_dir = 1 - math.exp(-(1.0 * len(citR) + 0.6 * wE))
        cR = topR[0][0] if topR else 0; mR = sum(c for c, _ in topR) / 3
        s_cpl = min(1, (0.6 * cR + 0.4 * mR) / 0.30)
        s_cplE = min(1, (topE[0][0] if topE else 0) / 0.35)
        isme = A in r["author_ids"]; coa = [co[k] for k in r["author_ids"] if k in co]
        s_auth = 1.0 if isme else min(1, 0.5 * len(coa))
        tot = sum(s for _, _, s in r["topics"]) or 1
        s_top = sum(s / tot * min(1, share.get(t, 0) / topic_full) for t, _, s in r["topics"])
        parts = (s_dir, s_cpl, s_cplE, s_auth, s_top)
        fit = topic_fit(prof, refs, topics) if prof else None
        g = 1.0 if fit is None or isme or coa or not any(x in topics for x in refs) else min(1.0, fit / gate)
        r.update(fit=None if fit is None else round(fit, 3), gate=round(g, 2), citR=citR, citE=citE, topR=topR, topE=topE, isme=isme, coauthors=coa,
                 your_topics=[n for t, n, _ in r["topics"] if share.get(t, 0) >= 0.01],
                 parts=[round(x, 2) for x in parts],
                 score=round(100 * g * sum(w * x for w, x in zip((0.35, 0.30, 0.15, 0.10, 0.10), parts)), 1))
    rows.sort(key=lambda r: -r["score"])


def arxiv_id(w):
    """The arXiv id of the work (from its DOI or any of its locations), else ''."""
    for u in [w.get("doi") or ""] + [l.get("landing_page_url") or "" for l in w.get("locations") or []]:
        m = ARXIV.search(u)
        if m: return m.group(1) or m.group(2)
    return ""


def rows_from(works):
    out = []
    for w in works:
        au = w.get("authorships") or []
        loc = w.get("primary_location") or {}
        ax = arxiv_id(w); doi = (w.get("doi") or "").lower()
        out.append({"id": oa.short(w["id"]), "doi": (w.get("doi") or "").replace("https://doi.org/", ""),
                    "title": w.get("title") or "(no title)", "date": w.get("publication_date"), "type": w.get("type"),
                    "venue": ((loc.get("source") or {}).get("display_name")) or "", "url": loc.get("landing_page_url") or "",
                    "authors": [x["author"].get("display_name") or "" for x in au],
                    "author_ids": [oa.short(x["author"].get("id")) for x in au],
                    "refs": {oa.short(x) for x in w.get("referenced_works") or []},
                    "topics": [(oa.short(t["id"]), t["display_name"], t.get("score") or 0) for t in w.get("topics") or []],
                    "abstract": oa.abstract(w.get("abstract_inverted_index")),
                    "arxiv": ax, "journal_version": bool(ax) and "10.48550/arxiv" not in doi,
                    "created": (w.get("created_date") or "")[:10]})
    return out


def label(net, k):
    v = net[k]
    return f'<a href="https://openalex.org/{k}" title="{html.escape(v["title"])}">{html.escape(v["first"])} {v["year"]}</a>'


def why(r, net):
    bits = []
    if r["isme"]: bits.append("You are an author.")
    if r["coauthors"]: bits.append("Co-authors of yours: " + ", ".join(html.escape(c) for c in r["coauthors"][:6]) + ".")
    if r["citR"]: bits.append("Cites your works: " + ", ".join(label(net, k) for k in r["citR"]) + ".")
    spec = [k for k in r["citE"] if net[k]["cites"] <= 1000]
    if spec: bits.append(f"Cites {len(spec)} network work{'s' if len(spec) > 1 else ''}: " +
                         ", ".join(label(net, k) for k in spec[:6]) + ("…" if len(spec) > 6 else "") + ".")
    for lst, who in ((r["topR"], "Closest of your works"), (r["topE"], "Closest network work")):
        if lst and lst[0][0] > 0:
            c, b = lst[0]
            bits.append(f"{who}: {label(net, b)} (coupling {c:.2f}, {len(r['refs'] & net[b]['refs'])} shared references).")
    if r["your_topics"]: bits.append("Your topics: " + ", ".join(html.escape(t) for t in r["your_topics"]) + ".")
    if r.get("gate", 1) < 1: bits.append(f"Few of its references lie in your citation topics (topic fit {r['fit']:.2f}): "
                                         f"score × {r['gate']:.2f}.")
    return " ".join(bits)


PARTS = ["Direct citations", "Coupling to your works", "Coupling to network", "Authorship", "Your topics"]


def arxiv_month(ax):
    m = re.match(r"(\d{2})(\d{2})\.", ax) or re.match(r".*/(\d{2})(\d{2})", ax)
    return f"{'19' if m.group(1) >= '91' else '20'}{m.group(1)}-{m.group(2)}" if m else ""


def page(rows, d, net, date, th, nnext, nmin, subs, out, late=(), tm=None, gate=0, note="", frm=""):
    e = html.escape
    rel = [r for r in rows if r["score"] >= th]
    below = [r for r in rows if r["score"] < th]
    nxt = [r for j, r in enumerate(below, 1) if j <= nnext or r["score"] >= nmin]
    rest = below[len(nxt):]

    def link(r):
        return f"https://doi.org/{r['doi']}" if r["doi"] else f"https://openalex.org/{r['id']}"

    def authors(r):
        names = [f"<b>{e(n)}</b>" if (k == d["author"]["id"] or k in d.get("coauthors", {})) else e(n)
                 for n, k in zip(r["authors"], r["author_ids"])]
        return ", ".join(names[:12]) + (f" … (+{len(names) - 12})" if len(names) > 12 else "")

    def jv(r):
        return (f' · journal version of <a href="https://arxiv.org/abs/{e(r["arxiv"])}">arXiv:{e(r["arxiv"])}</a>'
                f' ({arxiv_month(r["arxiv"])})' if r.get("journal_version") else "")

    def card(i, r, full=True):
        bars = "".join(f'<span class="bar"><span class="pl">{p}</span><span class="mb"><i style="width:{round(v * 100)}%"></i></span></span>'
                       for p, v in zip(PARTS, r["parts"]))
        absb = f'<p class="abs">{e(r["abstract"])}</p>' if full and r["abstract"] else ""
        return (f'<article class="paper" id="w{i}"><div class="role">#{i} · score {r["score"]:.1f}'
                f'{" · " + e(r["type"]) if r["type"] and r["type"] != "article" else ""}{" · journal version" if r.get("journal_version") else ""}'
                f'{" · newly indexed" if r.get("late") else ""}</div>'
                f'<h2><a href="{e(link(r))}">{e(r["title"])}</a></h2><div class="authors">{authors(r)}</div>'
                f'<div class="meta">{e(r["venue"])}{" · " if r["venue"] else ""}{e(r["date"] or "")} · '
                f'<a href="https://openalex.org/{r["id"]}">OpenAlex</a> · {len(r["refs"])} references{jv(r)}'
                f'{" · added to OpenAlex " + e(r["created"]) if r.get("late") else ""}</div>'
                f'{absb}<p class="why">{why(r, net)}</p><div class="bars">{bars}</div></article>')

    subnames = {s["id"]: s["name"] for s in d["subfields"]}
    A = d["author"]
    def toc_item(i, r):
        return (f'<li><a href="#w{i}"><span class="sc">{r["score"]:.0f}</span><span>{e(r["title"])}'
                f'{" <small class=tag>journal version</small>" if r.get("journal_version") else ""}</span></a></li>')
    toc = "".join(toc_item(i, r) for i, r in enumerate(rel, 1))
    # OpenAlex adds arXiv preprints 3-4 days after their date: say so while a recent day has none yet
    age = (time.time() - time.mktime(time.strptime(date, "%Y-%m-%d"))) / 86400
    fmt = lambda x, f: time.strftime(f, time.strptime(x, "%Y-%m-%d"))
    when = (f'{fmt(frm, "%A %d")} to {fmt(date, "%A %d %B %Y")}' if frm and frm != date else fmt(date, "%A, %d %B %Y"))
    pending = ('<p class="dek note">No arXiv preprint dated this day is in OpenAlex yet: they usually arrive 3–4 days after their date, '
               'and this page is rebuilt meanwhile, so for now it holds mostly journal articles.</p>'
               if age < 6 and not any("10.48550/arxiv" in (r["doi"] or "").lower() for r in rows) else "")
    late = list(late)
    lrel = [r for r in late if r["score"] >= th]; lrest = [r for r in late if r["score"] < th]
    n0 = len(rel) + len(nxt)
    late_sec = "" if not late else (
        f'<section class="late"><h3>Newly indexed</h3><p class="dek">{len(late)} work{"s" if len(late) != 1 else ""} dated before the days '
        f'listed here, added to OpenAlex too late for {"their" if len(late) != 1 else "its"} own day\'s page. {len(lrel)} score{"s" if len(lrel) == 1 else ""} {th:g} or more.</p>'
        + (f'<ol class="toc-l">{"".join(toc_item(n0 + i, r) for i, r in enumerate(lrel, 1))}</ol>' if lrel else "") + '</section>'
        + (f'<section class="list">{"".join(card(n0 + i, r) for i, r in enumerate(lrel, 1))}</section>' if lrel else "")
        + (f'<details class="more"><summary>The other {len(lrest)} newly indexed works, by score</summary><ol class="rest">'
           + "".join(f'<li><span class="sc">{r["score"]:.1f}</span><span><a href="{e(link(r))}">{e(r["title"])}</a> <small>({e(r["date"] or "")})</small></span></li>' for r in lrest)
           + "</ol></details>" if lrest else ""))
    body = f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(date)} · OpenAlex Network Match</title>
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Spectral:wght@600&family=IBM+Plex+Sans:wght@400;600&family=IBM+Plex+Mono:wght@400&display=swap">
<link rel="stylesheet" href="style.css">
<script>window.MathJax={{tex:{{inlineMath:[['$','$'],['\\\\(','\\\\)']]}}}};</script>
<script async src="https://cdn.jsdelivr.net/npm/mathjax@3.2.2/es5/tex-chtml.js"></script></head><body><div class="wrap">
<header><div class="eyebrow"><a href="index.html">OpenAlex network match</a> · {e(", ".join(subnames.get(s, s) for s in subs))}</div>
<h1>Published {e(when)}</h1>
<p class="dek">{len(rel)} of the {len(rows)} works published {"on these days" if frm and frm != date else "this day"} in {e(", ".join(subnames.get(s, s) for s in subs))} (as indexed by
OpenAlex so far) score {th:g} or more for belonging to the citation network and topics of {e(A["name"])}'s {d["counts"]["own"]} works
and the {d["counts"]["external"]} works around them. Highest score first.</p>{pending}{f'<p class="dek note">{note}</p>' if note else ""}</header>
<nav class="toc"><h3>In this listing</h3><ol>{toc or "<li>No work reaches the threshold.</li>"}</ol></nav>
<section class="list">{"".join(card(i, r) for i, r in enumerate(rel, 1))}</section>
{f'<details class="more"><summary>The next {len(nxt)} works by score</summary><section class="list">{"".join(card(len(rel) + j, r, False) for j, r in enumerate(nxt, 1))}</section></details>' if nxt else ""}
{f'<details class="more"><summary>All the other {len(rest)} works, by score</summary><ol class="rest">' + "".join(f'<li><span class="sc">{r["score"]:.1f}</span><span><a href="{e(link(r))}">{e(r["title"])}</a></span></li>' for r in rest) + "</ol></details>" if rest else ""}
{late_sec}
<footer><p><b>Score (0–100).</b> 35% direct citations of network works (your works 1, other network works 0.6, works with over 1,000
citations 0.06; saturating as 1 − e<sup>−x</sup>); 30% bibliographic coupling with your works (idf-weighted cosine of OpenAlex referenced
works, best match and mean of the top three, 0.30 = full marks); 15% best coupling with the other network works (0.35 = full marks); 10%
authorship (you, or your co-authors); 10% your topics (the work's OpenAlex topics, each counting fully when it holds at least 5% of your
topic shares).{f" The score is then multiplied by min(1, topic fit / {gate:g}), the topic fit being how much the work's references lie in your {len(tm['topics'])} citation topics (built {e(tm['built'])} with citation-topics); works by you or your co-authors are not reduced." if tm else ""}</p>
<p><b>Data.</b> <a href="https://openalex.org">OpenAlex</a>, read {time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())}; network built {e(d["built"])}.</p></footer>
</div></body></html>"""
    open(out, "w").write(body)
    json.dump([{k: (sorted(v) if isinstance(v, set) else v) for k, v in r.items() if k not in ("refs",)} | {"nrefs": len(r["refs"])}
               for r in list(rows) + late], open(os.path.splitext(out)[0] + ".json", "w"), ensure_ascii=False, indent=0)
    return len(rel)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--network", required=True); ap.add_argument("--date", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--subfields", default="", help="comma-separated subfield ids; default: the network's main subfields")
    ap.add_argument("--threshold", type=float, default=20); ap.add_argument("--next", type=int, default=20)
    ap.add_argument("--next-min-score", type=float, default=13)
    ap.add_argument("--topics", default="", help="citation-topic map made by build_topics.py: turns on the topic gate")
    ap.add_argument("--topic-gate", type=float, default=0.1, help="with --topics, scores are multiplied by min(1, topic fit / this) (0: no gate)")
    ap.add_argument("--from", dest="frm", default="", help="list the works from this date to --date (a Monday with its weekend)")
    ap.add_argument("--note", default="", help="HTML note shown under the page's header")
    ap.add_argument("--late", default="", help="JSON file with the ids of newly indexed works to add in their own section")
    a = ap.parse_args()
    d, net = load_network(a.network)
    subs = [s.strip() for s in a.subfields.split(",") if s.strip()] or [s["id"] for s in d["subfields"] if s["main"]]
    tm = json.load(open(a.topics)) if a.topics and os.path.exists(a.topics) and a.topic_gate > 0 else None
    if tm and tm["author"]["id"] != d["author"]["id"]:
        print(f"[warn] {a.topics} is for author {tm['author']['id']}, not {d['author']['id']}: no topic gate", file=sys.stderr); tm = None
    T = tm and tm["topic"]
    rows = rows_from(listing(subs, a.date, a.frm))
    score_all(rows, d, net, topics=T, gate=a.topic_gate)
    late = []
    if a.late:
        ids = set(json.load(open(a.late))) - {r["id"] for r in rows}
        late = [r for r in rows_from(w for w in oa.by_ids(ids, SEL).values() if w.get("type") not in SKIP_TYPES and not w.get("is_retracted"))]
        score_all(late, d, net, topics=T, gate=a.topic_gate)
        for r in late: r["late"] = True
    n = page(rows, d, net, a.date, a.threshold, a.next, a.next_min_score, subs, a.out, late, tm, a.topic_gate, a.note, a.frm)
    print(f"{a.date}: {n} of {len(rows)} works with score >= {a.threshold:g}"
          + (f", {sum(r['score'] >= a.threshold for r in late)} of {len(late)} newly indexed" if late else "")
          + f" -> {a.out} ({oa.requests_made()} requests)", file=sys.stderr)
    for r in rows[:n + 5]:
        print(f"{r['score']:5.1f}  {r['id']:12s} {r['title'][:85]}")


if __name__ == "__main__":
    main()
