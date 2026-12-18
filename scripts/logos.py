"""Fill in channel logos from tv-logo/tv-logos (free logos made for dark backgrounds).

usage: logos.py in.m3u out.m3u tree.json
tree.json is GitHub's file list for tv-logo/tv-logos (git/trees/main?recursive=1).
- Local stations with a call sign in their name, like "Fox (WBRC)", get that station's own logo.
- Channels with no logo get one whose file name matches the channel name, or its network's logo.
Logos already set on other channels are left alone.
"""
import json, re, sys

BASE = "https://raw.githubusercontent.com/tv-logo/tv-logos/main/"
src, dst, tree = sys.argv[1], sys.argv[2], sys.argv[3]
paths = [t["path"] for t in json.load(open(tree)).get("tree", []) if t["path"].endswith(".png")]
us = {p.rsplit("/", 1)[-1]: p for p in paths if p.startswith("countries/united-states/") and p.count("/") == 2}
station = {}   # call sign -> logo path, from names like "abc-13-ktnv-us.png"
for p in paths:
    if p.startswith("countries/united-states/us-local/"):
        f = p.rsplit("/", 1)[-1]
        if "-light" in f: continue
        m = re.search(r"-([kw][a-z]{2,3})(?:-(?:tv|dt|ld|cd))?(?:-hz)?-us\.png$", f)
        if m and (m.group(1) not in station or "-hz" in station[m.group(1)]):
            station[m.group(1)] = p

def slug(n):
    n = re.sub(r"\(.*?\)|\[.*?\]", "", n).strip().lower().replace("&", " and ").replace("+", " plus ")
    return re.sub(r"[^a-z0-9]+", "-", n).strip("-")

NET = re.compile(r"(abc|nbc|cbs|fox|pbs|cw|the cw|telemundo|univision|ion|mynetworktv)\b", re.I)
out, st, filled = [], 0, 0
for line in open(src, encoding="utf-8").read().splitlines():
    if line.startswith("#EXTINF"):
        name = line.rsplit('",', 1)[-1] if '",' in line else line.split(",", 1)[-1]
        m = re.search(r'tvg-logo="([^"]*)"', line)
        logo = m.group(1) if m else ""
        grp = (re.search(r'group-title="([^"]*)"', line) or [None, ""])[1]
        new = None
        cs = re.search(r"\(([KW][A-Z]{2,3})(?:-[A-Z]{1,2}\d?)?\)", name)
        if grp.startswith("Local: ") and cs and cs.group(1).lower() in station:
            new = station[cs.group(1).lower()]; st += 1
        elif not logo:
            cands = [slug(name) + "-us.png"]
            if re.match(r"local ?now\b", name, re.I): cands.append("local-now-us.png")
            n = NET.match(name)
            if n: cands.append(slug(n.group(1)) + "-us.png")
            f = next((c for c in cands if c in us), None)
            if f: new = us[f]; filled += 1
        if new:
            url = BASE + new
            line = line.replace(f'tvg-logo="{logo}"', f'tvg-logo="{url}"', 1) if m else line.replace("#EXTINF:-1", f'#EXTINF:-1 tvg-logo="{url}"', 1)
    out.append(line)
open(dst, "w", encoding="utf-8").write("\n".join(out) + "\n")
print(f"logos: {st} local stations got their own logo, {filled} channels without a logo got one")
