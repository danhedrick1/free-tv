"""Turn the play check's history into what the apps use.

usage: play_lists.py home play.json home.json all.m3u list.m3u [more.m3u ...]
       play_lists.py shaky play.json in.m3u out.m3u

home:  writes home.json: Home rows picked from the channels that keep passing, and the channels that failed
       lately ("bad"), so the app can leave out a favorite that is having trouble.
       sources/home_picks.json lists the picks by channel name, best first, for a profile or for everyone ("*").
       "backup" gives other addresses for the same channel that keep passing, taken from all.m3u (every copy,
       before dedupe.py keeps just one), so the app can switch over when the usual one stops.
       The app puts a profile's own favorites first and applies the teen limits.
shaky: moves channels that keep failing to "Having trouble", so "More channels" is only channels without a clear
       category. Local, Jax and My channels stay where they are, because people look for those by place or by name,
       and so do categories config.json keeps from teens (a move would get around that). A channel goes back as soon
       as it's no longer shaky.
"""
import json, re, sys

def entries(paths):
    for path in paths:
        info = None
        for line in open(path, encoding="utf-8", errors="replace"):
            line = line.rstrip("\n")
            if line.startswith("#EXTINF"): info = line
            elif line and not line.startswith("#") and info:
                yield info, line.strip()
                info = None

def name_of(info): return (info.rsplit('",', 1)[-1] if '",' in info else info.split(",", 1)[-1]).strip()
def key(name): return re.sub(r"[^a-z0-9]", "", re.sub(r"\(.*?\)", "", name.lower()))

def group_of(info):
    m = re.search(r'group-title="([^"]*)"', info)
    return m[1] if m else ""

def feed(info):
    """Same category and same name: the same rule dedupe.py uses for "the same channel"."""
    n = re.sub(r"\[.*?\]|\((?![KW][A-Z]{2,3}\b)[^)]*\)", "", name_of(info)).lower()
    n = re.sub(r"[^a-z0-9]", "", re.sub(r"\b(hd|sd|us|usa|uk|english|en)\b", "", n))
    return group_of(info) + "|" + n if n else ""

def good(h):
    """Hasn't failed in two days of checks (four a day)."""
    return bool(h) and "0" not in h[-8:]

def shaky(h):
    """Failed three times running, or at least half of the last two days of checks."""
    return len(h) >= 3 and (h.endswith("000") or h[-8:].count("0") >= 4)

def home(state, out, everything, lists):
    picks = json.load(open("sources/home_picks.json"))
    title = picks.pop("title")
    works, bad, by_name = 0, [], {}
    for info, url in entries(lists):
        # Looping channels (.loop.json) are lists of files that skip anything broken by themselves.
        if good(state.get(url, "")) or url.endswith(".loop.json"):
            works += 1
            by_name.setdefault(key(name_of(info)), url)
        elif state.get(url):
            bad.append(url)
    row = {who: [by_name[key(n)] for n in names if key(n) in by_name] for who, names in picks.items()}
    copies = {}
    for info, url in entries([everything]):
        if feed(info) and good(state.get(url, "")): copies.setdefault(feed(info), []).append(url)
    backup = {}
    for info, url in entries(lists):
        # Local names like "NBC" repeat across cities, so those are never swapped.
        others = [] if group_of(info) in ("Local", "Florida", "Jax") else [u for u in copies.get(feed(info), []) if u != url][:2]
        if others: backup[url] = others
    json.dump({"rows": [{"title": title, "for": row}], "bad": bad, "backup": backup}, open(out, "w"), indent=0)
    print(works, "channels keep passing,", len(bad), "failed lately,", len(backup), "have a backup; picks:", {w: f"{len(r)} of {len(picks[w])}" for w, r in row.items()})
    for who, names in picks.items(): print(who, "without a working channel:", [n for n in names if key(n) not in by_name])

def move(state, src, out):
    moved = 0
    stay = {"Local", "Florida", "Jax", "My channels", "Having trouble"}
    stay |= set(json.load(open("config.json")).get("teen", {}).get("hideGroups", []))
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("#EXTM3U\n")
        for info, url in entries([src]):
            m = re.search(r'group-title="([^"]*)"', info)
            group = m[1] if m else ""
            if m and shaky(state.get(url, "")) and group not in stay:
                info = info.replace(m[0], 'group-title="Having trouble"', 1)
                moved += 1
            fh.write(info + "\n" + url + "\n")
    print("moved to Having trouble:", moved)

what, state_path, *rest = sys.argv[1:]
history = json.load(open(state_path))["ch"]
if what == "home": home(history, rest[0], rest[1], rest[2:])
else: move(history, rest[0], rest[1])
