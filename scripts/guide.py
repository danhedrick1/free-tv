"""Boil free XMLTV guides down to a small now/next file for the Roku app.

usage: guide.py channels.m3u out.json guide1.xml[.gz] [guide2 ...]
Output: {"generated": epoch, "ch": {stream_url: [[start, stop, title], ...]}}
"""
import gzip, json, re, sys, time, calendar
import xml.etree.ElementTree as ET

HOURS_AHEAD = 8
MAX_PER_CHANNEL = 6
playlist, out, guides = sys.argv[1], sys.argv[2], sys.argv[3:]
now = int(time.time())
horizon = now + HOURS_AHEAD * 3600

def ts(s):
    # XMLTV time like "20261217163000 +0000"
    m = re.match(r"(\d{14})\s*([+-]\d{4})?", s or "")
    if not m: return None
    t = calendar.timegm(time.strptime(m.group(1), "%Y%m%d%H%M%S"))
    if m.group(2):
        sign = 1 if m.group(2)[0] == "+" else -1
        t -= sign * (int(m.group(2)[1:3]) * 3600 + int(m.group(2)[3:5]) * 60)
    return t

progs = {}
for g in guides:
    opener = gzip.open if g.endswith(".gz") else open
    try:
        with opener(g, "rb") as fh:
            for _, el in ET.iterparse(fh):
                if el.tag == "programme":
                    start, stop = ts(el.get("start")), ts(el.get("stop"))
                    if start is not None and stop is not None and stop > now and start < horizon:
                        title = (el.findtext("title") or "").strip()
                        progs.setdefault(el.get("channel"), []).append([start, stop, title[:60]])
                    el.clear()
                elif el.tag == "channel":
                    el.clear()
    except Exception as e:
        print("skipped", g, e)

KEY = re.compile(r"jmp2\.uk/(?:plu|stvp|rok)-([A-Za-z0-9]+)")
result = {}
tvg = None
for line in open(playlist, encoding="utf-8", errors="replace"):
    line = line.strip()
    if line.startswith("#EXTINF"):
        m = re.search(r'tvg-id="([^"]*)"', line)
        tvg = m.group(1) if m else None
    elif line and not line.startswith("#"):
        keys = []
        m = KEY.search(line)
        if m: keys.append(m.group(1))
        if tvg: keys.append(tvg)
        for k in keys:
            if k in progs:
                items = sorted(progs[k])[:MAX_PER_CHANNEL]
                result[line] = items
                break
        tvg = None
json.dump({"generated": now, "ch": result}, open(out, "w"), separators=(",", ":"), ensure_ascii=False)
print("channels with guide:", len(result), "of programmes sources:", len(progs))
