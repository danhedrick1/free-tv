"""Turn the play check's history into what the apps use.

usage: play_lists.py home play.json home.json list.m3u [more.m3u ...]
       play_lists.py shaky play.json in.m3u out.m3u

home:  writes home.json: the channels that keep passing ("good"), and Home rows picked from them.
       sources/home_picks.json lists the picks by channel name, best first, for a profile or for everyone ("*").
       The app puts a profile's own favorites first and applies the teen limits.
shaky: moves channels that keep failing to "More channels". Local, Jax and My channels stay where they are,
       because people look for those by place or by name. A channel goes back as soon as it's no longer shaky.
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

def good(h):
    """Hasn't failed in two days of checks (four a day)."""
    return bool(h) and "0" not in h[-8:]

def shaky(h):
    """Failed three times running, or at least half of the last two days of checks."""
    return len(h) >= 3 and (h.endswith("000") or h[-8:].count("0") >= 4)

def home(state, out, lists):
    picks = json.load(open("sources/home_picks.json"))
    title = picks.pop("title")
    works, by_name = [], {}
    for info, url in entries(lists):
        # Looping channels (.loop.json) are lists of files that skip anything broken by themselves.
        if good(state.get(url, "")) or url.endswith(".loop.json"):
            works.append(url)
            by_name.setdefault(key(name_of(info)), url)
    row = {who: [by_name[key(n)] for n in names if key(n) in by_name] for who, names in picks.items()}
    json.dump({"rows": [{"title": title, "for": row}], "good": list(dict.fromkeys(works))}, open(out, "w"), indent=0)
    print(len(works), "channels keep passing; picks:", {w: f"{len(r)} of {len(picks[w])}" for w, r in row.items()})
    for who, names in picks.items(): print(who, "without a working channel:", [n for n in names if key(n) not in by_name])

def move(state, src, out):
    moved = 0
    with open(out, "w", encoding="utf-8") as fh:
        fh.write("#EXTM3U\n")
        for info, url in entries([src]):
            m = re.search(r'group-title="([^"]*)"', info)
            group = m[1] if m else ""
            if m and shaky(state.get(url, "")) and group not in ("Local", "Jax", "My channels", "More channels"):
                info = info.replace(m[0], 'group-title="More channels"', 1)
                moved += 1
            fh.write(info + "\n" + url + "\n")
    print("moved to More channels:", moved)

what, state_path, *rest = sys.argv[1:]
history = json.load(open(state_path))["ch"]
if what == "home": home(history, rest[0], rest[1:])
else: move(history, rest[0], rest[1])
