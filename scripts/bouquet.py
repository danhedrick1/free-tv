"""Convert an Enigma2 bouquet (.tv) to M3U, keeping section headers as group-title.

YouTube links (also ones behind a box's local YouTube proxy) become "youtube:VIDEOID",
which the Roku app opens in the YouTube app. Optional 3rd argument: a prefix for group names.
"""
import re, sys, urllib.parse as up
YT = re.compile(r"(?:youtu\.be/|youtube\.com/(?:live/|watch\?v=|shorts/))([\w-]{11})")
FIX = {"Californië": "California", "Hawaï": "Hawaii", "Wyaoming": "Wyoming", "USA algemeen": "USA",
       "'New Engeland'": "New England", "Washington D.C.": "Washington DC"}
def clean_group(g):
    g = re.sub(r"\s*\(.*$", "", g).strip()
    for k, v in FIX.items():
        if g.startswith(k): g = v
    return g
src, out = sys.argv[1], sys.argv[2]
prefix = sys.argv[3] if len(sys.argv) > 3 else ""
lines = open(src, encoding="utf-8", errors="replace").read().splitlines()
group, items, i = "Other", [], 0
while i < len(lines):
    l = lines[i].strip()
    if l.startswith("#SERVICE "):
        body = l[9:]
        parts = body.split(":", 10)
        desc = lines[i+1][13:].strip() if i + 1 < len(lines) and lines[i+1].startswith("#DESCRIPTION") else ""
        if parts[1] == "64":  # marker / section header
            group = desc.strip("+ ").strip() or group
        elif len(parts) == 11:
            rest = parts[10]
            # rest = "<encoded url>:<name>" (name optional)
            enc, _, name = rest.partition(":")
            url = up.unquote(enc).strip()
            name = (desc or name).strip()
            m = YT.search(url)
            logo = ""
            if m:
                url = "youtube:" + m.group(1)
                logo = "https://i.ytimg.com/vi/" + m.group(1) + "/hqdefault.jpg"
            if url.startswith("http") or url.startswith("youtube:"):
                items.append((prefix + clean_group(group) if prefix else group, name, url, logo))
    i += 1
with open(out, "w") as fh:
    fh.write("#EXTM3U\n")
    seen = set()
    for g, n, u, logo in items:
        if (g, u) in seen: continue
        seen.add((g, u))
        fh.write(f'#EXTINF:-1 tvg-logo="{logo}" group-title="{g}",{n}\n{u}\n')
print(len(items))
