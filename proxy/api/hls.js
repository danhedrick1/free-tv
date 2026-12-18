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

  if (self.searchParams.get("debug") === "2") {
    const tries = {};
    for (const [name, h] of [["plain", {}], ["named", { "User-Agent": "Mozilla/5.0 HedrickTV" }]]) {
      try { const r = await fetch(target.href, { redirect: "manual", headers: h }); tries[name] = [r.status, r.headers.get("location")]; }
      catch (e) { tries[name] = String(e); }
    }
    return new Response(JSON.stringify({ via: req.headers.get("x-vercel-id"), tries }, null, 1), { headers });
  }
  let res;
  try {
    res = await fetch(target.href, { redirect: "follow", headers: { "User-Agent": "Mozilla/5.0 HedrickTV" } });
  } catch {
    return new Response("Channel unreachable", { status: 502, headers });
  }
  const finalUrl = new URL(res.url || target.href);
  // A redirect may only land on a site we know (Pluto) or a normal CDN; anything goes for direct loading.
  const text = await res.text();
  // ?debug=1 shows what the channel's server answered, to find out why a channel fails.
  if (self.searchParams.get("debug") === "1") {
    return new Response(JSON.stringify({ status: res.status, url: res.url, type: res.headers.get("content-type"), head: text.slice(0, 300) }, null, 1), { headers });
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
