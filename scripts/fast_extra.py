"""Tidy more free (FAST) service lists from apsattv.com before they're merged.

usage: fast_extra.py service in.m3u out.m3u     (service: tcl, localnow, uslg, tablo or tidy)
- tcl (TCL TV+): keeps US feeds only (drops ".AU", ".DE"... copies and other-language versions), removes
  the " -TCL" and "(Geo)" labels and test feeds the list itself calls "not identified".
- localnow (Local Now): its "More Cities" channels are local TV stations' own news channels, so they're
  marked "Local TV station" (merge.py and categorize.py files them under "Local: <State>"); its other channels keep
  their genre ("Comedy", "True Crime"...).
- uslg (LG Channels, US lineup): drops the channel number in front of each name ("104 John Wick").
- tablo (Tablo's free channels): drops test tags ("fix", "(Geo)"); bare station call signs (KGTV, WTXL) are
  Scripps local news feeds, so they are marked as local news.
- tidy (Whale TV+, Orka, Fire TV and similar): drops "(Geo)"-style tags only.
"""
import re, sys

service, src, dst = sys.argv[1], sys.argv[2], sys.argv[3]
COUNTRY = re.compile(r"\s\.([A-Za-z]{2})\b")
# TCL test feeds and other-language copies: "c27", "-AU", "German subtitles", "not fully identified", "check"
TCL_JUNK = re.compile(r"\bc\d+\b|\s-[A-Z]{2}\b|identified|\bcheck\b|\bINTL\b|\bN\.A\b|german|french|spanish|spain|italian|"
                      r"norwegi|swedish|mexico|brazuca|brasil|brazil|espanol|escandal|portugu|\bUK\b|\(AU\)|freetv\d|"
                      r"^les? |quiveut|yaquelaverite|cinenanar|hindi|manual do|fitdance|univers cine|intouchplus|beond tv", re.I)
out, kept, dropped = ["#EXTM3U"], 0, 0
lines = open(src, encoding="utf-8", errors="replace").read().splitlines()
for i, line in enumerate(lines[:-1]):
    if not line.startswith("#EXTINF"):
        continue
    url = lines[i + 1].strip()
    if not url or url.startswith("#"):
        continue
    head, name = (line.rsplit('",', 1) if '",' in line else line.split(",", 1))
    head += '"' if '",' in line else ""
    if service == "tcl":
        m = COUNTRY.search(name)
        if (m and m.group(1).upper() != "US") or TCL_JUNK.search(name):
            dropped += 1
            continue
        name = re.sub(r"\s*-TCL\b|\s*\(Geo\)|\s\.US\b", "", name).strip()
    elif service == "localnow":
        g = re.search(r'group-title="([^"]*)"', head)
        genre = re.sub(r"^.*?:\s*", "", g.group(1)) if g else ""
        # The list writes its labels in small-caps letters; only the genre after the colon is used.
        group = "Local TV station" if genre.lower() == "more cities" else genre
        if g:
            head = head.replace(g.group(0), f'group-title="{group}"')
        else:
            head = head.replace("#EXTINF:-1", f'#EXTINF:-1 group-title="{group}"', 1)
    elif service in ("uslg", "tablo", "tidy"):
        name = re.sub(r"\s*\((?:Geo|US|USA)\)|\s+fix$", "", name.strip(), flags=re.I).strip()
        if service == "uslg":
            name = re.sub(r"^\d{2,4}\s+", "", name)
        if service == "tablo" and re.match(r"^[KW][A-Z]{2,3}(-TV)?(\s·.*)?$", name):
            g = re.search(r'group-title="([^"]*)"', head)
            head = head.replace(g.group(0), 'group-title="Local News"') if g else head.replace("#EXTINF:-1", '#EXTINF:-1 group-title="Local News"', 1)
        if not name:
            dropped += 1
            continue
    out += [f"{head},{name}", url]
    kept += 1
open(dst, "w", encoding="utf-8").write("\n".join(out) + "\n")
print(f"{service}: kept {kept}, dropped {dropped}")
