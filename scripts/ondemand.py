"""Build ondemand.json: free, legal movies and shows for HedrickTV's On Demand screen.

Three sources, all free and legal:
  * Tubi     - Tubi's own genre rows from tubitv.com. Titles open in the Tubi app
               (Roku deep link) or on tubitv.com (web app).
  * Classics - public-domain feature films from the Internet Archive. They are plain
               MP4 files, so they play inside HedrickTV itself.
  * YouTube  - full movies posted by the studios themselves on their official YouTube
               channels (list in sources/ondemand_youtube.txt). They open in the YouTube app.

Usage: python scripts/ondemand.py ondemand.json ondemand-yt.json sources/ondemand_youtube.txt

ondemand-yt.json remembers YouTube movies between runs, because a channel feed only
shows its 15 newest uploads. Anything that has gone from YouTube is dropped.

Output shape (kept small for the Roku):
  {"updated": ISO time,
   "shelves": [{"name": "Tubi: Comedy", "src": "tubi", "items": [key, ...]}, ...],
   "items": {key: {"t": title, "y": year, "d": blurb, "m": minutes, "r": rating,
                   "img": poster, "w": wide picture (tubi), "src": "tubi"|"ia"|"yt"|"vimeo"|"rss",
                   "id": source id,
                   "kind": "movie"|"series", "url": MP4 (ia only), "mature": bool}}}
"""
import concurrent.futures as cf
import datetime as dt
import html
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

UA = {"User-Agent": "Mozilla/5.0 (HedrickTV on-demand list builder)"}
MATURE_RATINGS = {"R", "NC-17", "TV-MA", "X"}

# Tubi rows to show, in order. Slug -> shelf name (None = use Tubi's own title).
TUBI_ROWS = [
    ("most_popular", "Popular"),
    ("featured", None),
    ("recently_added", None),
    ("movie_night", None),
    ("family_movies", None),
    ("comedy", None),
    ("action", None),
    ("drama", None),
    ("thrillers", None),
    ("horror", None),
    ("sci_fi_and_fantasy", None),
    ("romance", None),
    ("mystery", None),
    ("documentary", None),
    ("westerns", None),
    ("war_movies", None),
    ("classics", None),
    ("modern_classics", None),
    ("cult_favorites", None),
    ("award_winners_and_nominees", None),
    ("holiday_hits", None),
    ("recommended_tv", "TV Shows"),
]

# Internet Archive: films marked public domain by the archive's Feature Films collection.
# The mark is set by whoever uploaded the film, so it is checked again here:
#  - American films from 1963 or before. Those needed a copyright notice and a renewal after
#    28 years, and the ones in this collection are the ones that missed it. From 1964 on,
#    renewal was automatic, so only films famous for having no notice at all are kept
#    (IA_LATE_OK).
#  - No foreign films from after 1930. A 1996 law brought back US copyright for most of
#    them, whatever the mark says. Films from 1930 or before are public domain in the US anyway.
#  - IA_DOUBT lists well-known films that keep getting uploaded but are still under copyright.
IA_QUERY = "collection:feature_films AND mediatype:movies AND licenseurl:*publicdomain*"
IA_MAX_YEAR = 1963
IA_LATE_OK = re.compile(r"^night of the living dead$", re.I)
IA_DOUBT = re.compile(r"^(rebecca|the killing|it'?s a wonderful life|casablanca|citizen kane|"
                      r"the wizard of oz|king kong|gone with the wind|the maltese falcon|"
                      r"the third man|vertigo|psycho|rear window|notorious|spellbound|"
                      r"the 39 steps|the lady vanishes|sabotage|secret agent|young and innocent|"
                      r"jamaica inn|the man who knew too much|"  # British Hitchcock (1996 law)
                      r"to kill a mockingbird|the great dictator|modern times|city lights)$", re.I)
IA_FOREIGN = re.compile(r"\b(italian|german|french|spanish|mexican|brazil\w*|swedish|danish|"
                        r"norwegian|finnish|russian|soviet|polish|czech|hungarian|japanese|"
                        r"chinese|hong kong|korean|indian|bollywood|turkish|greek|filipino|"
                        r"subtitle[sd]?|dubbed|peplum|giallo|kaiju|sword and sandal|"
                        r"spaghetti western|eurospy|krimi)\b", re.I)
IA_MIN_DOWNLOADS = 1000  # fewer than this is mostly duplicates, fragments and poor copies
IA_CANDIDATES = 3000     # most-watched candidates to look at
IA_KEEP = 1500           # films kept after checking for a playable MP4
IA_MIN_SECONDS = 40 * 60
IA_SKIP = re.compile(r"\b(sex|sexual|nudist|nude|nudity|naked|striptease|burlesque|"
                     r"exploitation|sexploitation|erotic|adults? only|stag|perversions?|"
                     r"porn\w*|lesbian vampire|trailers?|preview|excerpts?|clip|reel \d|"
                     r"colou?ri[sz]ed|coloured version)\b", re.I)  # colorized copies are new, copyrighted works
IA_SHELVES = [  # (shelf name, regex on subject + title, extra test)
    ("Comedy", r"comed|funny|slapstick|laurel|chaplin|keaton|stooges|marx", None),
    ("Drama & Romance", r"drama|romance|romantic|melodrama", None),
    ("Mystery & Film Noir", r"noir|mystery|detective|crime|sherlock|gangster|thriller", None),
    ("Horror", r"horror|monster|vampire|zombie|ghost|haunted|creature", None),
    ("Sci-Fi", r"sci-?fi|science fiction|space|alien|martian|robot|planet", None),
    ("Westerns", r"western|cowboy|outlaw|frontier|gunfight", None),
    ("War", r"\bwar\b|wwii|world war|army|navy|combat|soldier", None),
    ("Cartoons & Animation", r"animat|cartoon|fleischer|popeye|betty boop|superman", None),
    ("Silent Films", r"silent", lambda it: (it.get("y") or 9999) < 1930),
]


def fetch(url, timeout=40):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def blurb(text, n=200):
    text = re.sub(r"<[^>]+>", " ", html.unescape(text or ""))
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= n else text[: n - 1].rsplit(" ", 1)[0] + "…"


def https(url):
    if not url:
        return ""
    return "https:" + url if url.startswith("//") else url


# ---------- Tubi ----------

def tubi_page(slug):
    """Parse the data Tubi's web page ships for one row (about 50 titles with details)."""
    s = fetch("https://tubitv.com/category/" + slug)
    m = re.search(r"window\.__data\s*=\s*", s)
    if not m:
        raise ValueError("no page data")
    end = s.find("</script>", m.end())
    txt = s[m.end():end].rstrip().rstrip(";")
    txt = re.sub(r":undefined([,}\]])", r":null\1", txt)
    return json.JSONDecoder().raw_decode(txt)[0]


def tubi(items, shelves):
    for slug, name in TUBI_ROWS:
        try:
            data = tubi_page(slug)
        except Exception as e:  # one bad row shouldn't stop the build
            print(f"tubi {slug}: {e}", file=sys.stderr)
            continue
        box = data.get("container", {})
        meta = box.get("containerIdMap", {}).get(slug, {})
        ids = box.get("containerChildrenIdMap", {}).get(slug, [])
        videos = data.get("video", {}).get("byId", {})
        keys = []
        for cid in ids:
            v = videos.get(cid)
            if not v or not v.get("title"):
                continue
            series = v.get("type") == "s" or (cid.startswith("0") and len(cid) > 1)
            tid = cid.lstrip("0") if series else cid
            rating = ((v.get("ratings") or [{}])[0] or {}).get("value") or ""
            poster = (v.get("posterarts") or (v.get("images") or {}).get("posterarts") or [""])[0]
            wide = (v.get("landscape_images") or (v.get("images") or {}).get("landscape_images") or [""])[0]
            key = "tubi:" + tid
            items[key] = {
                "t": v["title"].strip(),
                "y": v.get("year") or None,
                "d": blurb(v.get("description")),
                "m": round((v.get("duration") or 0) / 60) or None,
                "r": rating,
                "img": https(poster),
                "w": https(wide),  # 16:9 picture for the Roku's wide tiles
                "src": "tubi",
                "id": tid,
                "kind": "series" if series else "movie",
                "tags": (v.get("tags") or [])[:3],
                "mature": rating in MATURE_RATINGS,
            }
            keys.append(key)
        if keys:
            shelves.append({"name": "Tubi: " + (name or meta.get("title") or slug).strip(),
                            "src": "tubi", "items": keys})
    print(f"tubi: {sum(1 for k in items if k.startswith('tubi:'))} titles")


# ---------- Internet Archive ----------

def ia_search():
    q = urllib.parse.urlencode([
        ("q", IA_QUERY), ("fl[]", "identifier"), ("fl[]", "title"), ("fl[]", "year"),
        ("fl[]", "downloads"), ("fl[]", "subject"), ("fl[]", "description"), ("fl[]", "language"),
        ("sort[]", "downloads desc"), ("rows", "10000"), ("output", "json"),
    ])
    docs = json.loads(fetch("https://archive.org/advancedsearch.php?" + q, 120))["response"]["docs"]
    out, seen = [], set()
    for d in docs:
        if (d.get("downloads") or 0) < IA_MIN_DOWNLOADS:
            continue
        try:
            year = int(str(d.get("year", ""))[:4])
        except ValueError:
            continue  # no year: can't tell if it's really public domain
        subj = d.get("subject") or ""
        subj = "; ".join(subj) if isinstance(subj, list) else str(subj)
        raw = str(d.get("title") or "").strip()
        title = ia_title(raw, year)
        if not title or IA_SKIP.search(raw + " " + subj) or IA_DOUBT.match(title):
            continue
        late_ok = bool(IA_LATE_OK.match(title))
        if year > IA_MAX_YEAR and not late_ok:
            continue
        lang = d.get("language") or ""
        lang = " ".join(lang) if isinstance(lang, list) else str(lang)
        foreign = (lang and not re.search(r"^\s*(en|eng|english)\b", lang, re.I)) \
            or IA_FOREIGN.search(raw + " " + subj) or re.search(r"[^\x00-\x7f\u2018-\u201d\u2013\u2014\u00e9]", raw)
        if foreign and year > 1930:
            continue
        dupe = (re.sub(r"^(the|a|an)(?=[a-z0-9])", "", re.sub(r"[^a-z0-9]", "", title.lower())), year)
        if dupe in seen:
            continue  # another upload of the same film; the most-watched copy comes first
        seen.add(dupe)
        desc = d.get("description")
        desc = desc if isinstance(desc, str) else " ".join(desc or [])
        out.append({"id": d["identifier"], "t": title, "y": year, "subj": subj, "d": blurb(desc)})
        if len(out) >= IA_CANDIDATES:
            break
    return out


def ia_title(t, year):
    """Tidy an uploaded film title: no years, quality notes or "Name, The" order."""
    t = re.split(r"\s{2,}|\s*[\u2605\u2606]|\s+CC:", t.strip())[0]   # "Title  Actor Names", "★★★ CC: ..."
    t = re.sub(r"\b(ipod( version)?|mp4|avi|dvd ?rip)\b", "", t, flags=re.I)
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"\([^)]*\b(19|20)\d\d\b[^)]*\)", "", t)            # "(1941, NTA reprint ...)"
    t = re.sub(r"\((?:[^)]*\b(?:hd|720p|1080p|restored|remaster\w*|colou?ri[sz]ed|upgrade|"
               r"version|full movie|film noir|thriller|hitch\w*)\b[^)]*)\)|\(\s*\d{4}\s*\)", "", t, flags=re.I)
    t = re.sub(r"\s*(--|-|\|)\s*(hd|restored|full movie).*$", "", t, flags=re.I)
    t = re.sub(r"\s*\([^)]*$", "", t)                      # cut-off "(..." at the end
    t = re.sub(r"\s*\(?\b(restored|hd)\b\)?\s*$", "", t, flags=re.I)
    t = re.sub(r"\s+(19|20)\d\d\s*$", "", t).strip(" -:|")
    m = re.match(r"^(.*), (The|A|An)(\s*[:(].*)?$", t)
    if m:
        t = f"{m.group(2)} {m.group(1)}{m.group(3) or ''}"
    return t.strip()


def ia_videos(ident, min_secs):
    """Every playable H.264 MP4 of at least min_secs in an item: [(name, title, secs)]."""
    meta = json.loads(fetch("https://archive.org/metadata/" + urllib.parse.quote(ident), 40))
    best = {}
    for f in meta.get("files", []):
        name, fmt = f.get("name", ""), f.get("format", "")
        if not name.lower().endswith(".mp4") or fmt not in ("h.264", "h.264 IA", "MPEG4", "512Kb MPEG4"):
            continue
        length = str(f.get("length") or "0")
        try:
            if ":" in length:
                secs = sum(float(p) * 60 ** i for i, p in enumerate(reversed(length.split(":"))))
            else:
                secs = float(length)
        except ValueError:
            secs = 0
        if secs < min_secs:
            continue
        # one entry per video: the name without the derivative suffix
        stem = re.sub(r"(\.ia)?(_512kb)?\.mp4$", "", name, flags=re.I)
        rank = 0 if fmt.startswith("h.264") else 1 if fmt == "MPEG4" else 2
        if stem not in best or rank < best[stem][0]:
            best[stem] = (rank, name, f.get("title") or "", secs)
    return [(n, t, s) for _, n, t, s in sorted(best.values(), key=lambda v: v[1])]


def ia_url(ident, name):
    return f"https://archive.org/download/{urllib.parse.quote(ident)}/{urllib.parse.quote(name)}"


def ia_file(ident):
    """The one feature-length film in an item, or None (none, or a multi-film compilation)."""
    vids = ia_videos(ident, IA_MIN_SECONDS)
    if len(vids) != 1:
        return None
    name, _, secs = vids[0]
    if secs > 200 * 60:
        return None  # a serial or mini-series in one file, not a film
    return ia_url(ident, name), round(secs / 60)


def archive(items, shelves):
    try:
        cands = ia_search()
    except Exception as e:
        print(f"archive search: {e}", file=sys.stderr)
        return
    found = {}
    with cf.ThreadPoolExecutor(12) as pool:
        futs = {pool.submit(ia_file, c["id"]): c for c in cands}
        for fut in cf.as_completed(futs):
            c = futs[fut]
            try:
                res = fut.result()
            except Exception:
                res = None
            if res:
                found[c["id"]] = (c, res)
    kept = [found[c["id"]] for c in cands if c["id"] in found][:IA_KEEP]  # keep popularity order
    keys = []
    for c, (url, mins) in kept:
        key = "ia:" + c["id"]
        items[key] = {"t": c["t"], "y": c["y"], "d": c["d"], "m": mins, "r": "",
                      "img": "https://archive.org/services/img/" + urllib.parse.quote(c["id"]),
                      "src": "ia", "id": c["id"], "kind": "movie", "url": url, "mature": False,
                      "_s": (c["subj"] + " " + c["t"]).lower()}
        keys.append(key)
    if not keys:
        return
    shelves.append({"name": "Classics: Most Watched", "src": "ia", "items": keys[:60]})
    for name, pat, test in IA_SHELVES:
        rx = re.compile(pat, re.I)
        sel = [k for k in keys if rx.search(items[k]["_s"]) or (test and test(items[k]))]
        if name == "Horror":
            # Teen profiles hide horror by shelf name or by tag; these films also sit on
            # decade and other genre shelves, so they carry the tag wherever they show up.
            for k in sel:
                items[k]["tags"] = sorted(set(items[k].get("tags", [])) | {"Horror"})
        if len(sel) >= 6:
            shelves.append({"name": "Classics: " + name, "src": "ia", "items": sel[:150]})
    # Every film is on one decade shelf, most watched first, so all of them can be found.
    decades = {}
    for k in keys:
        y = items[k]["y"]
        decades.setdefault("1920s and earlier" if y < 1930 else f"{y // 10 * 10}s", []).append(k)
    for name in sorted(decades, key=lambda n: ("0" if n.startswith("1920") else n)):
        shelves.append({"name": "Classics: " + name, "src": "ia", "items": decades[name]})
    for k in keys:
        items[k].pop("_s", None)
    print(f"archive: {len(keys)} films")


# ---------- Classic TV series (Internet Archive) ----------

EP_PATTERNS = [re.compile(r"s(?:eason)?\s*0*(\d+)\s*[ex]\s*0*(\d+)", re.I),
               re.compile(r"\b0*(\d+)x0*(\d+)\b", re.I),
               re.compile(r"\bep(?:isode)?\.?\s*#?\s*0*(\d+)", re.I)]


def episode_order(title):
    for rx in EP_PATTERNS:
        m = rx.search(title)
        if m:
            g = m.groups()
            return (int(g[0]), int(g[1]), title.lower()) if len(g) == 2 else (1, int(g[0]), title.lower())
    return (99, 999, title.lower())


CODE_RX = re.compile(r"\(?\b(s(eason)?\s*\d+\s*[ex]\s*\d+|\d+x\d+|ep(isode)?\.?\s*#?\s*\d+(\s*\d+x\d+)?|s\d+)\b\)?|"
                     r"^\s*\d{3}\s*-|\(\s*\d{4}[\s\d-]*\)|\b\d+\s*mbps\b|w/\s*commercials|\b(19[4-7]\d)\b", re.I)


def tidy_episode(title, series, aliases=()):
    t = re.sub(r"[_]+", " ", str(title))
    t = re.sub(r"\.(mp4|mpeg|avi|mkv)$", "", t, flags=re.I)
    # SquashedCamelCaseTitles -> Squashed Camel Case Titles
    t = re.sub(r"\S{12,}", lambda m: re.sub(r"(?<=[a-z])(?=[A-Z])", " ", m.group(0)), t)
    t = re.sub(r"(?i)(s\d+e\d+)(?=[a-z])", r"\1 ", t)
    base = re.sub(r"\s*\(.*\)", "", series)
    for _ in range(2):
        for name in {series, base, re.sub(r"^the\s+", "", base, flags=re.I)}:
            t = re.sub(r"^\W*" + re.escape(name) + r"\b", "", t.strip(), flags=re.I)
        t = re.sub(r"(?i)1950'?s television:?", "", t)
        t = CODE_RX.sub(" ", t).strip(" :;,.-|")
    t = re.sub(r"\bwith groucho marx\b|1950'?s television:?", "", t, flags=re.I)
    t = re.sub(r"\u00e2\S*|[\u0080-\u009f]", " ", t)                      # broken characters
    t = re.sub(r"(?i)\b(fifties|1950'?s) television\W*", "", t)
    t = re.sub(r"(?<=[a-z])(19[4-6]\d)\b", "", t)                         # "Uplift1951"
    t = re.sub(r"\(?\b(possibly\s+)?aired:?\s*[^)]*\)?", "", t, flags=re.I)  # "Aired 8 June"
    t = re.sub(r"\((?:[^)]*\b(nbc|cbs|abc|dumont|tv|comedy|drama)\b[^)]*)\)", "", t, flags=re.I)
    t = re.sub(r"\(?\b(episode\s+title|title)\s*:\s*", "", t, flags=re.I)
    t = re.sub(r"\bseason\s*\d+\s*,?", "", t, flags=re.I)
    t = re.sub(r"^\s*\d{1,2}[\s\-/.]\d{1,2}([\s\-/.]\d{2,4})?\s*-?", "", t)  # leading air dates
    t = re.sub(r"\b\d{1,2}[-/]\d{1,2}[-/]\d{2,4}\b", "", t)
    names = {series, base, re.sub(r"^the\s+", "", base, flags=re.I),
             re.sub(r"^(the\s+)?(adventures of|george)\s+|\s+(program|show)$", "", base, flags=re.I), *aliases}
    for name in sorted(names, key=len, reverse=True):
        words = re.findall(r"[a-z0-9]+", name.lower())
        if words:   # "Mr. and Mrs. North" also matches "Mr and Mrs North", "Petticoat-Junction"
            rx = r"\W*".join(words)   # at the start, or at the end after " - " or "(": "Enter the Lone Ranger" stays
            t = re.sub(r"^\W*" + rx + r"(?![a-z0-9])\W*|\s*[-(|:]\W*" + rx + r"\W*$", " ", t.strip(), flags=re.I)
    t = re.sub(r"^\W*title\s+", "", t, flags=re.I)
    t = re.sub(r"[\"`]+|''|[()]|(?<!\w)'|'(?!\w)", " ", t)              # keep "David's"
    t = re.sub(r"\s+", " ", t).strip(" :;,.-|#&")
    if re.fullmatch(r"(?i)(misc|tv show|tv episode|bbtv.*|title \d+|episode|\d+|.*\bmisc\b.*)", t or "x"):
        return ""
    return t if len(t) >= 3 else ""


def classic_tv(items, shelves, list_path):
    try:
        lines = [l for l in open(list_path, encoding="utf-8") if l.strip() and not l.lstrip().startswith("#")]
    except OSError:
        return
    keys = []
    for line in lines:
        name, query = [p.strip() for p in line.split("|", 1)]
        q = urllib.parse.urlencode([
            ("q", f"collection:classic_tv AND licenseurl:*publicdomain* AND ({query})"),
            ("fl[]", "identifier"), ("fl[]", "title"), ("fl[]", "year"), ("fl[]", "description"),
            ("sort[]", "downloads desc"), ("rows", "250"), ("output", "json")])
        try:
            docs = json.loads(fetch("https://archive.org/advancedsearch.php?" + q, 90))["response"]["docs"]
        except Exception as e:
            print(f"classic tv {name}: {e}", file=sys.stderr)
            continue
        eps, seen = [], set()
        with cf.ThreadPoolExecutor(12) as pool:
            results = list(pool.map(lambda d: (d, _safe(ia_videos, d["identifier"], 15 * 60)), docs))
        for d, vids in results:
            for vname, vtitle, secs in vids or []:
                raw = vtitle or (d.get("title") if len(vids) == 1 else vname) or vname
                raw = str(raw)
                order = episode_order(raw)
                aliases = re.findall(r'"([^"]+)"', query)
                label = tidy_episode(raw, name, aliases)
                if not label and order[0] != 99:
                    label = f"Season {order[0]}, Episode {order[1]}"
                label = label or tidy_episode(d.get("title") or "", name, aliases) or f"Episode {len(eps) + 1}"
                norm = order[:2] if order[0] != 99 else re.sub(r"\W+", "", label.lower())
                if norm in seen:
                    continue
                seen.add(norm)
                eps.append({"t": label, "url": ia_url(d["identifier"], vname), "m": round(secs / 60),
                            "_o": order})
        if len(eps) < 3:
            continue
        eps.sort(key=lambda e: e["_o"])
        for e in eps:
            e.pop("_o")
        years = [int(str(d.get("year"))[:4]) for d in docs if str(d.get("year") or "")[:4].isdigit()]
        desc = next((d.get("description") for d in docs if isinstance(d.get("description"), str)), "")
        key = "iatv:" + re.sub(r"\W+", "_", name.lower()).strip("_")
        items[key] = {"t": name, "y": min(years) if years else None, "d": blurb(desc), "m": None,
                      "r": "", "img": "https://archive.org/services/img/" + urllib.parse.quote(docs[0]["identifier"]),
                      "src": "ia", "id": key[5:], "kind": "series", "eps": eps[:300], "mature": False}
        keys.append(key)
        print(f"classic tv {name}: {len(eps)} episodes")
    if keys:
        shelves.append({"name": "Classics: TV Series", "src": "ia", "items": keys})


# ---------- Documentaries that play in the app (Internet Archive) ----------
# (shelf, search, shortest film in minutes, most items, kind)
#  - NASA's own films: works of the US government are public domain.
#  - Prelinger Archives: business and industry films, released as public domain by the
#    collection's owner, Rick Prelinger.
#  - The Computer Chronicles (PBS, 1983-2002): the Archive hosts the series with its
#    producer's permission; it plays from the Archive, as on archive.org.
IA_DOCS = [
    ("Docs: NASA & Space", "collection:nasa AND mediatype:movies AND NOT title:(hoax OR conspiracy OR eclips "
     "OR \"sci files\" OR ksnn OR \"video series\" OR b-roll OR raw OR progress OR report OR briefing OR "
     "taxiways OR resource OR announces OR conference OR shatner OR animation)", 10, 60, "movie"),
    ("Docs: Business & Industry Films", "collection:prelinger AND (subject:(business OR industry OR "
     "industrial OR corporations OR sales OR advertising OR manufacturing OR economics OR technology))", 8, 120, "movie"),
]
IA_DOC_SERIES = [
    ("The Computer Chronicles", "collection:computerchronicles", "Docs: Tech & Computers"),
]


def ia_docs(items, shelves):
    for shelf, query, min_mins, most, kind in IA_DOCS:
        q = urllib.parse.urlencode([
            ("q", query), ("fl[]", "identifier"), ("fl[]", "title"), ("fl[]", "year"), ("fl[]", "date"),
            ("fl[]", "description"), ("sort[]", "downloads desc"), ("rows", str(most * 4)), ("output", "json")])
        try:
            docs = json.loads(fetch("https://archive.org/advancedsearch.php?" + q, 90))["response"]["docs"]
        except Exception as e:
            print(f"{shelf}: {e}", file=sys.stderr)
            continue
        docs = [d for d in docs if not IA_SKIP.search(str(d.get("title") or ""))]
        with cf.ThreadPoolExecutor(12) as pool:
            found = list(pool.map(lambda d: (d, _safe(ia_videos, d["identifier"], min_mins * 60)), docs))
        keys, seen = [], set()
        for d, vids in found:
            if not vids or len(vids) != 1 or vids[0][2] > 200 * 60:
                continue
            title = ia_title(re.sub(r"\.(wmv|mp4|mov)$|^[a-z]{2,4}[-_]?\d{3,}\w*?[_ ]", "",
                                    str(d.get("title") or "").replace("_", " "), flags=re.I), None)
            letters = [c for c in title if c.isalpha()]
            if letters and sum(c.isupper() for c in letters) > 0.7 * len(letters):   # SHOUTING TITLES
                title = re.sub(r"\b(\d+)mm\b", r"\1mm", title.title(), flags=re.I)
                title = re.sub(r"\b(Nasa|Iss|Sts|Tli)\b", lambda m: m.group(1).upper(), title)
                title = re.sub(r"\b(And|Of|The|In|On|For)\b(?!$)", lambda m: m.group(1).lower(), title)
                title = title[:1].upper() + title[1:]
            norm = re.sub(r"[^a-z0-9]", "", title.lower())
            if not title or norm in seen:
                continue
            seen.add(norm)
            y = str(d.get("year") or d.get("date") or "")[:4]
            desc = d.get("description")
            desc = desc if isinstance(desc, str) else " ".join(desc or [])
            key = "ia:" + d["identifier"]
            items[key] = {"t": title, "y": int(y) if y.isdigit() else None, "d": blurb(desc),
                          "m": round(vids[0][2] / 60), "r": "",
                          "img": "https://archive.org/services/img/" + urllib.parse.quote(d["identifier"]),
                          "src": "ia", "id": d["identifier"], "kind": kind,
                          "url": ia_url(d["identifier"], vids[0][0]), "mature": False}
            keys.append(key)
            if len(keys) >= most:
                break
        if len(keys) >= 6:
            shelves.append({"name": shelf, "src": "ia", "items": keys})
            print(f"{shelf}: {len(keys)}")
    for name, query, shelf in IA_DOC_SERIES:
        q = urllib.parse.urlencode([
            ("q", query), ("fl[]", "identifier"), ("fl[]", "title"), ("fl[]", "date"), ("fl[]", "description"),
            ("sort[]", "date asc"), ("rows", "1000"), ("output", "json")])
        try:
            docs = json.loads(fetch("https://archive.org/advancedsearch.php?" + q, 90))["response"]["docs"]
        except Exception as e:
            print(f"{name}: {e}", file=sys.stderr)
            continue
        with cf.ThreadPoolExecutor(12) as pool:
            found = list(pool.map(lambda d: (d, _safe(ia_videos, d["identifier"], 15 * 60)), docs))
        eps, seen = [], set()
        for d, vids in found:
            if not vids:
                continue
            label = re.sub(r"^\W*cc\s*\d+\W*", "", str(d.get("title") or ""), flags=re.I)
            label = tidy_episode(label, name) or f"Episode {len(eps) + 1}"
            date = str(d.get("date") or "")[:4]
            norm = re.sub(r"\W+", "", label.lower())
            if norm in seen:
                continue
            seen.add(norm)
            eps.append({"t": label + (f" ({date})" if date.isdigit() else ""),
                        "url": ia_url(d["identifier"], vids[0][0]), "m": round(vids[0][2] / 60)})
        if len(eps) < 3:
            continue
        key = "iatv:" + re.sub(r"\W+", "_", name.lower()).strip("_")
        first = next((d for d, v in found if v), docs[0])
        years = [int(str(d.get("date"))[:4]) for d in docs if str(d.get("date") or "")[:4].isdigit()]
        items[key] = {"t": name, "y": min(years) if years else None,
                      "d": "The PBS series that covered personal computers as they happened, from the first Macs "
                           "and IBM PCs to the early web, with the people who built them.",
                      "m": None, "r": "", "img": "https://archive.org/services/img/" + urllib.parse.quote(first["identifier"]),
                      "src": "ia", "id": key[5:], "kind": "series", "eps": eps[:700], "mature": False}
        shelves.append({"name": shelf, "src": "ia", "items": [key]})
        print(f"{name}: {len(eps)} episodes")


def _safe(fn, *args):
    try:
        return fn(*args)
    except Exception:
        return None


# ---------- YouTube and Vimeo (official channels) ----------

FULL = r"full[\s-]*(length\s+)?(movie|film)"
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015",
      "media": "http://search.yahoo.com/mrss/"}


def clean_title(t):
    t = re.sub(r"\s*[\(\[]\s*(official\s+)?(free\s+)?full[^\)\]]*[\)\]].*$", "", t, flags=re.I)
    t = re.split(r"\s+[|]\s+", t)[0]
    t = re.sub(r"\s*-\s*full (movie|film).*$", "", t, flags=re.I)
    return t.strip(" -|") or t


def parse_youtube(xml_text):
    root = ET.fromstring(xml_text)
    out = []
    for e in root.findall("a:entry", NS):
        vid = e.findtext("yt:videoId", "", NS)
        link = e.find("a:link", NS)
        if link is not None and "/shorts/" in (link.get("href") or ""):
            continue  # YouTube Shorts aren't shows
        out.append({"id": vid, "title": e.findtext("a:title", "", NS),
                    "desc": e.findtext("media:group/media:description", "", NS),
                    "published": e.findtext("a:published", "", NS),
                    "img": f"https://i.ytimg.com/vi/{vid}/hqdefault.jpg"})
    return out


def parse_vimeo(xml_text):
    root = ET.fromstring(xml_text)
    out = []
    for it in root.iter("item"):
        mc = it.find("media:content", NS)
        player = mc.find("media:player", NS).get("url") if mc is not None else ""
        m = re.search(r"/video/(\d+)(?:\?h=(\w+))?", player or "")
        if not m:
            continue
        thumb = mc.find("media:thumbnail", NS)
        pub = it.findtext("pubDate", "")
        try:
            pub = dt.datetime.strptime(pub[:16], "%a, %d %b %Y").date().isoformat()
        except ValueError:
            pub = ""
        out.append({"id": m.group(1) + (":" + m.group(2) if m.group(2) else ""),
                    "title": it.findtext("title", ""), "desc": it.findtext("description", ""),
                    "published": pub, "secs": int(mc.get("duration") or 0),
                    "img": thumb.get("url") if thumb is not None else ""})
    return out


def parse_rss(xml_text):
    """A video podcast, PeerTube, Castopod or Odysee channel feed: items with a video file."""
    root = ET.fromstring(xml_text)
    out = []
    for it in root.iter("item"):
        url = ""
        for enc in list(it.iter("enclosure")) + list(it.iter("{http://search.yahoo.com/mrss/}content")):
            u, typ = enc.get("url") or "", (enc.get("type") or "").lower()
            if typ.startswith("video/") or typ == "application/x-mpegurl" or re.search(r"\.(mp4|m3u8)(\?|$)", u, re.I):
                url = u
                break
        if not url.startswith("https://"):
            continue
        thumb = ""
        for t in it.iter():
            if t.tag.endswith("thumbnail") and t.get("url"):
                thumb = t.get("url")
                break
            if t.tag.endswith("}image") and t.get("href"):
                thumb = t.get("href")
                break
        secs = 0
        dur = it.findtext("{http://www.itunes.com/dtds/podcast-1.0.dtd}duration") or ""
        if re.fullmatch(r"[\d:]+", dur.strip()):
            secs = sum(int(p) * 60 ** i for i, p in enumerate(reversed(dur.strip().split(":"))))
        pub = it.findtext("pubDate", "")
        try:
            pub = dt.datetime.strptime(pub[5:16], "%d %b %Y").date().isoformat()
        except ValueError:
            pub = ""
        out.append({"id": url, "title": it.findtext("title", ""), "desc": it.findtext("description", ""),
                    "published": pub, "secs": secs, "img": thumb})
    return out


def read_seeds(path):
    seeds = []
    for line in open(path, encoding="utf-8"):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        # "\|" inside the title pattern is a literal regex "or", not a column break.
        parts = [p.strip().replace("\\|", "|") for p in re.split(r"(?<!\\)\|", line.rstrip("\n"))] + ["", "", "", ""]
        kind, ident, shelf, match, flags = parts[:5]
        seeds.append({"kind": kind.lower(), "id": ident, "shelf": shelf or ident,
                      "match": None if match == "*" else re.compile(match or FULL, re.I),
                      "mature": "mature" in flags.lower(), "kids": "kids" in flags.lower()})
    return seeds


def feed_url(seed):
    k, i = seed["kind"], seed["id"]
    if k == "youtube-channel":
        return "https://www.youtube.com/feeds/videos.xml?channel_id=" + i
    if k == "youtube-playlist":
        return "https://www.youtube.com/feeds/videos.xml?playlist_id=" + i
    if k == "vimeo-channel":
        return f"https://vimeo.com/channels/{i}/videos/rss"
    if k == "rss":
        return i
    if k == "odysee":  # a creator's channel, e.g. @DistroTube:2
        return "https://odysee.com/$/rss/" + urllib.parse.quote(i if i.startswith("@") else "@" + i, safe="@:")
    raise ValueError("unknown kind " + k)


def still_there(key):
    src, vid = key.split(":", 1)
    if src == "rss":
        return True  # the feed itself lists what's current
    if src == "yt":
        url = "https://www.youtube.com/oembed?format=json&url=" + urllib.parse.quote(
            "https://www.youtube.com/watch?v=" + vid)
    else:
        url = "https://vimeo.com/api/oembed.json?url=" + urllib.parse.quote(
            "https://vimeo.com/" + vid.replace(":", "/"))
    try:
        fetch(url, 20)
        return True
    except urllib.error.HTTPError as e:
        return e.code in (401, 403)  # embedding off, but it still plays in the YouTube app
    except Exception:
        return True  # network trouble: keep it, check again next run


def feeds(items, shelves, state_path, seeds_path, keep_per_shelf=120):
    try:
        state = json.load(open(state_path, encoding="utf-8"))
    except (OSError, ValueError):
        state = {}
    today = dt.date.today().isoformat()
    seeds = read_seeds(seeds_path)
    for seed in seeds:
        try:
            text = fetch(feed_url(seed))
            entries = (parse_vimeo(text) if seed["kind"].startswith("vimeo") else
                       parse_rss(text) if seed["kind"] in ("rss", "odysee") else parse_youtube(text))
        except Exception as e:
            print(f"feed {seed['shelf']} {seed['id']}: {e}", file=sys.stderr)
            continue
        src = ("vimeo" if seed["kind"].startswith("vimeo") else
               "rss" if seed["kind"] in ("rss", "odysee") else "yt")
        for en in entries:
            if not en["id"] or (seed["match"] and not seed["match"].search(en["title"])):
                continue
            key = src + ":" + en["id"]
            old = state.get(key, {})
            state[key] = {"t": clean_title(html.unescape(en["title"])), "d": blurb(en["desc"]),
                          "img": en["img"], "shelf": seed["shelf"], "mature": seed["mature"], "kids": seed["kids"],
                          "m": round(en.get("secs", 0) / 60) or None,
                          "pub": en["published"][:10], "seen": old.get("seen", today)}
    with cf.ThreadPoolExecutor(8) as pool:
        alive = dict(zip(state, pool.map(still_there, list(state))))
    state = {k: v for k, v in state.items() if alive.get(k)}
    json.dump(state, open(state_path, "w", encoding="utf-8"), indent=1, sort_keys=True,
              ensure_ascii=False)
    by_shelf = {}
    for key, v in sorted(state.items(), key=lambda kv: kv[1]["pub"], reverse=True):
        src, vid = key.split(":", 1)
        # Kids profiles only see rated titles, so a channel made for children is rated TV-Y.
        items[key] = {"t": v["t"], "y": None, "d": v["d"], "m": v.get("m"), "r": "TV-Y" if v.get("kids") else "",
                      "img": v["img"], "src": src, "id": vid, "kind": "movie",
                      "mature": v["mature"]}
        if src == "rss":
            items[key]["url"] = vid  # plays inside HedrickTV
        by_shelf.setdefault(v["shelf"], []).append(key)
    for shelf in dict.fromkeys(s["shelf"] for s in seeds):
        if by_shelf.get(shelf):
            src = items[by_shelf[shelf][0]]["src"]
            shelves.append({"name": shelf, "src": src, "items": by_shelf[shelf][:keep_per_shelf]})
    print(f"youtube/vimeo: {len(state)} videos")


def main():
    out, yt_state, yt_seeds = sys.argv[1:4]
    tv_list = sys.argv[4] if len(sys.argv) > 4 else "sources/ondemand_tv.txt"
    items, shelves = {}, []
    tubi(items, shelves)
    archive(items, shelves)
    classic_tv(items, shelves, tv_list)
    ia_docs(items, shelves)
    feeds(items, shelves, yt_state, yt_seeds)
    # Rows that play inside HedrickTV first, then YouTube rows (Workouts, then Zen, first among them),
    # then Tubi rows: those open another app, so the apps list them last. Otherwise the order is kept.
    rank = {"yt": 1, "tubi": 2}
    first = ("Workouts", "Zen")
    shelves.sort(key=lambda s: (rank.get(s["src"], 0),
                                next((i for i, p in enumerate(first) if s["name"].startswith(p)), len(first))))
    if len(items) < 50:
        sys.exit(f"only {len(items)} titles; keeping the old list")
    doc = {"updated": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%MZ"),
           "shelves": shelves, "items": items}
    with open(out, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(items)} titles on {len(shelves)} shelves -> {out}")


if __name__ == "__main__":
    main()
