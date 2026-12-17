"""Hide a channel only after it fails 2 checks in a row; it comes back as soon as it plays again.

usage: hide_dead.py full.m3u report.json state.json out.m3u
state.json keeps {url: consecutive_failures} between runs. The full list is rebuilt from
the sources every run, so nothing is ever deleted for good.
"""
import json, sys
full, report, state_path, out = sys.argv[1:5]
dead = set(json.load(open(report))["dead"])
try:
    state = json.load(open(state_path))
except FileNotFoundError:
    state = {}
entries, cur = [], None
for line in open(full, encoding="utf-8"):
    line = line.rstrip("\n")
    if line.startswith("#EXTINF"): cur = line
    elif line and not line.startswith("#") and cur:
        entries.append((cur, line)); cur = None
new_state, kept, hidden = {}, [], 0
for inf, url in entries:
    fails = state.get(url, 0) + 1 if url in dead else 0
    if fails: new_state[url] = fails
    if fails >= 2: hidden += 1
    else: kept.append((inf, url))
json.dump(new_state, open(state_path, "w"), indent=0, sort_keys=True)
with open(out, "w") as fh:
    fh.write("#EXTM3U\n")
    for inf, url in kept: fh.write(inf + "\n" + url + "\n")
print(f"showing {len(kept)} of {len(entries)}; hidden after 2+ failed checks: {hidden}; failed once (still shown): {sum(1 for v in new_state.values() if v == 1)}")
