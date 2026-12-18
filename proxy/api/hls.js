// HedrickTV stream helper (runs free on Vercel).
// Some free channels (Pluto TV, Samsung TV Plus and Roku links that go through jmp2.uk) refuse to hand
// their small playlist files to web pages on other sites. This passes just those playlists along.
// The video itself still loads straight from the channel's own servers; nothing is stored or changed
// except turning the playlist's links into full addresses.
export const config = { runtime: "edge" };

// Only these sites can be fetched, so this can't be used as a general-purpose proxy.
const ALLOWED = [/^jmp2\.uk$/, /(^|\.)pluto\.tv$/];
// Playlists from these sites must keep coming through here; everything else loads directly.
const PROXY_PLAYLISTS = [/(^|\.)pluto\.tv$/];
const ORIGINS = ["https://danhedrick1.github.io", "http://localhost:8765"];

const LEADS_TO = new Map();
const AGENT = { "User-Agent": "Mozilla/5.0 HedrickTV" };

// One request with a time limit, tried up to 3 times if it stalls or the server errors.
async function get(url) {
  let last;
  for (let i = 0; i < 3; i++) {
    try {
      const r = await fetch(url, { redirect: "manual", headers: AGENT, signal: AbortSignal.timeout(i === 2 ? 6000 : 4000) });
      if (r.status < 500) return r;
      last = r;
    } catch (e) { last = e; }
  }
  if (last instanceof Response) return last;
  throw last;
}

const allowed = (host, list) => list.some((re) => re.test(host));

function cors(req) {
  const origin = req.headers.get("origin") || "";
  return {
    "Access-Control-Allow-Origin": ORIGINS.includes(origin) ? origin : ORIGINS[0],
    "Vary": "Origin",
    "Cache-Control": "no-store",
  };
}

export default async function handler(req) {
  const headers = cors(req);
  if (req.method === "OPTIONS") return new Response(null, { status: 204, headers });
  const self = new URL(req.url);
  let target;
  try { target = new URL(self.searchParams.get("u") || ""); } catch { return new Response("Bad link", { status: 400, headers }); }
  if (target.protocol !== "https:" || !allowed(target.hostname, ALLOWED)) {
    return new Response("Not allowed", { status: 403, headers });
  }

  // Follow redirects one step at a time. jmp2.uk is a small free service that sometimes stalls, so each
  // step gets a short time limit and a few tries, and where a link leads is remembered for an hour.
  // When a link lands on a site that lets web pages in on its own (like Roku's), the browser is sent
  // straight there; only Pluto's playlists need passing along.
  let res, url = target.href;
  const debug = self.searchParams.get("debug") === "1";
  try {
    const known = LEADS_TO.get(url);
    if (known && Date.now() - known.t < 3600e3) {
      url = known.url;
      if (!allowed(new URL(url).hostname, PROXY_PLAYLISTS) && !debug) {
        return new Response(null, { status: 302, headers: { ...headers, Location: url } });
      }
    }
    for (let hop = 0; hop < 6; hop++) {
      res = await get(url);
      const next = res.status >= 300 && res.status < 400 && res.headers.get("location");
      if (!next) break;
      const from = url;
      url = new URL(next, url).href;
      if (new URL(from).hostname === "jmp2.uk") LEADS_TO.set(target.href, { url, t: Date.now() });
      const host = new URL(url).hostname;
      if (!allowed(host, PROXY_PLAYLISTS) && !allowed(host, ALLOWED) && !debug) {
        return new Response(null, { status: 302, headers: { ...headers, Location: url } });
      }
    }
  } catch {
    LEADS_TO.delete(target.href);
    return new Response("Channel unreachable", { status: 502, headers });
  }
  const finalUrl = new URL(url);
  const text = await res.text();
  // ?debug=1 shows what the channel's server answered, to find out why a channel fails.
  if (debug) {
    return new Response(JSON.stringify({ status: res.status, url, type: res.headers.get("content-type"), head: text.slice(0, 300) }, null, 1), { headers });
  }
  if (!res.ok || !text.startsWith("#EXTM3U")) {
    return new Response("Channel unavailable", { status: res.ok ? 502 : res.status, headers });
  }

  const keepProxy = allowed(finalUrl.hostname, PROXY_PLAYLISTS);
  const wrap = (abs) => self.origin + self.pathname + "?u=" + encodeURIComponent(abs);
  const fix = (uri) => {
    const abs = new URL(uri, finalUrl).href;
    const isPlaylist = /\.m3u8?(\?|$)/i.test(new URL(abs).pathname + "?");
    return keepProxy && isPlaylist ? wrap(abs) : abs;
  };
  const out = text.split(/\r?\n/).map((line) => {
    if (!line) return line;
    if (line[0] !== "#") return fix(line.trim());
    return line.replace(/URI="([^"]+)"/g, (_, u) => 'URI="' + fix(u) + '"');
  }).join("\n");

  return new Response(out, { status: 200, headers: { ...headers, "Content-Type": "application/vnd.apple.mpegurl" } });
}
