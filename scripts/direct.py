"""Write direct.json: where each Samsung TV Plus and Roku link (jmp2.uk/stvp-..., jmp2.uk/rok-...) really goes.

usage: direct.py channels.m3u direct.json

jmp2.uk is a small free service that has started refusing or stalling requests. The web app's helper
uses this file to open those channels without asking jmp2.uk each time:
- links that lead to a Pluto TV channel (most Samsung TV Plus ones) are saved as "pluto:<channel id>",
  and the helper opens them through Pluto's own start-up service, like Pluto's website does;
- links that lead to a fixed address with no expiring pass in it (Roku's own servers) are saved as is;
- anything else (an address with a pass that expires) is left out, so the helper falls back to jmp2.uk.
Pluto TV links (plu-) need no lookup. jmp2.uk is asked gently: one link at a time with a pause,
only for links that are new or haven't been checked for a week, and at most MAX_PER_RUN per build.
Each entry is [where it leads, unix time it was checked].
"""
import collections, json, re, sys, time, urllib.error, urllib.parse, urllib.request

src, out = sys.argv[1], sys.argv[2]
MAX_PER_RUN, PAUSE, WEEK = 400, 0.7, 7 * 86400
LINK = re.compile(r"^https://jmp2\.uk/((?:stvp|rok)-[A-Za-z0-9]+)(\.m3u8)?")
PLUTO = re.compile(r"(^|\.)pluto\.tv$")
PLUTO_CH = re.compile(r"/channel/([0-9a-f]{24})/")
EXPIRING = re.compile(r"(^|&)(jwt|token|authToken|auth_token|hdnts|hdntl|Expires|Signature|Policy|exp)=", re.I)

try:
    old = json.load(open(out)).get("map", {})
except Exception:
    old = {}

keys = {}   # link id -> the address to ask (Roku links only work with their ".m3u8" ending)
for line in open(src, encoding="utf-8", errors="replace"):
    m = LINK.match(line.strip())
    if m: keys.setdefault(m.group(1), "https://jmp2.uk/" + m.group(0).rsplit("/", 1)[1])

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k): return None
opener = urllib.request.build_opener(NoRedirect)

why = collections.Counter()   # what went wrong, for the build log

def leads_to(key):
    """The address jmp2.uk sends this link to, or None if it didn't answer with one."""
    req = urllib.request.Request(keys[key], headers={"User-Agent": "HedrickTV-list-builder"})
    for attempt in range(2):
        try:
            with opener.open(req, timeout=10) as r:
                why["answered without a redirect"] += 1
                return None
        except urllib.error.HTTPError as e:
            if 300 <= e.code < 400 and e.headers.get("Location"):
                return urllib.parse.urljoin(req.full_url, e.headers["Location"])
            why[f"HTTP {e.code}"] += 1
            if e.code < 500: return None
        except Exception as e:
            why[type(e).__name__] += 1
        time.sleep(3)
    return None

def entry_for(url):
    p = urllib.parse.urlsplit(url)
    host = p.hostname or ""
    if PLUTO.search(host):
        m = PLUTO_CH.search(p.path)
        return "pluto:" + m.group(1) if m else None
    if p.scheme == "https" and not EXPIRING.search(p.query): return url
    return None

now = int(time.time())
due = [k for k in keys if k not in old or now - old[k][1] > WEEK]
due.sort(key=lambda k: k in old)   # new links first
asked = found = 0
new = {k: old[k] for k in keys if k in old}
for k in due[:MAX_PER_RUN]:
    to = leads_to(k); asked += 1
    e = entry_for(to) if to else None
    if to and not e: why["redirect not usable: " + (urllib.parse.urlsplit(to).hostname or "?")] += 1
    if e:
        new[k] = [e, now]; found += 1
    elif k in new and now - new[k][1] > 4 * WEEK:
        del new[k]   # couldn't confirm it for a month: stop using the old answer
    time.sleep(PAUSE)

with open(out, "w") as fh:   # one link per line, so daily changes are easy to read
    fh.write('{"generated":%d,"map":{\n' % now)
    fh.write(",\n".join(json.dumps(k) + ":" + json.dumps(v) for k, v in sorted(new.items())))
    fh.write("\n}}\n")
kinds = {"pluto": sum(1 for v in new.values() if v[0].startswith("pluto:"))}
kinds["direct"] = len(new) - kinds["pluto"]
print(f"{len(keys)} Samsung/Roku links; asked jmp2.uk about {asked} ({found} answered usefully); "
      f"direct.json has {len(new)} ({kinds['pluto']} Pluto channels, {kinds['direct']} fixed addresses)")
if why: print("not resolved:", dict(why.most_common(8)))
