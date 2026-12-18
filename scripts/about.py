"""Write a short "what's on this channel" blurb for each channel in the playlist.

usage: about.py channels.m3u guide.json out.json service.json [service.json ...]
service.json files are i.mjh.nz ".channels.json" lists (Pluto TV, Samsung TV Plus, Roku), which
carry the official channel descriptions. Channels are matched by their stream id, then by name.
Next come hand-written blurbs in sources/about_extra.json. Channels still without one get "Shows like A, B and C." from the program guide.
Output: {stream_url: text}
"""
import json, os, re, sys
from collections import Counter

playlist, guide_file, out = sys.argv[1], sys.argv[2], sys.argv[3]
MAX = 200

def norm(n):
    n = re.sub(r"\(.*?\)|\[.*?\]|\b(HD|FHD|UHD|SD|4K|East|US|USA|UK|CA)\b", "", n or "", flags=re.I)
    return re.sub(r"[^a-z0-9]", "", n.lower())

def clean(t):
    t = re.sub(r"<[^>]+>", " ", t or "")
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > MAX:
        cut = t[:MAX]
        end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        t = cut[:end + 1] if end > 80 else cut.rsplit(" ", 1)[0] + "..."
    return t

by_id, by_name = {}, {}
def add(prefix, cid, ch):
    d = clean(ch.get("description"))
    if not d: return
    by_id.setdefault(prefix + cid.lower(), d)
    k = norm(ch.get("name"))
    if len(k) >= 4: by_name.setdefault(k, set()).add(d)

for f in sys.argv[4:]:
    try:
        data = json.load(open(f, encoding="utf-8"))
    except Exception as e:
        print("skipped", f, e); continue
    name = f.lower()
    prefix = "plu-" if "pluto" in name else "stvp-" if "samsung" in name else "rok-"
    if "regions" in data:
        regions = data["regions"]
        # US first, so US wording wins for channels that exist in several countries
        for cc in sorted(regions, key=lambda c: (c != "us", c not in ("gb", "ca"), c)):
            for cid, ch in (regions[cc].get("channels") or {}).items():
                add(prefix, cid, ch)
    for cid, ch in (data.get("channels") or {}).items():
        add(prefix, cid, ch)

extra = {}
try:
    here = os.path.dirname(os.path.abspath(__file__))
    for k, v in json.load(open(os.path.join(here, "..", "sources", "about_extra.json"), encoding="utf-8")).items():
        if not k.startswith("_"): extra[k.lower()] = v
except Exception as e:
    print("no hand-written blurbs:", e)

try:
    guide = json.load(open(guide_file, encoding="utf-8")).get("ch", {})
except Exception:
    guide = {}

def shows_like(url):
    titles = Counter()
    for p in guide.get(url, []):
        t = re.sub(r"\s*[:(-].*$", "", p[2]).strip()   # "Show: Episode" -> "Show"
        if 2 < len(t) <= 40: titles[t] += 1
    top = [t for t, _ in titles.most_common(3)]
    if len(top) < 2: return ""
    return "Shows like " + (", ".join(top[:-1]) + " and " + top[-1]) + "."

about, stats = {}, Counter()
name = ""
for line in open(playlist, encoding="utf-8"):
    line = line.strip()
    if line.startswith("#EXTINF"):
        name = line.rsplit(",", 1)[-1]
        continue
    if not line or line.startswith("#"): continue
    url, text = line, ""
    m = re.search(r"jmp2\.uk/(plu|stvp|rok)-([^./?]+)", url)
    if m: text = by_id.get(m.group(1) + "-" + m.group(2).lower(), "")
    if text: stats["service id"] += 1
    if not text:
        text = extra.get(name.lower(), "")
        if text: stats["hand-written"] += 1
    if not text:
        ds = by_name.get(norm(name))
        if ds and len(ds) == 1:
            text = next(iter(ds)); stats["name"] += 1
    if not text:
        text = shows_like(url)
        if text: stats["guide"] += 1
    if text: about[url] = text
    else: stats["none"] += 1

json.dump(about, open(out, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
print(f"about: {len(about)} channels described", dict(stats))
