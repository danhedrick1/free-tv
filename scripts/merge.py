"""Merge extra free FAST playlists into the iptv-org based list, with the same legitimacy filters."""
import re, sys, collections, importlib.util
spec = importlib.util.spec_from_file_location("b", __import__("os").path.join(__import__("os").path.dirname(__file__), "filters.py")); F = importlib.util.module_from_spec(spec); spec.loader.exec_module(F)
base, out = sys.argv[1], sys.argv[2]; extras = sys.argv[3:]  # each "path:Source name[:US-only]"

def parse(path):
    items, cur = [], None
    for line in open(path, encoding="utf-8", errors="replace"):
        line = line.strip()
        if line.startswith("#EXTINF"):
            attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', line.split(",", 1)[0] if '",' not in line else line[:line.rfind('",') + 1]))
            name = line[line.rfind('",') + 2:] if '",' in line else line.split(",", 1)[-1]
            cur = (attrs, name.strip())
        elif line and not line.startswith("#") and cur:
            items.append((cur[0], cur[1], line)); cur = None
    return items

MAP = [("business", "Business & Markets"), ("local news", "News"), ("news", "News"), ("weather", "Weather"),
  ("sport", "Sports"), ("wrestling", "Sports"), ("bowling", "Sports"), ("basketball", "Sports"), ("card games", "Sports"),
  ("motor", "Cars"), ("auto", "Cars"), ("movie", "Movies"), ("western", "Classic TV"), ("classic", "Classic TV"),
  ("comedy", "Comedy"), ("kid", "Kids"), ("children", "Kids"), ("anim", "Kids"), ("music", "Music"),
  ("crime", "TV Shows"), ("drama", "TV Shows"), ("sci-fi", "TV Shows"), ("reality", "TV Shows"), ("game show", "TV Shows"),
  ("daytime", "TV Shows"), ("romance", "TV Shows"), ("paranormal", "TV Shows"), ("anime", "Kids"),
  ("food", "Food & Home"), ("cooking", "Food & Home"), ("home", "Food & Home"), ("lifestyle", "Food & Home"),
  ("nature", "Documentary"), ("history", "Documentary"), ("science", "Documentary"), ("animals", "Documentary"),
  ("documentary", "Documentary"), ("educational", "Learning"), ("ambiance", "Relax"), ("holiday", "Holiday"),
  ("greetings", "Holiday"), ("entertainment", "Entertainment"), ("tv &", "Entertainment")]
SKIP_GROUPS = re.compile(r"latino|español|espanol|shopping|auction|faith", re.I)

def norm(n): return re.sub(r"[^a-z0-9]", "", re.sub(r"\[.*?\]|\(.*?\)|Ⓖ|Ⓨ", "", n.lower()))

base_items = parse(base)
seen = {norm(n) for _, n, _ in base_items}
rows = [(a.get("group-title", "General"), n, u, a) for a, n, u in base_items]
stats = collections.Counter()
for spec_ in extras:
    path, src, *flag = spec_.split(":")
    for a, n, u in parse(path):
        g = a.get("group-title", "")
        if flag and a.get("tvg-country") != "US": continue
        if flag: g = ""
        if SKIP_GROUPS.search(g) or re.search(r"noticias|telediario|novelas|en español|latino|\bcine\b|teve|televisa|univision|telemundo", n, re.I): stats[src + " skipped group"] += 1; continue
        if F.PAID.match(n.strip(" ⒼⓎ")): stats[src + " paid network"] += 1; continue
        if not u.startswith("https://") or F.bad_host(u) or "youtube.com" in u or "token=" in u.lower():
            stats[src + " bad link"] += 1; continue
        k = norm(n)
        if not k or k in seen: stats[src + " duplicate"] += 1; continue
        seen.add(k)
        gl = g.lower()
        grp = next((v for kk, v in MAP if kk in gl), "Entertainment" if g else "General")
        rows.append((grp, n, u, {"tvg-id": a.get("tvg-id", ""), "tvg-logo": a.get("tvg-logo", "")}))
        stats[src + " added"] += 1
order = ["Business & Markets", "News", "Weather", "Sports", "Movies", "TV Shows", "Comedy", "Classic TV", "Documentary",
  "Kids", "Family", "Food & Home", "Travel & Outdoors", "Cars", "Music", "Learning", "Entertainment", "Holiday", "Relax", "General"]
def key(r):
    g = r[0]
    return (order.index(g) if g in order else (len(order) + 1 if g.startswith("Local") else len(order)), g, r[1].lower())
rows.sort(key=key)
with open(out, "w") as fh:
    fh.write("#EXTM3U\n")
    for g, n, u, a in rows:
        fh.write(f'#EXTINF:-1 tvg-id="{a.get("tvg-id","")}" tvg-logo="{a.get("tvg-logo","")}" group-title="{g}",{n}\n{u}\n')
print(len(rows), dict(stats))
print(collections.Counter(r[0] for r in rows if not r[0].startswith("Local")))
