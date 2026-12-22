"""Build a small "World News" list: English-language news channels of broadcasters outside the US.

usage: world_news.py iptv-org-api-dir out.m3u
Picks channels by name from iptv-org's database, takes the English feed, and keeps the best stream
that comes from the broadcaster's own servers or a known free-TV distributor (never a re-streaming
site). Left out on purpose: RT and Press TV (state propaganda outlets). CGTN is Chinese state TV;
it is in because it is a normal English news channel on free apps, and can be dropped by deleting
its line in WANT.
"""
import json, re, sys
sys.path.insert(0, __file__.rsplit("/", 1)[0])
import filters as F

D, OUT = sys.argv[1], sys.argv[2]
chans = {c["id"]: c for c in json.load(open(f"{D}/channels.json"))}
feeds = {(f["channel"], f["id"]): f for f in json.load(open(f"{D}/feeds.json"))}
streams = json.load(open(f"{D}/streams.json"))
blocked = {b["channel"] for b in json.load(open(f"{D}/blocklist.json"))}

# iptv-org channel id -> name shown in the app
WANT = {
    "NHKWorldJapan.jp": "NHK World-Japan", "France24.fr": "France 24 English", "DW.de": "DW English",
    "AfricanewsEnglish.fr": "Africanews", "i24NEWSEnglishWorld.il": "i24NEWS English", "TRTWorld.tr": "TRT World",
    "CNA.sg": "CNA (Singapore)", "WION.in": "WION", "ArirangTV.kr": "Arirang TV", "CGTN.cn": "CGTN",
}
# Hosts of the broadcasters themselves or of free-TV services that carry them.
OFFICIAL = ["nhkworld.jp", "france24.com", "pbs.org", "dwamdstream", "amagi.tv", "trt.com.tr", "cgtn.com", "cctvplus.com",
            "cdn-euronews.akamaized.net", "hlspackager.akamaized.net", "immergo.tv", "amdlive-ch", "klowdtv.com",
            "cloudfront.net", "wion-klowdtv"]
QRANK = {"2160p": 1, "1080p": 6, "720p": 5, "576p": 3, "540p": 3, "480p": 2, "360p": 1}

def host_ok(url):
    return any(o in url for o in OFFICIAL)

best = {}
for s in streams:
    cid = s.get("channel")
    if cid not in WANT or cid in blocked: continue
    c = chans.get(cid) or {}
    if c.get("closed") or c.get("is_nsfw"): continue
    url = s["url"]
    if not url.startswith("https://") or F.bad_host(url) or not host_ok(url): continue
    if s.get("user_agent") or s.get("referrer"): continue
    f = feeds.get((cid, s.get("feed"))) or {}
    langs = f.get("languages") or []
    if "eng" not in langs: continue
    # Prefer the broadcaster's own server, then the sharpest picture.
    rank = QRANK.get(s.get("quality") or "", 0) + (3 if any(k in url for k in ("nhkworld.jp", "france24.com", "trt.com.tr", "cgtn.com")) else 0)
    if cid not in best or rank > best[cid][0]:
        best[cid] = (rank, url, c, s)

logos = {}   # channel id -> logo for the channel itself (not another station's feed): PNG/JPEG only, Roku can't show SVG
try:
    for l in json.load(open(f"{D}/logos.json")):
        cid, fmt = l.get("channel"), (l.get("format") or "").upper()
        if cid in WANT and l.get("feed") is None and fmt in ("PNG", "JPEG") and l.get("width", 0) >= 200:
            if cid not in logos or l["width"] > logos[cid][0]: logos[cid] = (l["width"], l["url"])
except FileNotFoundError:
    pass

with open(OUT, "w", encoding="utf-8") as fh:
    fh.write("#EXTM3U\n")
    for cid, name in WANT.items():
        if cid in best:
            fh.write(f'#EXTINF:-1 tvg-id="{cid}" tvg-logo="{logos.get(cid, (0, ""))[1]}" group-title="World News",{name}\n{best[cid][1]}\n')
print("world news:", len(best), "of", len(WANT), "channels found:", sorted(WANT[c] for c in best))
