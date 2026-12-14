"""Small OpenAlex client shared by the tools: API key, retries, paging, batch lookups by id.

The key comes from the environment variable OPENALEX_API_KEY, else from ~/.config/openalex/apikey. Without a key,
requests share OpenAlex's free budget of the machine's IP address (0.10 USD a day), which on shared CI runners
may already be spent; with a free key each account has 1 USD a day (about 10,000 list requests).
"""
import json, os, sys, time, urllib.error, urllib.parse, urllib.request

API = "https://api.openalex.org/"
UA = {"User-Agent": "openalex-network-match/1.0 (academic literature alert)"}
_last = [0.0]
_count = [0]


def key():
    k = os.environ.get("OPENALEX_API_KEY", "").strip()
    if not k:
        p = os.path.expanduser("~/.config/openalex/apikey")
        if os.path.exists(p): k = open(p).read().strip()
    return k


def get(path, params=None, tries=6, pause=0.12):
    """GET api.openalex.org/<path> with params; returns the JSON (exits after repeated failures)."""
    params = dict(params or {})
    if key(): params["api_key"] = key()
    url = API + path + ("?" + urllib.parse.urlencode(params) if params else "")
    for i in range(tries):
        wait = _last[0] + pause - time.time()
        if wait > 0: time.sleep(wait)
        _last[0] = time.time(); _count[0] += 1
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf8", "ignore")[:300]
            if e.code in (400, 401, 403, 404): sys.exit(f"OpenAlex {e.code}: {body}")
            time.sleep(min(60, 5 * 2 ** i) if e.code == 429 else 3 * (i + 1))
        except Exception:
            time.sleep(3 * (i + 1))
    sys.exit(f"OpenAlex did not answer: {url.split('api_key=')[0][:150]}")


def works(filt, select, limit=None):
    """Every work matching the filter (cursor paging, 200 per page)."""
    out, cursor = [], "*"
    while cursor:
        d = get("works", {"filter": filt, "select": select, "per_page": 200, "cursor": cursor})
        out += d["results"]; cursor = d["meta"].get("next_cursor")
        if not d["results"] or (limit and len(out) >= limit): break
    return out


def by_ids(ids, select, chunk=100):
    """Works by OpenAlex id (W...), 100 per request."""
    out = {}
    ids = sorted(set(ids))
    for i in range(0, len(ids), chunk):
        for w in works("openalex_id:" + "|".join(ids[i:i + chunk]), select):
            out[short(w["id"])] = w
    return out


def short(x):
    """https://openalex.org/W123 -> W123 (also for authors, topics, subfields: the last path part)."""
    return (x or "").rstrip("/").rsplit("/", 1)[-1]


def abstract(inv):
    """Plain abstract from OpenAlex's inverted index."""
    if not inv: return ""
    pos = sorted((p, w) for w, ps in inv.items() for p in ps)
    return " ".join(w for _, w in pos)


def requests_made():
    return _count[0]
