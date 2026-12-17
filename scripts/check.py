"""Check which streams in an M3U answer like a live HLS stream.

usage: check.py in.m3u report.json [out_live.m3u]
A stream counts as live if fetching it (following redirects) returns HTTP 200 with
"#EXTM3U" in the first bytes, within 10 seconds.
"""
import json, sys, concurrent.futures as cf, urllib.request

src, report = sys.argv[1], sys.argv[2]
out = sys.argv[3] if len(sys.argv) > 3 else None
entries, cur = [], None
for line in open(src, encoding="utf-8", errors="replace"):
    line = line.rstrip("\n")
    if line.startswith("#EXTINF"): cur = line
    elif line and not line.startswith("#") and cur:
        entries.append((cur, line.strip())); cur = None

def check(url):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Roku) FreeTV/2"})
        with urllib.request.urlopen(req, timeout=10) as r:
            head = r.read(2048)
            return r.status == 200 and b"#EXTM3U" in head
    except Exception:
        return False

with cf.ThreadPoolExecutor(64) as ex:
    results = list(ex.map(check, [u for _, u in entries]))
dead = [u for (_, u), ok in zip(entries, results) if not ok]
json.dump({"total": len(entries), "live": len(entries) - len(dead), "dead": dead}, open(report, "w"), indent=1)
print(f"{len(entries) - len(dead)} of {len(entries)} live")
if out:
    with open(out, "w") as fh:
        fh.write("#EXTM3U\n")
        for (inf, u), ok in zip(entries, results):
            if ok: fh.write(inf + "\n" + u + "\n")
