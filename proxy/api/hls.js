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

// jmp2.uk has started refusing or stalling requests, so it is now only a last resort.
// Pluto TV channels (plu-<id>) are opened the same way Pluto's own website opens them: ask Pluto's
// start-up service for a viewing session (good for a day), then build the channel's address.
// Samsung TV Plus and Roku links (stvp-, rok-) are looked up in direct.json, which the daily list
// build writes: where each link leads (a Pluto channel, or a fixed address such as Roku's).
const BOOT = "https://boot.pluto.tv/v4/start";
const DIRECT_URL = "https://raw.githubusercontent.com/danhedrick1/free-tv/main/direct.json";
let session = null;   // { stitcher, params, jwt, t }
let direct = null;    // { map, t }

async function plutoSession() {
  if (session && Date.now() - session.t < 4 * 3600e3) return session;
  const q = new URLSearchParams({
    appName: "web", appVersion: "9.0.0", deviceVersion: "1", deviceModel: "web", deviceMake: "chrome",
    deviceType: "web", clientID: crypto.randomUUID(), clientModelNumber: "1.0", serverSideAds: "false",
  });
  const r = await fetch(BOOT + "?" + q, { headers: AGENT, signal: AbortSignal.timeout(6000) });
  if (!r.ok) throw new Error("Pluto start-up answered " + r.status);
  const j = await r.json();
  if (!j.sessionToken || !j.servers || !j.servers.stitcher) throw new Error("Pluto start-up gave no session");
  session = { stitcher: j.servers.stitcher, params: j.stitcherParams || "", jwt: j.sessionToken, t: Date.now() };
  return session;
}

async function plutoChannel(id) {
  const s = await plutoSession();
  return s.stitcher + "/v2/stitch/hls/channel/" + id + "/master.m3u8?" + s.params +
    (s.params ? "&" : "") + "jwt=" + encodeURIComponent(s.jwt) + "&masterJWTPassthrough=true";
}

async function directMap() {
  if (direct && Date.now() - direct.t < 3600e3) return direct.map;
  try {
    const r = await fetch(DIRECT_URL, { signal: AbortSignal.timeout(5000) });
    const j = r.ok ? await r.json() : {};
    direct = { map: j.map || {}, t: Date.now() };
  } catch {
    direct = { map: (direct && direct.map) || {}, t: Date.now() - 3000e3 };   // try again in 10 minutes
  }
  return direct.map;
}

// Where a jmp2.uk link really goes, without asking jmp2.uk. null = unknown (fall back to jmp2.uk).
async function skipJmp2(target) {
  if (target.hostname !== "jmp2.uk") return null;
  const m = target.pathname.match(/^\/(plu|stvp|rok)-([A-Za-z0-9]+)/);
  if (!m) return null;
  if (m[1] === "plu") return plutoChannel(m[2]);
  const entry = (await directMap())[m[1] + "-" + m[2]];
  const to = Array.isArray(entry) ? entry[0] : entry;
  if (typeof to !== "string") return null;
  if (to.startsWith("pluto:")) return plutoChannel(to.slice(6));
  return to.startsWith("https://") ? to : null;
}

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
    const shortcut = await skipJmp2(target);
    if (shortcut) {
      url = shortcut;
      if (!allowed(new URL(url).hostname, PROXY_PLAYLISTS) && !debug) {
        return new Response(null, { status: 302, headers: { ...headers, Location: url } });
      }
    }
  } catch { session = null; }   // Pluto's start-up service failed: try jmp2.uk below
  try {
    const known = url === target.href && LEADS_TO.get(url);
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
