"""Download Xumo Play's free program guide and save it as an XMLTV file.

usage: xumo_epg.py out.xml
Same source iptv-org/epg uses for xumo.tv. Channel ids are written as "XUMO_<channel number>",
which guide.py matches to stream links carrying "xumo_channelId=<number>" or tvg-id="XUMO_<number>".
Also writes each channel's name, so channels from other lists can match by name.
"""
import json, sys, time, urllib.request
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape, quoteattr

API = "https://valencia-app-mds.xumo.com/v2"
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"}

def get(path):
    for attempt in range(3):
        try:
            with urllib.request.urlopen(urllib.request.Request(API + path, headers=UA), timeout=30) as r:
                body = r.read()
                return json.loads(body) if body.strip() else None
        except Exception as e:
            err = e
            time.sleep(2 + attempt * 3)
    print("xumo: gave up on", path, err)
    return None

out = sys.argv[1]
names = {}
lst = get("/channels/list/10006.json?sort=hybrid&geoId=unknown")
for it in (lst or {}).get("channel", {}).get("item", []):
    names[str(it["guid"]["value"])] = it.get("title", "")

progs = {}   # channel id -> {start: (stop, title)}
today = datetime.now(timezone.utc)
for day in (today - timedelta(days=1), today, today + timedelta(days=1)):
    d = day.strftime("%Y%m%d")
    for block in range(4):          # each day's guide comes in four parts
        offset = 0
        while True:
            page = get(f"/epg/10006/{d}/{block}.json?f=asset.title&limit=50&offset={offset}")
            if not page or not page.get("channels"): break
            assets = page.get("assets", {})
            for ch in page["channels"]:
                cid = str(ch["channelId"])
                for s in ch.get("schedule", []):
                    title = (assets.get(s.get("assetId"), {}) or {}).get("title") or ""
                    if title:
                        progs.setdefault(cid, {})[s["start"]] = (s["end"], title)
            offset += 50
            if offset >= page.get("totalChannels", 0): break
            time.sleep(0.3)

def xt(iso):  # "2026-12-18T00:00:00+0000" -> "20261218000000 +0000"
    return iso[:19].replace("-", "").replace("T", "").replace(":", "") + " " + iso[19:]

with open(out, "w", encoding="utf-8") as fh:
    fh.write('<?xml version="1.0" encoding="UTF-8"?>\n<tv>\n')
    for cid in sorted(set(names) | set(progs)):
        fh.write(f'<channel id="XUMO_{cid}"><display-name>{escape(names.get(cid, cid))}</display-name></channel>\n')
    for cid, items in progs.items():
        for start, (stop, title) in sorted(items.items()):
            fh.write(f'<programme start={quoteattr(xt(start))} stop={quoteattr(xt(stop))} channel="XUMO_{cid}">'
                     f'<title>{escape(title)}</title></programme>\n')
    fh.write("</tv>\n")
print(f"xumo: {len(names)} channels, guide for {len(progs)}, {sum(len(v) for v in progs.values())} programs")
