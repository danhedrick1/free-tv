"""Check which streams in an M3U answer like a live HLS stream.

usage: check.py in.m3u report.json [out_live.m3u]
A stream counts as live if fetching it (following redirects) returns HTTP 200 with
"#EXTM3U" in the first bytes. When that answer is a master playlist (a menu of picture sizes),
the first picture size is fetched too, so a channel that answers but has nothing to play is caught
(the same idea as iptv-org's iptv-checker). The tallest picture size offered goes in the report
under "height", so the list can prefer an HD copy of a channel. To avoid hiding channels that work at home:
- failures get a second, slower try (20 seconds, fewer at a time, a Roku-like and a browser-like client);
- if nearly every stream on one host fails, the host is probably blocking GitHub's servers
  (not the Roku), so those channels are not counted as dead.
"""
import collections, json, re, sys, time, concurrent.futures as cf, urllib.parse, urllib.request, urllib.error

src, report = sys.argv[1], sys.argv[2]
out = sys.argv[3] if len(sys.argv) > 3 else None
entries, cur = [], None
for line in open(src, encoding="utf-8", errors="replace"):
    line = line.rstrip("\n")
    if line.startswith("#EXTINF"): cur = line
    elif line and not line.startswith("#") and cur:
        entries.append((cur, line.strip())); cur = None

def check_youtube(vid):
    """Dead only if YouTube says the video is gone or private (oEmbed answers 4xx).
    YouTube blocks live-status checks from servers, so anything else counts as live."""
    try:
        url = "https://www.youtube.com/oembed?format=json&url=https://www.youtube.com/watch?v=" + vid
        with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=15):
            return True
    except urllib.error.HTTPError as e:
        return not (400 <= e.code < 500)
    except Exception:
        return True

UAS = ["Roku/DVP-13.0 (13.0.0.4134-46)", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"]

heights = {}   # stream URL -> tallest picture size its master playlist offers (e.g. 1080)

def get(url, ua, timeout, size):
    req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.geturl(), r.read(size)

def fetch(url, ua, timeout):
    try:
        status, final, body = get(url, ua, timeout, 65536)
        if status != 200 or b"#EXTM3U" not in body[:4096]: return False
        if b"#EXT-X-STREAM-INF" not in body: return True
        text = body.decode("utf-8", "replace")
        hs = [int(h) for h in re.findall(r"RESOLUTION=\d+x(\d+)", text)]
        if hs: heights[url] = max(hs)
        # First picture size listed: the line after the first #EXT-X-STREAM-INF.
        m = re.search(r"#EXT-X-STREAM-INF[^\n]*\n\s*([^#\s][^\n]*)", text)
        if not m: return True
        variant = urllib.parse.urljoin(final, m.group(1).strip())
        try:
            vstatus, _, vbody = get(variant, ua, timeout, 4096)
        except urllib.error.HTTPError as e:
            # A clear "not found" means nothing to play; 401/403 are usually just checker blocks.
            return e.code not in (404, 410)
        except Exception:
            return True   # a slow second hop isn't proof the channel is dead
        return not (vstatus == 200 and b"#EXTM3U" not in vbody)
    except Exception:
        return False

def check(url):
    if url.startswith("youtube:"): return check_youtube(url[8:])
    return fetch(url, UAS[0], 10)

def recheck(url):
    for ua in UAS:
        if fetch(url, ua, 20): return True
        time.sleep(1)
    return False

urls = [u for _, u in entries]
with cf.ThreadPoolExecutor(64) as ex:
    results = list(ex.map(check, urls))
# Second chance for failures, gentler.
retry = [i for i, ok in enumerate(results) if not ok and not urls[i].startswith("youtube:")]
with cf.ThreadPoolExecutor(12) as ex:
    for i, ok in zip(retry, ex.map(recheck, [urls[i] for i in retry])):
        results[i] = ok
recovered = sum(1 for i in retry if results[i])
# Hosts where (almost) everything fails are likely blocking the checker, not dead.
per_host = collections.defaultdict(lambda: [0, 0])
for u, ok in zip(urls, results):
    if u.startswith("youtube:"): continue
    h = urllib.parse.urlsplit(u).hostname or ""
    per_host[h][0] += 1
    if not ok: per_host[h][1] += 1
blocked = {h for h, (n, bad) in per_host.items() if n >= 5 and bad / n >= 0.9}
spared = 0
for i, u in enumerate(urls):
    if not results[i] and not u.startswith("youtube:") and (urllib.parse.urlsplit(u).hostname or "") in blocked:
        results[i] = True; spared += 1
print(f"second try brought back {recovered}; spared {spared} on hosts that refuse the checker: {sorted(blocked)}")
dead = [u for (_, u), ok in zip(entries, results) if not ok]
json.dump({"total": len(entries), "live": len(entries) - len(dead), "dead": dead, "height": heights}, open(report, "w"), indent=1)
print(f"{len(entries) - len(dead)} of {len(entries)} live; {sum(1 for h in heights.values() if h >= 720)} offer HD (720 or taller)")
if out:
    with open(out, "w") as fh:
        fh.write("#EXTM3U\n")
        for (inf, u), ok in zip(entries, results):
            if ok: fh.write(inf + "\n" + u + "\n")
