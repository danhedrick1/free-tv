"""Drop repeat copies of the same channel from the list people see.

python scripts/dedupe.py in.m3u out.m3u
Runs after dead channels are hidden, so the copy kept is one that plays. Two entries count as
the same channel when they are in the same category and their names match once case, punctuation and tags like "(CA)" or
"[part-time]" are ignored. YouTube entries, local stations and My channels are left alone.
all-channels.m3u keeps every copy, so a backup takes over if the kept one stops working.
"""
import re, sys

def key(name):
    # A call sign in brackets, like "Fox (WBRC)", is part of what the channel is: keep it.
    n = re.sub(r"\[.*?\]|\((?![KW][A-Z]{2,3}\b)[^)]*\)", "", name)
    n = n.lower()
    n = re.sub(r"\b(hd|sd|us|usa|uk|english|en)\b", "", n)
    return re.sub(r"[^a-z0-9]", "", n)

TAGS = re.compile(r"\s*\[part-time\]|\s*\((?:CA|UK|US|USA|AU|#|SD|HD|\d{3,4}p|Poland|Web|\+)\)", re.I)

src, dst = sys.argv[1], sys.argv[2]
lines = open(src, encoding="utf-8").read().splitlines()
out, seen, dropped, i = [], set(), 0, 0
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
        if url.startswith("youtube:") or not key(name) or group.startswith("Local: ") or group == "My channels":
            out += [line, url]
        elif k in seen:
            dropped += 1
        else:
            seen.add(k)
            out += [line, url]
        i += 2
    else:
        out.append(line)
        i += 1
open(dst, "w", encoding="utf-8").write("\n".join(out) + "\n")
print("dedupe: removed", dropped, "repeat copies")
