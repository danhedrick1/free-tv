"""Boil free XMLTV guides down to a small now/next file for the Roku app.

usage: guide.py channels.m3u out.json guide1.xml[.gz] [extra.xml.gz@low ...] [--previous guide.json]
Guides marked @low are only used for channels no other guide covers, and never for the few
channels where they're known to carry the wrong schedule (see LOW_SKIP).
Output: {"generated": epoch, "ch": {stream_url: [[start, stop, title(, "M")], ...]}, "mature": [stream_url, ...]}
A program gets "M" when its guide rating is TV-MA, R, NC-17 or X. A channel goes on the "mature" list
when at least a quarter of its rated programs over the next day carry such a rating.
"""
import gzip, json, re, sys, time, calendar
import xml.etree.ElementTree as ET

# GitHub often starts the "every 3 hours" build 5 to 10 hours late, so each guide has to last well past
# the next one, plus the 2 hours the apps show. (8 hours and 6 programs left most channels blank by then.)
HOURS_AHEAD = 16
MAX_PER_CHANNEL = 40
playlist, out, guides = sys.argv[1], sys.argv[2], sys.argv[3:]
now = int(time.time())
previous = {}
previous_mature = set()
if guides[-2:-1] == ["--previous"]:
    try:
        with open(guides[-1], encoding="utf-8") as f:
            old = json.load(f)
        if isinstance(old.get("ch"), dict):
            previous_mature = set(old.get("mature", []))
            previous = old["ch"]
    except (OSError, ValueError, AttributeError, TypeError) as e:
        print("No previous listings:", e)
    guides = guides[:-2]
horizon = now + HOURS_AHEAD * 3600
day = now + 24 * 3600
MATURE = {"TVMA", "R", "NC17", "X"}
stats = {}   # guide channel id -> [rated programs, mature programs] over the next day

def rating(el):
    r = el.find("rating")
    if r is None: return ""
    return re.sub(r"[^A-Z0-9]", "", ((r.findtext("value") or r.text or "").upper()))

def ts(s):
    # XMLTV time like "20261217163000 +0000"
    m = re.match(r"(\d{14})\s*([+-]\d{4})?", s or "")
    if not m: return None
    try:
        t = calendar.timegm(time.strptime(m.group(1), "%Y%m%d%H%M%S"))
    except ValueError:
        return None
    if m.group(2):
        sign = 1 if m.group(2)[0] == "+" else -1
        t -= sign * (int(m.group(2)[1:3]) * 3600 + int(m.group(2)[3:5]) * 60)
    return t

LOW_SKIP = re.compile(r"^(CBS News \w|Schwab|ABC News$)", re.I)
progs, low_progs = {}, {}
names, low_names = {}, {}   # normalized display name -> set of guide channel ids
def norm(n):
    n = re.sub(r"^[A-Z]{2,3}\s*[:|]\s*", "", n)            # "US: ", "USA| " prefixes
    n = re.sub(r"\(.*?\)|\[.*?\]|\b(HD|FHD|UHD|SD|4K|East|US|USA)\b", "", n, flags=re.I)
    return re.sub(r"[^a-z0-9]", "", n.lower())
for g in guides:
    low = g.endswith("@low")
    if low: g = g[:-4]
    target = low_progs if low else progs
    opener = gzip.open if g.endswith(".gz") else open
    try:
        with opener(g, "rb") as fh:
            for _, el in ET.iterparse(fh):
                if el.tag == "programme":
                    start, stop = ts(el.get("start")), ts(el.get("stop"))
                    r = rating(el)
                    mature = r in MATURE
                    if start is not None and stop is not None and stop > now and start < day and r not in ("", "NA", "NR", "UR"):
                        st = stats.setdefault(("low:" if low else "") + el.get("channel"), [0, 0])
                        st[0] += 1
                        if mature: st[1] += 1
                    if start is not None and stop is not None and stop > max(now, start) and start < horizon:
                        title = (el.findtext("title") or "").strip()
                        subtitle = (el.findtext("sub-title") or "").strip()
                        source_names = low_names if low else names
                        if subtitle and (not title or el.get("channel") in source_names.get(norm(title), ())):
                            title = subtitle
                        if title:
                            item = [start, stop, title[:60]]
                            if mature: item.append("M")
                            target.setdefault(el.get("channel"), []).append(item)
                    el.clear()
                elif el.tag == "channel":
                    cid = el.get("id")
                    for dn in el.findall("display-name"):
                        k = norm(dn.text or "")
                        if len(k) >= 4: (low_names if low else names).setdefault(k, set()).add(cid)
                    el.clear()
    except Exception as e:
        print("skipped", g, e)

def by_name(name):
    """Guide channel in the main (US service) guides with exactly this (normalized) name."""
    ids = [i for i in names.get(norm(name), ()) if i in progs]
    if len(ids) > 1:   # Xumo carries many of the same channels: the other services' guides come first
        ids = [i for i in ids if not i.startswith("XUMO_")] or ids
    return ids[0] if len(ids) == 1 else None

def by_name_low(name):
    """Same for @low guides, but only their channels marked as US (".us" ids): other name matches are too often wrong."""
    ids = [i for i in low_names.get(norm(name), ()) if i in low_progs and (i or "").lower().endswith(".us")]
    return ids[0] if len(ids) == 1 else None

KEY = re.compile(r"jmp2\.uk/(?:plu|stvp|rok)-([A-Za-z0-9]+)")
XUMO = re.compile(r"xumo_channelId=(\d+)")   # Xumo streams; scripts/xumo_epg.py names its guide channels XUMO_<id>
result = {}
mature_urls = []
def is_mature(sid):
    st = stats.get(sid)
    return st is not None and st[0] >= 4 and st[1] * 4 >= st[0]
tvg = None
cname = ""
for line in open(playlist, encoding="utf-8", errors="replace"):
    line = line.strip()
    if line.startswith("#EXTINF"):
        m = re.search(r'tvg-id="([^"]*)"', line)
        tvg = m.group(1) if m else None
        cname = line.split('",', 1)[-1].strip() if '",' in line else line.split(",", 1)[-1].strip()
    elif line and not line.startswith("#"):
        keys = []
        m = KEY.search(line)
        if m: keys.append(m.group(1))
        m = XUMO.search(line)
        if m: keys.append("XUMO_" + m.group(1))
        if tvg: keys.append(tvg)
        for k in keys + [by_name(cname)]:
            if k and k in progs:
                result[line] = sorted(progs[k])[:MAX_PER_CHANNEL]
                if is_mature(k): mature_urls.append(line)
                break
        if line not in result and not LOW_SKIP.search(cname):
            for k in keys + [by_name_low(cname)]:
                if k and k in low_progs:
                    result[line] = sorted(low_progs[k])[:MAX_PER_CHANNEL]
                    if is_mature("low:" + k): mature_urls.append(line)
                    break
        # Keep still-valid time slots for this exact stream when a provider misses a refresh.
        # Fresh listings win every overlap, even if an episode was rescheduled.
        if line in previous:
            fresh = result.get(line, [])
            retained = [p for p in previous[line] if now < p[1] and p[0] < horizon and p[2]
                        and not any(p[0] < q[1] and q[0] < p[1] for q in fresh)]
            if retained:
                result[line] = sorted(fresh + retained)[:MAX_PER_CHANNEL]
                if line in previous_mature and line not in mature_urls:
                    mature_urls.append(line)
        tvg = None
if not result:
    sys.exit("Empty guide: keeping the published version")
with open(out, "w", encoding="utf-8") as output:
    json.dump({"generated": now, "ch": result, "mature": mature_urls}, output, separators=(",", ":"), ensure_ascii=False)
print("channels with guide:", len(result), "mature channels:", len(mature_urls),
      "programs rated mature:", sum(1 for v in result.values() for p in v if len(p) > 3))
