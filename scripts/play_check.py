"""Check that channels really play, by downloading a piece of video from each one.

usage: play_check.py state.json list.m3u [more.m3u ...]

check.py only opens a channel's playlist, so a channel whose video is gone or frozen can look fine.
This goes the rest of the way: playlist, picture size, then the newest piece of video. A minute or more
later it looks again, and a live channel whose playlist hasn't moved on is counted as frozen.

state.json keeps the last KEEP results for every channel, newest last: "1" played, "0" didn't.
No single result means much, because this runs on GitHub's servers and not at home. So "?" (couldn't
tell) is never written down, and it's the answer when:
- the server refuses us (401, 403, 451), or nearly every channel on one server fails;
- it's a YouTube channel, or a jmp2.uk link with no direct address. jmp2.uk is never asked, because it's a
  small free service: Pluto channels open with one Pluto session, the rest use direct.json.
"""
import collections, concurrent.futures as cf, json, os, re, sys, threading, time, urllib.error, urllib.parse, urllib.request, uuid

KEEP = 12
RULES = 2              # raise this when the check itself changes: older results are then forgotten
AGENT = {"User-Agent": "Mozilla/5.0 HedrickTV", "Accept": "*/*"}
ENOUGH = 8000          # bytes that count as real video
state_path, lists = sys.argv[1], sys.argv[2:]

urls = []
for path in lists:
    for line in open(path, encoding="utf-8", errors="replace"):
        line = line.strip()
        if line.startswith("http"): urls.append(line)
urls = list(dict.fromkeys(urls))

def load(path, default):
    try: return json.load(open(path))
    except Exception: return default

direct = load("direct.json", {}).get("map", {})
gates = collections.defaultdict(lambda: threading.Semaphore(4))   # at most 4 requests at a time per server

def get(url, size, timeout=12):
    url = urllib.parse.quote(url, safe="%/:=&?~#+!$,;'@()*[]|")
    with gates[urllib.parse.urlsplit(url).hostname]:
        with urllib.request.urlopen(urllib.request.Request(url, headers=AGENT), timeout=timeout) as r:
            data = b""
            while len(data) < size:
                part = r.read(min(16384, size - len(data)))
                if not part: break
                data += part
            return r.geturl(), data, r.headers.get("Content-Type", "")

def pluto_session():
    q = urllib.parse.urlencode({"appName": "web", "appVersion": "9.0.0", "deviceVersion": "1", "deviceModel": "web",
        "deviceMake": "chrome", "deviceType": "web", "clientID": str(uuid.uuid4()), "clientModelNumber": "1.0", "serverSideAds": "false"})
    try:
        j = json.loads(get("https://boot.pluto.tv/v4/start?" + q, 1 << 20)[1])
        return j["servers"]["stitcher"], j.get("stitcherParams", ""), j["sessionToken"]
    except Exception as e:
        print("Pluto gave no session:", e)
        return None

pluto = pluto_session()
empty = []

def address(url):
    """Where to look for a channel's video, or None when there's no way to tell without jmp2.uk."""
    m = re.match(r"https://jmp2\.uk/(plu|stvp|rok)-([A-Za-z0-9]+)", url)
    if not m: return None if "//jmp2.uk/" in url else url
    to = "pluto:" + m[2] if m[1] == "plu" else (direct.get(f"{m[1]}-{m[2]}") or [None])[0]
    if to and to.startswith("pluto:"):
        if not pluto: return None
        base, params, jwt = pluto
        return f"{base}/v2/stitch/hls/channel/{to[6:]}/master.m3u8?{params}&jwt={urllib.parse.quote(jwt)}&masterJWTPassthrough=true"
    return to

def newest(url, text):
    """The pieces of video in a playlist (newest first) and a mark that changes when the channel moves on."""
    parts = [l.strip() for l in text.splitlines() if l.strip() and not l.startswith("#")]
    seq = re.search(r"#EXT-X-MEDIA-SEQUENCE:(\d+)", text)
    return [urllib.parse.urljoin(url, p) for p in parts[-2:][::-1]], (seq[1] if seq else "", len(parts), parts[-1] if parts else "")

def play(url, timeout=12):
    """(result, why, what to look at again later)"""
    start = address(url)
    if not start: return "?", "no direct address", None
    try:
        at, body, _ = get(start, 1 << 20, timeout)
        text = body.decode("utf-8", "replace")
        if "#EXTM3U" not in text: return "0", "not a playlist", None
        if "#EXT-X-STREAM-INF" in text:
            m = re.search(r"#EXT-X-STREAM-INF[^\n]*\n(?:\s*#[^\n]*\n)*\s*([^#\s][^\n]*)", text)
            if not m: return "0", "no picture sizes", None
            at, body, _ = get(urllib.parse.urljoin(at, m[1].strip()), 1 << 20, timeout)
            text = body.decode("utf-8", "replace")
            if "#EXTM3U" not in text: return "0", "picture size is gone", None
        parts, mark = newest(at, text)
        for wait in (3, 6):
            if parts: break
            time.sleep(wait)          # some servers need a moment to start a channel
            text = get(at, 1 << 20, timeout)[1].decode("utf-8", "replace")
            parts, mark = newest(at, text)
        if not parts and "pluto.tv" in at:
            empty.append(text)
            return "?", "Pluto sent an empty list", None
        if not parts: return "0", "no video listed", None
        why = "empty video"
        for p in parts:
            try:
                _, data, kind = get(p, ENOUGH, timeout)
                if len(data) >= ENOUGH and "text/html" not in kind:
                    return "1", "", None if "#EXT-X-ENDLIST" in text else (at, mark)
            except urllib.error.HTTPError as e:
                if e.code in (401, 403, 451): return "?", f"refused ({e.code})", None
                why = f"video HTTP {e.code}"
        return "0", why, None
    except urllib.error.HTTPError as e:
        return ("?", f"refused ({e.code})", None) if e.code in (401, 403, 451, 429) else ("0", f"HTTP {e.code}", None)
    except Exception as e:
        return "0", str(getattr(e, "reason", "") or type(e).__name__)[:60], None

began = time.time()
with cf.ThreadPoolExecutor(48) as ex: results = dict(zip(urls, ex.map(play, urls)))
# A slower second try for everything that failed.
again = [u for u in urls if results[u][0] == "0"]
with cf.ThreadPoolExecutor(12) as ex: results.update(zip(again, ex.map(lambda u: play(u, 25), again)))

def frozen(item):
    url, (at, mark) = item
    try: return url if newest(at, get(at, 1 << 20)[1].decode("utf-8", "replace"))[1] == mark else None
    except Exception: return None      # it played a minute ago: one slow answer isn't proof
time.sleep(60)
moving = [(u, r[2]) for u, r in results.items() if r[2]]
with cf.ThreadPoolExecutor(48) as ex:
    for u in ex.map(frozen, moving):
        if u: results[u] = ("0", "frozen", None)

# A server where nearly everything fails is probably turning GitHub away, not dead.
hosts = collections.defaultdict(list)
for u, r in results.items():
    if r[0] != "?": hosts[urllib.parse.urlsplit(address(u) or u).hostname].append(u)
for h, us in hosts.items():
    bad = [u for u in us if results[u][0] == "0"]
    if len(us) >= 5 and len(bad) >= 0.9 * len(us):
        print("probably turning us away:", h, len(us), collections.Counter(results[u][1] for u in us).most_common(2))
        for u in us: results[u] = ("?", "server turns us away", None)

old = load(state_path, {})
past = old.get("ch", {}) if old.get("rules") == RULES else {}
ch, why = {}, {}
for u, (r, reason, _) in results.items():
    seen = (past.get(u, "") + (r if r != "?" else ""))[-KEEP:]
    if seen: ch[u] = seen
    if r != "1": why[u] = reason
count = collections.Counter(r[0] for r in results.values())
# If more than a third fail at once, the trouble is on this side: don't hold it against the channels.
if count["0"] * 3 > count["0"] + count["1"]:
    sys.exit(f"{count['0']} failed and {count['1']} played: not trusted, so nothing was saved")
tmp = state_path + ".new"
json.dump({"generated": int(time.time()), "rules": RULES, "ch": ch, "why": why}, open(tmp, "w"), indent=0, sort_keys=True)
os.replace(tmp, state_path)
print(f"{count['1']} played, {count['0']} didn't, {count['?']} couldn't tell; {int(time.time() - began)} s")
print("reasons:", collections.Counter(why.values()).most_common(15))
if empty: print("an empty Pluto list:", re.sub(r"https?://\S+", "(address)", empty[0])[:700])
