"""Build the video podcast channels: <id>.loop.json and podcasts.m3u.

usage: podcasts.py outdir

Reads sources/podcasts.json. Every show is the publisher's own feed, whose episodes are plain video files
or HLS streams (many sound podcasts list one as an "alternate enclosure"), so they play inside HedrickTV.
For each channel:
  days     only episodes at most this old
  each     at most this many episodes of a show
  longest  leave out episodes longer than this many minutes (optional)

The channels use the same .loop.json format as scripts/loops.py. Files left in outdir by the last run are
reused: known episodes aren't checked again, and a channel with nothing new enough keeps its last list.
"""
import datetime as dt, email.utils, html, json, os, re, struct, sys, time, urllib.parse, urllib.request
import xml.etree.ElementTree as ET

RAW = "https://raw.githubusercontent.com/danhedrick1/free-tv/podcasts/"
UA = {"User-Agent": "Mozilla/5.0 HedrickTV"}
ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"


def get(url, start=None, size=None):
    head = dict(UA)
    if start is not None:
        head["Range"] = f"bytes={start}-{start + size - 1}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=head), timeout=60) as r:
        if start is not None and r.status != 206:
            raise ValueError("the server can't start partway through a file")
        return r.read(size) if size else r.read()


def mp4_seconds(url):
    """The exact length, from the file itself. The index may be at either end of the file: what matters is
    that the server lets a player jump around in it, which get() insists on."""
    at = 0
    for _ in range(8):
        box = get(url, at, 16)
        size, kind = struct.unpack(">I4s", box[:8])
        if size == 1:
            size = struct.unpack(">Q", box[8:16])[0]
        if kind == b"moov":
            head = get(url, at, 256)
            i = head.index(b"mvhd") + 4
            if head[i] == 1:
                scale, length = struct.unpack(">IQ", head[i + 20:i + 32])
            else:
                scale, length = struct.unpack(">II", head[i + 12:i + 20])
            return round(length / scale, 1)
        if size < 8:
            break
        at += size
    raise ValueError("not an MP4 video")


def hls_seconds(url):
    """The exact length of an HLS stream: the sum of its pieces, once the last one is there."""
    for _ in range(2):
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
            url, text = r.url, r.read().decode("utf-8", "replace")
        if "#EXT-X-STREAM-INF" not in text:
            break
        url = urllib.parse.urljoin(url, re.search(r"#EXT-X-STREAM-INF.*\n(?:#.*\n|\s*\n)*([^#\s]+)", text)[1])
    pieces = re.findall(r"#EXTINF:([\d.]+)", text)
    if not pieces or "#EXT-X-ENDLIST" not in text:
        raise ValueError("not a finished HLS video")
    return round(sum(map(float, pieces)), 1)


def is_hls(url):
    return url.split("?")[0].endswith(".m3u8")


def video(item):
    """The address of an episode's video: the main file if it is one, else a video version listed beside it."""
    enc = item.find("enclosure")
    if enc is not None and (enc.get("type") or "").startswith("video/"):
        return enc.get("url").strip()
    for alt in item.iter():
        if alt.tag.endswith("}alternateEnclosure") and "mpegurl" in (alt.get("type") or "").lower():
            for src in alt:
                if is_hls(src.get("uri") or ""):
                    return src.get("uri").strip()


def title(text):
    """Without the show's initials and episode number: "IM 901: Silver Balls" -> "Silver Balls"."""
    text = html.unescape(text).strip()
    text = re.sub(r"^[\w .&'-]{0,30}?#?\s?\d+\s*[:-]\s+", "", text)
    return re.sub(r"\s+[-–—|]\s+DTNS \d+$", "", text)


def episodes(show):
    out = []
    for it in ET.fromstring(get(show["feed"])).iter("item"):
        url = video(it)
        if not url:
            continue
        if (it.findtext(ITUNES + "episodeType") or "full").strip() != "full":
            continue  # trailers and promos
        when = email.utils.parsedate_to_datetime(it.findtext("pubDate").strip())
        if when.tzinfo is None:
            when = when.replace(tzinfo=dt.timezone.utc)
        out.append({"u": url, "t": f"{show['name']}: {title(it.findtext('title', ''))}",
                    "when": when.timestamp()})
    return sorted(out, key=lambda e: -e["when"])


def build(ch, old):
    known = {i["u"]: i["d"] for i in old.get("items", [])}
    oldest = time.time() - ch["days"] * 86400
    shows = []
    for show in ch["shows"]:
        try:
            found = [e for e in episodes(show) if e["when"] >= oldest]
        except Exception as e:
            print(f"  {show['name']}: {e}", file=sys.stderr)
            continue
        kept = []
        for e in found:
            if len(kept) == ch["each"]:
                break
            try:
                e["d"] = known.get(e["u"]) or (hls_seconds if is_hls(e["u"]) else mp4_seconds)(e["u"])
            except Exception as err:
                print(f"  {e['t']}: {err}", file=sys.stderr)
                continue
            if 60 <= e["d"] <= ch.get("longest", 1440) * 60:
                kept.append(e)
        print(f"  {show['name']}: {len(kept)} of {len(found)} recent episodes")
        shows.append(kept)
    # The newest of every show first, then the next newest, so one show doesn't play twice in a row.
    items = []
    for n in range(ch["each"]):
        items += sorted((s[n] for s in shows if len(s) > n), key=lambda e: -e["when"])
    items = [{"u": e["u"], "d": e["d"], "t": e["t"]} for e in items]
    if not items or items == old.get("items"):
        return old
    return {"v": 1, "start": int(time.time()), "items": items}


def main():
    out = sys.argv[1]
    os.makedirs(out, exist_ok=True)
    lines = ["#EXTM3U"]
    for ch in json.load(open("sources/podcasts.json", encoding="utf-8")):
        path = os.path.join(out, ch["id"] + ".loop.json")
        try:
            old = json.load(open(path, encoding="utf-8"))
        except (OSError, ValueError):
            old = {}
        print(ch["name"])
        new = build(ch, old)
        if not new:
            continue
        with open(path, "w", encoding="utf-8") as f:
            json.dump(new, f, ensure_ascii=False, separators=(",", ":"))
        lines += [f'#EXTINF:-1 group-title="{ch["group"]}",{ch["name"]}', f"{RAW}{ch['id']}.loop.json"]
        for i in new["items"]:
            print(f"    {i['d'] / 60:6.1f} min  {i['t']}")
    if len(lines) == 1:
        sys.exit("No channel has any episodes")
    with open(os.path.join(out, "podcasts.m3u"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
