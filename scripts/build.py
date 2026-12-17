"""Build a curated, legit-only US free channel playlist from iptv-org API data."""
import json, re, sys, collections, ipaddress, urllib.parse as up

D = sys.argv[1]; OUT = sys.argv[2]
streams = json.load(open(f"{D}/streams.json"))
chans = {c["id"]: c for c in json.load(open(f"{D}/channels.json"))}
feeds = {(f["channel"], f["id"]): f for f in json.load(open(f"{D}/feeds.json"))}
cities = {x["code"]: x for x in json.load(open(f"{D}/cities.json"))}
subs = {}
try:
    subs = {x["code"]: x["name"] for x in json.load(open(f"{D}/subdivisions.json"))}
except FileNotFoundError: pass
blocked = {b["channel"] for b in json.load(open(f"{D}/blocklist.json"))}

# Hosts that restream other broadcasters' channels or are otherwise not the rights holder.
BAD_HOSTS = ["aynaott.com","aynascope.net","smartplaytv.in","tvzamora.com","iptvperu.tv","freem3u.xyz",
  "tvnow247.today","botflix.tv","whiplash.cc","cclouds.in","ddns.net",".com.br","onnethn.com","giatvcdn.com",
  "omxx.net","edgenextcdn.net","skygo.mn","warnermediacdn.com","nowtelly.com","cammonitorplus.net"]
# Paid cable/premium networks: any free stream of these is very likely unauthorized, so skip them by name.
PAID = re.compile(r"^(CNN|CNN International.*|CNBC.*|MSNBC|Fox News( Channel)?|Fox Business( Network)?|ESPN( ?\d| News|U)?|ESPN Deportes|"
  r"TBS.*|TNT.*|TCM.*|truTV.*|Cartoon Network.*|HBO.*|Cinemax.*|Showtime.*|Starz.*|AMC|FX|FXX|USA Network|Bravo|E!|"
  r"Disney( Channel| Junior| XD)?|Nickelodeon|Nick Jr\.?|Discovery( Channel)?|TLC|HGTV|Food Network|History|A&E|Lifetime|"
  r"NFL Network|NBA TV|NHL Network|Golf Channel|Fox Sports.*|FS1|FS2|Big Ten Network|SEC Network|ACC Network)$", re.I)
SKIP_CATS = {"shop","religious","legislative"}
GROUPS = [("business","Business & Markets"),("news","News"),("weather","Weather"),("sports","Sports"),
  ("movies","Movies"),("series","TV Shows"),("comedy","Comedy"),("classic","Classic TV"),("documentary","Documentary"),
  ("kids","Kids"),("animation","Kids"),("family","Family"),("cooking","Food & Home"),("lifestyle","Food & Home"),
  ("travel","Travel & Outdoors"),("outdoor","Travel & Outdoors"),("auto","Cars"),("music","Music"),("science","Documentary"),
  ("education","Learning"),("culture","Learning"),("entertainment","Entertainment"),("general","General"),("relax","Relax")]
QRANK = {"2160p":1,"1080p":6,"720p":5,"576p":3,"540p":3,"480p":2,"360p":1}
GOOD = ["jmp2.uk","amagi.tv","wurl.tv","wurl.com","cbsnews.com","pbs.org","bloomberg.com","nbcuni.com","tubi.video",
  "roku.com","uplynk.com","akamaized.net","cloudfront.net","klowdtv.com","frequency.stream","getpublica.com"]

def bad_host(url):
    h = (up.urlparse(url).hostname or "").lower()
    try: ipaddress.ip_address(h); return True
    except ValueError: pass
    return any(h.endswith(b) or b in h for b in BAD_HOSTS)

def group(cats):
    for k, g in GROUPS:
        if k in cats: return g
    return "General"

best = {}
stats = collections.Counter()
for s in streams:
    cid = s.get("channel"); c = chans.get(cid)
    if not c or c.get("country") != "US": continue
    stats["us"] += 1
    cats = set(c.get("categories") or [])
    if cid in blocked or c.get("is_nsfw") or c.get("closed"): stats["blocked/closed"] += 1; continue
    if cats & SKIP_CATS: stats["skipped category"] += 1; continue
    if PAID.match(c["name"]) or PAID.match(s.get("title") or ""): stats["paid network"] += 1; continue
    if bad_host(s["url"]): stats["restream host"] += 1; continue
    if not s["url"].startswith("https://"): stats["not https"] += 1; continue
    if s.get("user_agent") or s.get("referrer"): stats["needs headers"] += 1; continue
    f = feeds.get((cid, s.get("feed"))) or {}
    langs = f.get("languages") or []
    if langs and "eng" not in langs: stats["non-English"] += 1; continue
    key = (cid, s.get("feed") or "")
    h = (up.urlparse(s["url"]).hostname or "")
    score = (QRANK.get(s.get("quality"), 2), any(h.endswith(g) for g in GOOD), "Not 24/7" not in (s.get("labels") or []))
    if key not in best or score > best[key][0]:
        best[key] = (score, s, c, f)

order = {g: i for i, (_, g) in enumerate(GROUPS)}
rows = []
for (cid, fid), (score, s, c, f) in best.items():
    g = group(set(c.get("categories") or []))
    areas = [a for a in (f.get("broadcast_area") or [])]
    st = set()
    for a in areas:
        t, _, code = a.partition("/")
        if t == "ct" and code in cities and cities[code]["country"] == "US": st.add(cities[code]["subdivision"])
        elif t == "s" and code.startswith("US-"): st.add(code)
        else: st = None; break
    if st and len(st) == 1 and g in ("General", "News", "Weather", "Sports", "Entertainment", "Learning"):
        code = st.pop(); g = "Local: " + subs.get(code, code)
    name = c["name"] + ("" if not fid or f.get("is_main", True) else f" ({f.get('name', fid)})")
    labels = s.get("labels") or []
    if "Not 24/7" in labels: name += " [part-time]"
    rows.append((order.get(g, 50 if g.startswith("Local") else 99), g, name.lower(), name, cid, s["url"], s.get("quality") or ""))
rows.sort()
# Best logo per channel from the iptv-org API: Roku can't draw SVG/AVIF, so prefer PNG/JPEG,
# logos in use, the channel-wide (not feed) logo, then the widest.
logos = {}
try:
    def rank(l):
        return (l.get("format") in ("PNG", "JPEG"), bool(l.get("in_use", True)), l.get("feed") is None, l.get("width") or 0)
    for l in json.load(open(f"{D}/logos.json")):
        if l.get("format") in ("SVG", "AVIF"): continue
        cur = logos.get(l["channel"])
        if cur is None or rank(l) > rank(cur): logos[l["channel"]] = l
    logos = {k: v["url"] for k, v in logos.items()}
except FileNotFoundError:
    pass
with open(OUT, "w") as fh:
    fh.write("#EXTM3U\n")
    for _, g, _, name, cid, url, q in rows:
        lg = logos.get(cid, "")
        fh.write(f'#EXTINF:-1 tvg-id="{cid}" tvg-logo="{lg}" group-title="{g}",{name}\n{url}\n')
print("kept", len(rows), dict(stats))
print(collections.Counter(r[1] for r in rows))
