"""Turn famelack-data (https://github.com/famelack/famelack-data, MIT) into playlists for merge.py.

usage: famelack.py <famelack-data folder> <out folder> [official-channels.txt]
Writes:
  famelack_tv.m3u     US TV with a direct stream (English or no speech); merge.py checks it like other lists (":FL" mode)
  famelack_tv_yt.m3u  US TV that only streams on YouTube, as "youtube:ID" (opened in the Roku YouTube app).
                      Only streams posted by a channel named in official-channels.txt are kept (checked with
                      YouTube's oEmbed); without that file none are kept.
  famelack_cams.m3u   US live webcams on YouTube, grouped "Cams: <kind>"
Religious, legislative and shopping channels, paid networks and non-English channels are left out here.
"""
import concurrent.futures, glob, json, os, re, sys, urllib.request
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import filters as F

src, out = sys.argv[1], sys.argv[2]
official = set()
if len(sys.argv) > 3:
    for line in open(sys.argv[3], encoding="utf-8"):
        line = line.strip()
        if line and not line.startswith("#"): official.add(line.lower())

def channel_of(vid):
    """Name of the YouTube channel that posted this video, or None."""
    try:
        url = "https://www.youtube.com/oembed?format=json&url=https://www.youtube.com/watch?v=" + vid
        with urllib.request.urlopen(url, timeout=15) as r:
            return (json.load(r).get("author_name") or "").strip()
    except Exception:
        return None
os.makedirs(out, exist_ok=True)

def load(p):
    with open(p, encoding="utf-8") as fh: return json.load(fh)

def categories(kind):
    cats = {}
    for f in sorted(glob.glob(os.path.join(src, kind, "categories", "*.json"))):
        c = os.path.basename(f)[:-5]
        if c in ("all", "top-news"): continue
        for e in load(f):
            if e.get("country") == "us": cats.setdefault(e["nanoid"], []).append(c)
    return cats

# famelack TV category -> a word merge.py's group map understands (see MAP in merge.py)
TV_GROUP = {"news": "news", "business": "business", "weather": "weather", "sports": "sport", "kids": "kid",
  "animation": "kid", "movies": "movie", "series": "drama", "comedy": "comedy", "music": "music", "cooking": "cooking",
  "lifestyle": "lifestyle", "documentary": "documentary", "science": "science", "education": "educational",
  "classic": "classic", "auto": "auto", "relax": "ambiance", "entertainment": "entertainment", "family": "entertainment",
  "outdoor": "entertainment", "travel": "entertainment", "culture": "entertainment", "show": "entertainment",
  "public": "", "general": "", "interactive": "entertainment"}
# Same groups, spelled as HedrickTV shows them, for the YouTube-only file (merge.py keeps those groups as they are).
YT_GROUP = {"news": "News", "business": "Business & Markets", "weather": "Weather", "sports": "Sports", "kids": "Kids",
  "animation": "Kids", "movies": "Movies", "series": "TV Shows", "comedy": "Comedy", "music": "Music",
  "cooking": "Food & Home", "lifestyle": "Food & Home", "documentary": "Documentary", "science": "Documentary",
  "education": "Learning", "classic": "Classic TV", "auto": "Cars", "relax": "Relax"}
SKIP_CATS = {"religious", "legislative", "shop"}
SKIP_NAMES = re.compile(r"HSN|QVC|Jewelry|Shop|Daystar|TBN|Hope Channel|3ABN|EWTN|Catholic|Gospel|Bible|Church|Ministr|"
  r"Jewish|Christian|Osteen|GOD TV|Faith|In Touch|Español|Espanol|Telemundo|Univision|Estrella|Latino|"
  r"RTR|Planeta|Coreano|AVAZ", re.I)
LOCAL = re.compile(r"^[KW][A-Z]{2,3}(-DT\d|-TV|-CD)?\b")
YT_ID = re.compile(r"(?:embed/|v=|youtu\.be/)([A-Za-z0-9_-]{11})")

def esc(s): return s.replace('"', "'").replace(",", " ").strip()

tv_cats = categories("tv")
tv, yt, stats = [], [], {"tv": 0, "tv youtube": 0, "skipped": 0}
for e in load(os.path.join(src, "tv", "countries", "us.json")):
    name = (e.get("name") or "").strip()
    langs = e.get("languages") or []
    cats = tv_cats.get(e["nanoid"], [])
    if not name or (langs and not ({"eng", "zxx"} & set(langs))) or SKIP_CATS & set(cats) \
            or SKIP_NAMES.search(name) or F.PAID.match(name):
        stats["skipped"] += 1; continue
    cat = next((c for c in cats if c in TV_GROUP), "general")
    s = e.get("sources") or {}
    streams = [u for u in s.get("streams") or [] if u.startswith("https://")]
    if streams:
        # No useful category: let merge.py's keyword map guess from the name (local stations go to News).
        group = TV_GROUP[cat]
        if not group: group = "local news" if LOCAL.match(name) else esc(name)
        tv.append('#EXTINF:-1 group-title="%s",%s\n%s' % (group, esc(name), streams[0])); stats["tv"] += 1
    elif s.get("youtube"):
        m = YT_ID.search(s["youtube"][0])
        if not m: continue
        vid = m.group(1)
        yt.append((vid, '#EXTINF:-1 tvg-logo="https://i.ytimg.com/vi/%s/hqdefault.jpg" group-title="%s",%s\nyoutube:%s'
                  % (vid, YT_GROUP.get(cat, "Entertainment"), esc(name), vid), name))

# Keep YouTube-only TV only when the uploader is an official channel (fan uploads of shows are left out).
with concurrent.futures.ThreadPoolExecutor(16) as ex:
    owners = list(ex.map(channel_of, [v for v, _, _ in yt])) if official else [None] * len(yt)
kept = []
for (vid, row, name), owner in zip(yt, owners):
    ok = owner is not None and owner.lower() in official
    print("youtube %s: %s (channel: %s)" % ("kept" if ok else "dropped", name, owner))
    if ok: kept.append(row)
stats["tv youtube"] = "%d of %d" % (len(kept), len(yt))
yt = kept

# Webcams: pick the most telling kind for each cam.
CAM_ORDER = [("beach", "Beaches"), ("ski", "Ski & Mountains"), ("volcano", "Volcanoes"), ("space", "Space"),
  ("underwater", "Underwater"), ("animals", "Animals"), ("airport", "Airports"), ("train", "Trains"),
  ("harbor", "Harbors & Rivers"), ("river", "Harbors & Rivers"), ("lake", "Lakes"), ("mountain", "Ski & Mountains"),
  ("traffic", "Traffic"), ("construction", "Construction"), ("landmark", "Cities & Landmarks"), ("city", "Cities & Landmarks"),
  ("park", "Parks & Nature"), ("nature", "Parks & Nature"), ("weather", "Weather"), ("sports", "Sports")]
cam_cats = categories("webcams")
cams = []
for e in load(os.path.join(src, "webcams", "countries", "us.json")):
    links = (e.get("sources") or {}).get("youtube") or []
    m = YT_ID.search(links[0]) if links else None
    if not m: continue
    cats = set(cam_cats.get(e["nanoid"], []))
    group = next((label for c, label in CAM_ORDER if c in cats), "More")
    vid = m.group(1)
    cams.append('#EXTINF:-1 tvg-logo="https://i.ytimg.com/vi/%s/hqdefault.jpg" group-title="Cams: %s",%s\nyoutube:%s'
                % (vid, group, esc(e.get("name") or "Live cam"), vid))
stats["cams"] = len(cams)

for fn, rows in (("famelack_tv.m3u", tv), ("famelack_tv_yt.m3u", yt), ("famelack_cams.m3u", cams)):
    with open(os.path.join(out, fn), "w", encoding="utf-8") as fh:
        fh.write("#EXTM3U\n" + "\n".join(rows) + "\n")
print("famelack:", stats)
