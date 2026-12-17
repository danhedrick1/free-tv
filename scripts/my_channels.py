"""Merge my-channels.m3u and every my-channels/*.m3u into my-channels-all.m3u (no repeats)."""
import glob
out, seen = ["#EXTM3U"], set()
for path in ["my-channels.m3u"] + sorted(glob.glob("my-channels/*.m3u")):
    info = None
    for line in open(path, encoding="utf-8", errors="replace"):
        line = line.strip()
        if line.startswith("#EXTINF"): info = line
        elif line and not line.startswith("#") and info:
            if line not in seen:
                seen.add(line); out += [info, line]
            info = None
open("my-channels-all.m3u", "w", encoding="utf-8").write("\n".join(out) + "\n")
print("my channels:", len(seen))
