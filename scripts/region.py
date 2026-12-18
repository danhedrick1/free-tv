"""Keep only the channels of some countries from a multi-country FAST list.

python scripts/region.py all.m3u out.m3u "United Kingdom,Canada"
English-speaking regions only; the merge step then drops ones we already have, and the daily
check drops any that don't play from the US.
"""
import re, sys
src, dst, countries = sys.argv[1], sys.argv[2], set(sys.argv[3].split(","))
lines = open(src, encoding="utf-8").read().splitlines()
out = ["#EXTM3U"]
for i, line in enumerate(lines):
    if line.startswith("#EXTINF") and i + 1 < len(lines):
        m = re.search(r'group-title="([^"]*)"', line)
        if m and m.group(1) in countries:
            out += [line, lines[i + 1]]
open(dst, "w", encoding="utf-8").write("\n".join(out) + "\n")
print(dst, (len(out) - 1) // 2, "channels")
