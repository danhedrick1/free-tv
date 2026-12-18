"""Show details (poster, summary, genres) from TVmaze, a free TV database that needs no key.

usage:
  shows.py guide guide.json cache.json shows.json
      Look up the program titles in the guide and write shows.json for the apps.
  shows.py ondemand ondemand.json cache.json
      Add genres, network, years and the TVmaze rating to On Demand series, in place.

cache.json keeps every lookup between runs (it lives on the guide branch next to shows.json),
so each run only asks TVmaze about titles it has never seen. Titles TVmaze doesn't know are
asked again after RETRY_DAYS. If TVmaze can't be reached, the cached answers are used as they are.

shows.json, for the apps:
  {"updated": "...",
   "t": {key: show_id},          key = the guide title, lower case, letters and digits only
   "s": {show_id: {"n": name, "img": poster url, "s": summary, "g": [genres],
                   "y": "1959-1973", "net": network, "r": 8.1}}}
To find the show for a program, an app makes the key from the guide's title and looks it up in "t".

Matching is strict on purpose: a title only counts as a show when TVmaze has a show with exactly
that name (ignoring case, punctuation and a leading "The"). Guide titles like "Bonanza: The Gift"
or "Sozzi Unleashed Episode 5" are tried without the part after the colon or the episode number.
"""
import datetime as dt
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request

API = "https://api.tvmaze.com"
UA = "HedrickTV-guide/1.0 (+https://github.com/danhedrick1/free-tv)"
GAP = 0.6            # TVmaze allows 20 calls per 10 seconds; stay under it
MAX_CALLS = 1200     # per run; the rest are looked up on the next run
TIME_BUDGET = 11 * 60  # seconds of lookups per run, so the build never hits its time limit
RETRY_DAYS = 14
SUMMARY = 240

calls = 0
offline = False
started = time.time()


def key(t):
    return re.sub(r"[^a-z0-9]", "", (t or "").lower())


def bare(t):
    """Name used to compare a title with a TVmaze show name."""
    k = key(re.sub(r"^\s*the\s+", "", t or "", flags=re.I))
    return k


def candidates(title):
    """The guide title, then simpler forms of it, most specific first."""
    t = re.sub(r"\s+", " ", html.unescape(title or "")).strip()
    t = re.sub(r"^(new|premiere|live|encore)\s*[:\-]\s*", "", t, flags=re.I)
    out = [t]
    s = re.sub(r"\s*\((19|20)\d\d\)\s*$", "", t)                      # "Name (1999)"
    s = re.sub(r"\s*[-:,]?\s*(season|series)\s*\d+.*$", "", s, flags=re.I)
    s = re.sub(r"\s*[-:,]?\s*(s\d+\s*e\d+|ep(isode)?\.?\s*\d+|#\d+|part\s*\d+).*$", "", s, flags=re.I)
    out.append(s)
    for sep in (": ", " - ", " | "):
        if sep in s:
            out.append(s.split(sep, 1)[0])
    seen, res = set(), []
    for c in out:
        c = c.strip(" -:|")
        if len(key(c)) >= 3 and key(c) not in seen:
            seen.add(key(c)); res.append(c)
    return res


def get(path, **q):
    global calls, offline
    if offline or calls >= MAX_CALLS or time.time() - started > TIME_BUDGET:
        return None
    url = API + path + ("?" + urllib.parse.urlencode(q) if q else "")
    for attempt in range(4):
        calls += 1
        time.sleep(GAP)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return []
            if e.code == 429:
                time.sleep(5 * (attempt + 1)); continue
            print("tvmaze", e.code, url)
        except Exception as e:
            print("tvmaze unreachable:", e)
            offline = True
            return None
    return None


def summary(text):
    text = re.sub(r"<[^>]+>", " ", html.unescape(text or ""))
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= SUMMARY:
        return text
    cut = text[:SUMMARY]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    return cut[:end + 1] if end > 100 else cut.rsplit(" ", 1)[0] + "…"


def slim(show):
    img = show.get("image") or {}
    img = (img.get("medium") or img.get("original") or "").replace("http://", "https://")
    net = (show.get("network") or show.get("webChannel") or {}).get("name") or ""
    y1 = (show.get("premiered") or "")[:4]
    y2 = (show.get("ended") or "")[:4]
    years = y1 if not y2 or y2 == y1 else f"{y1}-{y2}"
    if y1 and not y2 and show.get("status") == "Running":
        years = f"{y1}-"
    d = {"n": show.get("name") or "", "img": img, "s": summary(show.get("summary")),
         "g": show.get("genres") or [], "y": years, "net": net,
         "r": (show.get("rating") or {}).get("average")}
    return {k: v for k, v in d.items() if v not in ("", None, [])}


def pick(results, name, year=None, aired=None):
    """The TVmaze show whose name is exactly this title (English ones first).
    year (from "Name (1954)"): the show must have started within a year of it.
    aired (a year the show is known to have run, from On Demand): prefer shows running then.
    Several shows with one name (Frasier 1993 and 2023): a much more popular one wins (Archer
    2009 over Archer 1975); when they're about as popular, the original wins, because free
    channels nearly always run the original."""
    want = bare(name)
    exact = [r["show"] for r in results or [] if bare(r.get("show", {}).get("name")) == want]
    start = lambda s: int((s.get("premiered") or "0")[:4] or 0)
    if year:
        exact = [s for s in exact if start(s) and abs(start(s) - year) <= 1]
    if aired:
        ran = [s for s in exact if start(s) and start(s) <= aired
               <= int((s.get("ended") or "9999")[:4])]
        exact = ran or exact
    eng = [s for s in exact if s.get("language") == "English"]
    exact = eng or exact
    if not exact:
        return None
    top = max(s.get("weight") or 0 for s in exact)
    close = [s for s in exact if (s.get("weight") or 0) >= top - 5]
    return min(close, key=lambda s: s.get("premiered") or "9999")


def lookup(title, cache, today, aired=None):
    """TVmaze show id for a title (0 = not a known show), using and filling the cache."""
    q, shows = cache.setdefault("q", {}), cache.setdefault("s", {})
    m = re.search(r"\(((?:19|20)\d\d)\)", title or "")
    year = int(m.group(1)) if m else None
    for c in candidates(title):
        k = key(c) + (str(year) if year else "") + (f"@{aired}" if aired else "")
        hit = q.get(k)
        if hit is not None:
            sid, day = hit
            if sid:
                return sid
            if today - day < RETRY_DAYS:
                continue
        res = get("/search/shows", q=c)
        if res is None:                      # out of calls or offline: try again next run
            continue
        show = pick(res, c, year, aired)
        if show:
            sid = str(show["id"])
            shows[sid] = slim(show)
            q[k] = [sid, today]
            return sid
        q[k] = [0, today]
    return 0


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save(path, doc):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))


def do_guide(guide_file, cache_file, out):
    guide = load(guide_file).get("ch", {})
    cache = load(cache_file)
    today = dt.date.today().toordinal()
    # Most-aired titles first, so the shows people are most likely to see get looked up first.
    count = {}
    for progs in guide.values():
        for p in progs:
            if len(p) > 2 and p[2]:
                count[p[2]] = count.get(p[2], 0) + 1
    titles, ids = sorted(count, key=lambda t: -count[t]), {}
    for t in titles:
        sid = lookup(t, cache, today)
        if sid:
            ids[key(t)] = sid
    used = set(ids.values())
    doc = {"updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
           "t": ids, "s": {i: cache["s"][i] for i in used if i in cache.get("s", {})}}
    save(out, doc)
    save(cache_file, cache)
    print(f"{len(titles)} guide titles, {len(ids)} matched to {len(used)} shows "
          f"({calls} TVmaze calls{', TVmaze unreachable' if offline else ''})")


def do_ondemand(od_file, cache_file):
    doc = load(od_file)
    if not doc.get("items"):
        print("no On Demand list"); return
    cache = load(cache_file)
    today = dt.date.today().toordinal()
    n = 0
    for it in doc["items"].values():
        if it.get("kind") != "series":
            continue
        y = it.get("y")
        sid = lookup(it.get("t"), cache, today, y if isinstance(y, int) and y > 1900 else None)
        show = cache.get("s", {}).get(sid) if sid else None
        if not show:
            continue
        n += 1
        it["tvm"] = sid
        for src, dst in (("g", "g"), ("net", "net"), ("y", "yrs"), ("r", "tvr")):
            if show.get(src):
                it[dst] = show[src]
        if not it.get("d") and show.get("s"):
            it["d"] = show["s"]
        if not it.get("img") and show.get("img"):
            it["img"] = show["img"]
    save(od_file, doc)
    print(f"{n} On Demand series matched on TVmaze ({calls} calls)")


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "guide" and len(sys.argv) == 5:
        do_guide(*sys.argv[2:5])
    elif mode == "ondemand" and len(sys.argv) == 4:
        do_ondemand(*sys.argv[2:4])
    else:
        sys.exit(__doc__)
