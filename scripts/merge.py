"""Merge extra free FAST playlists into the iptv-org based list, with the same legitimacy filters."""
import re, sys, collections, importlib.util, urllib.parse as up
spec = importlib.util.spec_from_file_location("b", __import__("os").path.join(__import__("os").path.dirname(__file__), "filters.py")); F = importlib.util.module_from_spec(spec); spec.loader.exec_module(F)
base, out = sys.argv[1], sys.argv[2]; extras = sys.argv[3:]  # each "path:Source name[:US-only]"

def parse(path):
    items, cur = [], None
    for line in open(path, encoding="utf-8", errors="replace"):
        line = line.strip()
        if line.startswith("#EXTINF"):
            attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', line.split(",", 1)[0] if '",' not in line else line[:line.rfind('",') + 1]))
            name = line[line.rfind('",') + 2:] if '",' in line else line.split(",", 1)[-1]
            cur = (attrs, name.strip())
        elif line and not line.startswith("#") and cur:
            items.append((cur[0], cur[1], line)); cur = None
    return items

MAP = [("business", "Business & Markets"), ("local tv station", "Local News"), ("local news", "News"), ("news", "News"), ("weather", "Weather"),
  ("sport", "Sports"), ("wrestling", "Sports"), ("bowling", "Sports"), ("basketball", "Sports"), ("card games", "Sports"),
  ("motor", "Cars"), ("auto", "Cars"), ("movie", "Movies"), ("western", "Classic TV"), ("classic", "Classic TV"),
  ("comedy", "Comedy"), ("kid", "Kids"), ("children", "Kids"), ("anim", "Kids"), ("music", "Music"),
  ("crime", "TV Shows"), ("drama", "TV Shows"), ("sci-fi", "TV Shows"), ("reality", "TV Shows"), ("game show", "TV Shows"),
  ("daytime", "TV Shows"), ("romance", "TV Shows"), ("paranormal", "TV Shows"), ("anime", "Kids"),
  ("food", "Food & Home"), ("cooking", "Food & Home"), ("home", "Food & Home"), ("lifestyle", "Food & Home"),
  ("nature", "Documentary"), ("history", "Documentary"), ("science", "Documentary"), ("animals", "Documentary"),
  ("documentary", "Documentary"), ("educational", "Learning"), ("ambiance", "Relax"), ("holiday", "Holiday"),
  ("greetings", "Holiday"), ("entertainment", "Entertainment"), ("tv &", "Entertainment")]
SKIP_GROUPS = re.compile(r"latino|español|espanol|shopping|auction|faith", re.I)

# Extra rules for hand-collected sources (like the Stream USA bouquet), whose links come from anywhere:
# only known free-TV distributors and broadcaster hosts are accepted.
BQ_HOSTS = ["cloudfront.net", "amagi.tv", "sofast.tv", "bozztv.com", "telvue.com", "frequency.stream", "wowza.com",
  "akamaized.net", "wurl.tv", "wurl.com", "30a-tv.com", "turner.com", "streamhoster.com", "cablecast.tv", "nbcuni.com",
  "pluto.tv", "uplynk.com", "streamlock.net", "tripsmarter.com", "swagit.com", "jmp2.uk", "g-mana.live", "google.com",
  "bloomberg.com", "getpublica.com", "pbskids.org", "pbs.org", "streamguys1.com", "ct-n.com", "dc.gov", "stingray.com",
  "sinclairstoryline.com", "wns.live", "cbsivideo.com", "cbsnews.com", "fuelmedia.io", "amazonaws.com", "tubi.video",
  # sources/vibes_extra.m3u: FashionTV (aniview.com, evrideo.tv), Free Live Sports, DanceTV (worldcast.tv),
  # Deluxe Music (3qsdn.com), Number 1 (mediatriple.net), Peer TV South Tyrol (peer.biz)
  "aniview.com", "evrideo.tv", "freelivesports.b-cdn.net", "worldcast.tv", "3qsdn.com", "mediatriple.net", "peer.biz"]
BQ_SKIP = re.compile(r"HSN|QVC|Jewelry|Shop|Daystar|TBN|Hope Channel|ABN |Alkarma|Almagd|Jewish|Bible|Gospel|Catholic|EWTN|3ABN|"
  r"Español|Espanol|Telemundo|Estrella|Univision|Latino|Éxitos|Historia|Canela|AMC\+|BBC America|Bravo|^Pop|Oxygen|Showtim|"
  r"Comedy Central|Disney|Nickelodeon|Game Show Network|GSN|Toonami|Persian|Farsi|Arabic|GOD TV|God.s Learning|Osteen|Elevation Church|It Is Written|Aliento|TeVé|Better Life TV|Cruz TV", re.I)
BQ_GROUPS = {"overige": "Entertainment", "overige hoofdzenders": "Entertainment", "lokale/regionale omroepen": "Local & Community",
  "nieuws, regionaal": "Local News", "overige landelijke nieuwszenders": "News", "sport": "Sports", "hoofdzenders PBS": "PBS",
  "hoofdzenders NBC": "News", "nieuwsfeeds": "News", "documentaires": "Documentary", "30A.tv": "30A TV",
  "ABC nationaal": "News", "CBS nationaal": "News", "hoofdzenders CW": "Classic TV", "CNBC nationaal": "Business & Markets"}

def bq_ok(name, url):
    h = (up.urlparse(url).hostname or "").lower()
    return any(h == d or h.endswith("." + d) for d in BQ_HOSTS) and not BQ_SKIP.search(name)

def norm(n): return re.sub(r"[^a-z0-9]", "", re.sub(r"\[.*?\]|\(.*?\)|Ⓖ|Ⓨ", "", n.lower()))

# ---- iptv-org API enrichment (set IPTV_API to the folder with its JSON files) ----
import os, json
API = os.environ.get("IPTV_API")
api_url, api_name, api_chan, api_logo, api_blocked = {}, {}, {}, {}, set()
if API and os.path.exists(os.path.join(API, "channels.json")):
    api_chan = {c["id"]: c for c in json.load(open(os.path.join(API, "channels.json")))}
    for st in json.load(open(os.path.join(API, "streams.json"))):
        if st.get("channel"): api_url[st["url"]] = st["channel"]
    for c in api_chan.values():
        if c.get("country") == "US":
            for nm in [c["name"]] + list(c.get("alt_names") or []):
                api_name.setdefault(re.sub(r"[^a-z0-9]", "", nm.lower()), c["id"])
    api_blocked = {b["channel"] for b in json.load(open(os.path.join(API, "blocklist.json")))}
    def _rank(l): return (l.get("format") in ("PNG", "JPEG"), bool(l.get("in_use", True)), l.get("feed") is None, l.get("width") or 0)
    best = {}
    for l in json.load(open(os.path.join(API, "logos.json"))):
        if l.get("format") in ("SVG", "AVIF"): continue
        if l["channel"] not in best or _rank(l) > _rank(best[l["channel"]]): best[l["channel"]] = l
    api_logo = {k: v["url"] for k, v in best.items()}
CAT_GROUPS = [("business","Business & Markets"),("news","News"),("weather","Weather"),("sports","Sports"),("movies","Movies"),
  ("series","TV Shows"),("comedy","Comedy"),("classic","Classic TV"),("documentary","Documentary"),("kids","Kids"),
  ("animation","Kids"),("family","Family"),("cooking","Food & Home"),("lifestyle","Food & Home"),("travel","Travel & Outdoors"),
  ("outdoor","Travel & Outdoors"),("auto","Cars"),("music","Music"),("science","Documentary"),("education","Learning")]
enrich = collections.Counter()

def api_match(name, url):
    cid = api_url.get(url) or api_name.get(re.sub(r"[^a-z0-9]", "", re.sub(r"\(.*?\)|\[.*?\]", "", name.lower())))
    return api_chan.get(cid) if cid else None

def enrich_row(grp, n, u, attrs, free_feed=False):
    """Returns the row improved with iptv-org data, or None if iptv-org flags the channel."""
    c = api_match(n, u)
    if not c: return grp, n, u, attrs
    if c["id"] in api_blocked or c.get("closed") or c.get("is_nsfw"):
        enrich["dropped (iptv-org blocklist/closed)"] += 1; return None
    if F.PAID.match(c["name"]) and not free_feed:
        enrich["dropped (paid network by iptv-org name)"] += 1; return None
    attrs = dict(attrs)
    if not attrs.get("tvg-id"): attrs["tvg-id"] = c["id"]; enrich["ids added"] += 1
    if not attrs.get("tvg-logo") and c["id"] in api_logo: attrs["tvg-logo"] = api_logo[c["id"]]; enrich["logos added"] += 1
    if grp in ("Entertainment", "General"):
        cats = set(c.get("categories") or [])
        g2 = next((v for k, v in CAT_GROUPS if k in cats), None)
        if g2: grp = g2; enrich["recategorized"] += 1
    return grp, n, u, attrs

base_items = parse(base)
seen = {norm(n) for _, n, _ in base_items}
seen_urls = {u for _, _, u in base_items}
rows = []
for a, n, u in base_items:
    if not a.get("tvg-logo") and a.get("tvg-id") in api_logo:
        a = dict(a); a["tvg-logo"] = api_logo[a["tvg-id"]]; enrich["logos added"] += 1
    rows.append((a.get("group-title", "General"), n, u, a))
stats = collections.Counter()
for spec_ in extras:
    path, src, *flag = spec_.split(":")
    for a, n, u in parse(path):
        g = a.get("group-title", "")
        mode = flag[0] if flag else ""
        if mode == "US" and a.get("tvg-country") != "US": continue
        if mode == "US": g = ""
        if mode == "YT":
            # YouTube live streams, opened in the YouTube app on the Roku. Kept as they are.
            if u in seen_urls or not u.startswith("youtube:"): stats[src + " duplicate"] += 1; continue
            seen_urls.add(u)
            rows.append((g or "Cams: USA", n.strip(), u, {"tvg-logo": a.get("tvg-logo", "")}))
            stats[src + " added"] += 1
            continue
        if mode == "BQ":
            if not bq_ok(n, u): stats[src + " not allowed"] += 1; continue
            # CNBC's own free feed made for Samsung TV Plus UK (official distributor, not a restream).
            free_feed = False
            if n.strip() == "CNBC" and "amagi.tv" in u:
                n = "CNBC"; free_feed = True
            elif F.PAID.match(n.strip()) or re.match(r"(CNN|MSNBC|Fox News|HLN|ESPN)", n):
                stats[src + " paid network"] += 1; continue
            k = norm(n)
            if not k or k in seen: stats[src + " duplicate"] += 1; continue
            if u in seen_urls: stats[src + " duplicate"] += 1; continue
            seen.add(k); seen_urls.add(u)
            r = enrich_row(BQ_GROUPS.get(g, "Entertainment"), n.strip(), u, {"tvg-logo": a.get("tvg-logo", "")}, free_feed)
            if r is None: continue
            rows.append(r)
            stats[src + " added"] += 1
            continue
        if mode == "FL" and BQ_SKIP.search(n): stats[src + " skipped group"] += 1; continue
        if SKIP_GROUPS.search(g) or re.search(r"noticias|telediario|novelas|en español|latino|\bcine\b|teve|televisa|univision|telemundo", n, re.I): stats[src + " skipped group"] += 1; continue
        if F.PAID.match(n.strip(" ⒼⓎ")): stats[src + " paid network"] += 1; continue
        if not u.startswith("https://") or F.bad_host(u) or "youtube.com" in u or "token=" in u.lower():
            stats[src + " bad link"] += 1; continue
        k = norm(n)
        if not k or k in seen or u in seen_urls: stats[src + " duplicate"] += 1; continue
        seen.add(k); seen_urls.add(u)
        gl = g.lower()
        grp = next((v for kk, v in MAP if kk in gl), "Entertainment" if g else "General")
        r = enrich_row(grp, n, u, {"tvg-id": a.get("tvg-id", ""), "tvg-logo": a.get("tvg-logo", "")})
        if r is None: continue
        rows.append(r)
        stats[src + " added"] += 1
order = ["Business & Markets", "News", "Local News", "Weather", "Sports", "Movies", "TV Shows", "Comedy", "Classic TV", "Documentary",
  "Kids", "Family", "Food & Home", "Travel & Outdoors", "Cars", "Music", "Learning", "PBS", "Entertainment", "30A TV", "Holiday", "Relax", "General", "Local & Community"]
def key(r):
    g = r[0]
    if g.startswith("Cams:"):
        return (len(order) + 2, "" if g == "Cams: USA" else g, r[1].lower())
    return (order.index(g) if g in order else (len(order) + 1 if g.startswith("Local") else len(order)), g, r[1].lower())
rows.sort(key=key)
def roku_logo(row):
    """Roku can't show SVG logos: swap in iptv-org's PNG/JPEG if there is one, else none."""
    g, n, u, a = row
    lg = a.get("tvg-logo", "")
    if re.search(r"\.svg(\?|$)|format=svg", lg, re.I):
        a = dict(a); a["tvg-logo"] = api_logo.get(a.get("tvg-id", ""), ""); enrich["svg logos replaced"] += 1
    return g, n, u, a
rows = [roku_logo(r) for r in rows]
with open(out, "w") as fh:
    fh.write("#EXTM3U\n")
    for g, n, u, a in rows:
        fh.write(f'#EXTINF:-1 tvg-id="{a.get("tvg-id","")}" tvg-logo="{a.get("tvg-logo","")}" group-title="{g}",{n}\n{u}\n')
print(len(rows), dict(stats))
print(collections.Counter(r[0] for r in rows if not r[0].startswith("Local")))

print("iptv-org enrichment:", dict(enrich))
