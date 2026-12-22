"""Build our own looping channels: loops/<id>.loop.json and loops/loops.m3u.

A loop channel is a list of files that the app plays as if it were live TV. It
adds up the lengths and uses the clock to find what is on now, so every TV
shows the same thing and nothing has to run at home:

  {"v":1,"start":<unix seconds>,"items":[{"u":url,"d":seconds,"t":title,"s":offset}]}

Run by hand after editing sources/vintage_ads.json, sources/decade_ads.json or
sources/classic_movies.json: python scripts/loops.py
Add --check to ask the Internet Archive whether every file is still there.
"""
import json, random, re, sys, urllib.parse, urllib.request

RAW = "https://raw.githubusercontent.com/danhedrick1/free-tv/main/loops/"
START = 1790000000   # any fixed past time; changing it shifts what's on
PASSES = 8           # differently shuffled runs, so a day doesn't repeat one order
CHANNELS = [{
    "id": "vintage-ads", "name": "Ads You Can't Air Today", "group": "Vintage Ads",
    "source": "sources/vintage_ads.json",
}] + [{
    # Dated ads, one channel for each decade. The Roku app finds them by these names for its Decades page.
    "id": f"ads-{d}0s", "name": f"{d}0s Ads", "group": "Vintage Ads", "source": "sources/decade_ads.json", "decade": d,
} for d in ("195", "196", "197")] + [{
    # Public-domain feature films (picked from the On Demand list) with vintage ads as station breaks.
    "id": "classic-movies", "name": "Classic Movies", "group": "Classic Movies",
    "source": "sources/classic_movies.json", "movies": True,
}]
BREAK_ADS = 3        # ads between two films, about three minutes
NOT_FOR_ALL = re.compile(r"cigar|smok|tobacco|marlboro|winston|camel|lucky strike|kool|salem|newport|"
                         r"pall mall|chesterfield|tareyton|viceroy|virginia slims|beer|budweiser|"
                         r"schlitz|pabst|ballantine|falstaff|whisk|bourbon|scotch|vodka|liquor|"
                         r"brandy|smirnoff|seagram|bacardi|cocktail|coors|rheingold|stroh|wine", re.I)


def url(ad):
    return f"https://archive.org/download/{ad['item']}/{urllib.parse.quote(ad['file'])}"


def shuffled(ads, rng, last):
    """One pass through every ad, keeping brands apart and mixing smokes with the rest."""
    left, out = list(ads), []
    rng.shuffle(left)
    while left:
        recent = [a["brand"] for a in (last + out)[-2:]]
        share = sum(a["smoke"] for a in left) / len(left)
        want = rng.random() < share
        pick = min(left, key=lambda a: (a["brand"] in recent, a["smoke"] != want))
        left.remove(pick)
        out.append(pick)
    return out


def build_movies(ch):
    """Every film once per pass, shuffled, with a short break of dated ads between films."""
    films = json.load(open(ch["source"], encoding="utf-8"))
    ads = json.load(open("sources/decade_ads.json", encoding="utf-8"))
    # Every profile sees this channel, so its breaks leave out anything that is also on
    # "Ads You Can't Air Today" and any tobacco, smoking or alcohol ad.
    cant = {a["item"] for a in json.load(open("sources/vintage_ads.json", encoding="utf-8"))}
    ads = [a for a in ads if a["item"] not in cant and not NOT_FOR_ALL.search(
        " ".join((a["name"], a["item"], a["file"])))]
    rng, items, pool = random.Random(ch["id"]), [], []
    for _ in range(3):
        order = list(films)
        rng.shuffle(order)
        for f in order:
            items.append({"u": url(f), "d": f["seconds"], "t": f"{f['title']} ({f['year']})"})
            for _ in range(BREAK_ADS):
                if not pool:
                    pool = list(ads)
                    rng.shuffle(pool)
                a = pool.pop()
                it = {"u": url(a), "d": a["seconds"], "t": f"{a['name']} ({a['year']})"}
                if a["start"]:
                    it["s"] = a["start"]
                items.append(it)
    with open(f"loops/{ch['id']}.loop.json", "w", encoding="utf-8") as f:
        json.dump({"v": 1, "start": START, "items": items}, f, ensure_ascii=False, separators=(",", ":"))
    print(ch["name"], len(films), "films,", len(items), "items,",
          round(sum(i["d"] for i in items) / 3600, 1), "hours before it repeats")
    return films + ads


def build(ch):
    if ch.get("movies"):
        return build_movies(ch)
    ads = json.load(open(ch["source"], encoding="utf-8"))
    if "decade" in ch:
        ads = [{**a, "brand": a["name"].split(" with ")[0], "smoke": False, "words": f"{a['name']} ({a['year']})"}
               for a in ads if a["year"].startswith(ch["decade"])]
    rng, order = random.Random(ch["id"]), []
    for _ in range(PASSES):
        order += shuffled(ads, rng, order[-2:])
    items = []
    for a in order:
        it = {"u": url(a), "d": a["seconds"], "t": a.get("words") or f"{a['brand']}: {a['title']}"}
        if a["start"]:
            it["s"] = a["start"]
        items.append(it)
    with open(f"loops/{ch['id']}.loop.json", "w", encoding="utf-8") as f:
        json.dump({"v": 1, "start": START, "items": items}, f, ensure_ascii=False, separators=(",", ":"))
    print(ch["name"], len(ads), "ads,", round(sum(a["seconds"] for a in ads) / 60), "minutes a pass,",
          len(items), "items,", round(sum(i["d"] for i in items) / 3600, 1), "hours before it repeats")
    return ads


def missing(ads):
    want = {}
    for a in ads:
        want.setdefault(a["item"], set()).add(a["file"])
    gone = []
    for item, files in want.items():
        with urllib.request.urlopen(f"https://archive.org/metadata/{item}/files", timeout=60) as r:
            have = {f["name"] for f in json.load(r).get("result", [])}
        gone += [f"{item}/{f}" for f in files - have]
    return gone


if __name__ == "__main__":
    lines, gone = ["#EXTM3U"], []
    for ch in CHANNELS:
        ads = build(ch)
        lines += [f'#EXTINF:-1 group-title="{ch["group"]}",{ch["name"]}', f"{RAW}{ch['id']}.loop.json"]
        if "--check" in sys.argv:
            gone += missing(ads)
    with open("loops/loops.m3u", "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    if "--check" in sys.argv:
        print("missing files:", gone or "none")
        sys.exit(bool(gone))
