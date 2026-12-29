"""Drop repeat copies of the same channel from the list people see.

python scripts/dedupe.py in.m3u out.m3u [report.json]
Runs after dead channels are hidden, so the copy kept is one that plays. With the stream check's
report.json, the copy with the sharpest picture (its "height") is kept; otherwise the first one. Two entries count as
the same channel when they are in the same category and their names match once case, punctuation and tags like "(CA)" or
"[part-time]" are ignored. YouTube entries, local stations and My channels are left alone.
all-channels.m3u keeps every copy, so a backup takes over if the kept one stops working.
"""
import json, re, sys

def key(name):
    # A call sign in brackets, like "Fox (WBRC)", is part of what the channel is: keep it.
    n = re.sub(r"\[.*?\]|\((?![KW][A-Z]{2,3}\b)[^)]*\)", "", name)
    n = n.lower()
    n = re.sub(r"\b(hd|sd|us|usa|uk|english|en)\b", "", n)
    return re.sub(r"[^a-z0-9]", "", n)

TAGS = re.compile(r"\s*\[part-time\]|\s*\((?:CA|UK|US|USA|AU|#|SD|HD|\d{3,4}p|Poland|Web|\+)\)", re.I)

src, dst = sys.argv[1], sys.argv[2]
height = {}
if len(sys.argv) > 3:
    try: height = json.load(open(sys.argv[3])).get("height", {})
    except Exception: pass
lines = open(src, encoding="utf-8").read().splitlines()

def kept_as_is(line, url):
    """YouTube entries, local stations and My channels are never de-duplicated."""
    m = re.search(r'group-title="([^"]*)"', line)
    group = m.group(1) if m else ""
    name = line.rsplit('",', 1)[-1] if '",' in line else line.split(",", 1)[-1]
    return url.startswith("youtube:") or not key(name) or (group in ("Local", "Florida", "Jax") or group.startswith("Local: ")) or group == "My channels"

def entry_key(line):
    name = line.rsplit('",', 1)[-1] if '",' in line else line.split(",", 1)[-1]
    m = re.search(r'group-title="([^"]*)"', line)
    return (m.group(1) if m else "") + "|" + key(name)

# The copy to keep for each channel: the tallest picture, first one on a tie.
best, first = {}, {}   # first = line number of the first copy
for j in range(len(lines) - 1):
    if lines[j].startswith("#EXTINF") and not kept_as_is(lines[j], lines[j + 1]):
        k, h = entry_key(lines[j]), height.get(lines[j + 1], 0)
        if k not in best or h > best[k][1]: best[k] = (lines[j + 1], h)
        first.setdefault(k, j + 1)
out, seen, dropped, sharper, i = [], set(), 0, 0, 0
while i < len(lines):
    line = lines[i]
    if line.startswith("#EXTINF") and i + 1 < len(lines):
        url = lines[i + 1]
        name = line.rsplit('",', 1)[-1] if '",' in line else line.split(",", 1)[-1]
        # Tidy the name people see: "(CA)", "[part-time]", "(720p)" say nothing useful on the TV.
        clean = TAGS.sub("", name).strip()
        if clean and clean != name and not url.startswith("youtube:"):
            line = line[: len(line) - len(name)] + clean
        m = re.search(r'group-title="([^"]*)"', line)
        group = m.group(1) if m else ""
        k = group + "|" + key(name)
        if kept_as_is(line, url):
            out += [line, url]
        elif k in seen or best[k][0] != url:
            dropped += 1
        else:
            if i + 1 != first[k]: sharper += 1
            seen.add(k)
            out += [line, url]
        i += 2
    else:
        out.append(line)
        i += 1
open(dst, "w", encoding="utf-8").write("\n".join(out) + "\n")
print("dedupe: removed", dropped, "repeat copies;", sharper, "channels now use a sharper copy")
