/* HedrickTV for the web.
   Reads the same files as the Roku app (config.json, the channel lists it names, and guide.json),
   so anything changed on GitHub shows up here too. Favorites and recents are kept in this browser. */
(function () {
  "use strict";

  var CONFIG_URL = "https://raw.githubusercontent.com/danhedrick1/free-tv/main/config.json";
  var DEFAULT_GUIDE = "https://raw.githubusercontent.com/danhedrick1/free-tv/guide/guide.json";
  var DEFAULT_ONDEMAND = "https://raw.githubusercontent.com/danhedrick1/free-tv/ondemand/ondemand.json";
  // On Demand ratings: kids see only these; teens never see R, NC-17 or TV-MA titles.
  var KIDS_RATINGS = { "G": 1, "PG": 1, "TV-Y": 1, "TV-Y7": 1, "TV-G": 1, "TV-PG": 1 };
  var ADULT_RATINGS = { "R": 1, "NC-17": 1, "TV-MA": 1, "X": 1 };
  var COLORS = ["#FF6B3D", "#3D8BFF", "#2DB872", "#B45CFF", "#F2B33D", "#E84A8A", "#21B5C9"];
  var TEEN_HIDE = "weeds|nurse jackie|horror|terror|scream|fright|slasher|gore|zombie|haunt|paranormal|true crime|crime|murder|killer|homicide|forensic|cops|jail|prison|gangland|mafia|evil|thriller|adult swim|uncensored|after dark|cheaters|playboy|stoner|cannabis|\\bvice\\b|shudder|morbido|mórbido";
  var TEEN_ALLOW = "murder,? she wrote|diagnosis murder|ghost whisperer|midsomer";
  var START_TIMEOUT = 25000;
  // Pluto TV, Samsung TV Plus and Roku links (jmp2.uk) won't hand their playlists to other websites.
  // Our small helper on Vercel (repo folder proxy/) passes just those playlists along; video still loads directly.
  var HELPER_URL = "https://hedricktv-helper.vercel.app/api/hls";
  function viaHelper(url) {
    var host = "";
    try { host = new URL(url).hostname; } catch (e) { return url; }
    return /^jmp2\.uk$|(^|\.)pluto\.tv$/.test(host) ? HELPER_URL + "?u=" + encodeURIComponent(url) : url;
  }
  var BAD_DAYS = 3;

  var $ = function (id) { return document.getElementById(id); };
  var state = {
    cfg: {}, groups: {}, groupNames: [], byUrl: {}, total: 0,
    guide: {}, mature: {}, backups: {}, profile: null, profiles: [],
    cats: [], cat: null, sub: null, shown: [],
    playList: [], playIndex: -1, hls: null, startTimer: 0, rateTimer: 0,
    teenHide: new RegExp(TEEN_HIDE, "i"), teenAllow: new RegExp(TEEN_ALLOW, "i"),
    teenHideGroups: {}, teenAllowNames: {}, kidsGroups: ["Kids & Family", "Kids", "Family", "Learning"],
    loaded: false, od: null, odShelf: null, detailItem: null
  };

  // ---------- Storage (per browser) ----------
  function load(key, fallback) {
    try { var v = localStorage.getItem("htv." + key); return v ? JSON.parse(v) : fallback; } catch (e) { return fallback; }
  }
  function save(key, value) { try { localStorage.setItem("htv." + key, JSON.stringify(value)); } catch (e) {} }
  function favs() { return load("favs_" + state.profile.id, []); }
  function isFav(url) { return favs().indexOf(url) >= 0; }
  function toggleFav(url) {
    var list = favs(), i = list.indexOf(url);
    if (i >= 0) list.splice(i, 1); else list.unshift(url);
    save("favs_" + state.profile.id, list);
    return i < 0;
  }
  function addRecent(url) {
    var key = "recent_" + state.profile.id, list = load(key, []);
    var i = list.indexOf(url); if (i >= 0) list.splice(i, 1);
    list.unshift(url); save(key, list.slice(0, 40));
  }
  // Channels that failed to start in this browser recently are shown dimmed and skipped when zapping.
  function badList() { return load("bad", {}); }
  function isBad(url) { var t = badList()[url]; return !!t && Date.now() - t < BAD_DAYS * 864e5; }
  function markBad(url, bad) {
    var b = badList();
    if (bad) b[url] = Date.now(); else delete b[url];
    var now = Date.now();
    Object.keys(b).forEach(function (k) { if (now - b[k] > BAD_DAYS * 864e5) delete b[k]; });
    save("bad", b);
  }

  // ---------- Downloads (keeps the last good copy for when the network is down) ----------
  function fetchText(url) {
    var cacheOk = "caches" in window;
    return fetch(url, { cache: "no-cache" }).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      var copy = r.clone();
      if (cacheOk) caches.open("htv-data").then(function (c) { c.put(url, copy); }).catch(function () {});
      return r.text();
    }).catch(function (err) {
      if (!cacheOk) throw err;
      return caches.open("htv-data").then(function (c) { return c.match(url); }).then(function (r) {
        if (!r) throw err;
        return r.text();
      });
    });
  }

  // ---------- Playlist ----------
  function attr(line, name) {
    var m = line.match(new RegExp(name + '="([^"]*)"', "i"));
    return m ? m[1] : "";
  }
  function parseM3U(text, forceGroup) {
    var lines = text.split(/\r?\n/), info = null;
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i].trim();
      if (!line) continue;
      if (line.indexOf("#EXTINF") === 0) {
        var name = "", q = false;
        for (var j = 0; j < line.length; j++) {
          var c = line[j];
          if (c === '"') q = !q;
          else if (c === "," && !q) { name = line.slice(j + 1).trim(); break; }
        }
        info = { name: name, logo: attr(line, "tvg-logo"), group: forceGroup || attr(line, "group-title") || "Other" };
      } else if (line[0] !== "#" && info) {
        addChannel({ name: info.name || line, url: line, logo: info.logo }, info.group);
        info = null;
      }
    }
  }
  function addChannel(ch, group) {
    var list = state.groups[group];
    if (!list) { list = state.groups[group] = []; list.seen = {}; state.groupNames.push(group); }
    if (list.seen[ch.url]) return;
    list.seen[ch.url] = true;
    if (!state.byUrl[ch.url]) state.byUrl[ch.url] = ch;
    list.push(state.byUrl[ch.url]);
  }
  function arrange(cfg) {
    var hidden = {}, used = {}, result = [];
    (cfg.hideGroups || []).forEach(function (g) { hidden[g] = true; });
    (cfg.firstGroups || []).concat(state.groupNames).forEach(function (g) {
      if (state.groups[g] && !hidden[g] && !used[g]) { result.push(g); used[g] = true; }
    });
    state.groupNames = result;
  }

  function loadAll() {
    return fetchText(CONFIG_URL).then(function (t) { return JSON.parse(t); }).catch(function () { return {}; }).then(function (cfg) {
      state.cfg = cfg || {};
      if (cfg.homeUrl) {
        fetchText(cfg.homeUrl).then(function (text) {
          state.backups = JSON.parse(text).backup || {};
        }).catch(function () { /* The primary feeds still work without this list. */ });
      }
      var lists = (cfg.playlists || []).map(function (p) { return typeof p === "string" ? { url: p } : p; });
      return Promise.all(lists.map(function (p) {
        return fetchText(p.url).then(function (t) { return { p: p, text: t }; }).catch(function () { return null; });
      })).then(function (results) {
        state.groups = {}; state.groupNames = []; state.byUrl = {};
        results.forEach(function (r) { if (r) parseM3U(r.text, r.p.group || ""); });
        arrange(state.cfg);
        state.total = Object.keys(state.byUrl).length;
        if (Array.isArray(cfg.kidsGroups)) state.kidsGroups = cfg.kidsGroups;
        setTeenRules(cfg.teen || {});
        setProfiles(cfg.profiles);
        $("notice").textContent = cfg.notice || "";
        state.loaded = true;
      });
    });
  }

  function loadGuide() {
    var url = state.cfg.guideUrl || DEFAULT_GUIDE;
    return fetchText(url).then(function (t) {
      var g = JSON.parse(t);
      state.guide = g.ch || {};
      state.mature = {};
      (g.mature || []).forEach(function (u) { state.mature[u] = true; });
      if (state.profile && !$("browse").classList.contains("hidden")) renderCat(true);
      updatePlayerInfo();
    }).catch(function () {}).then(function () {
      // What each channel is about (from the services' own descriptions), published next to guide.json.
      var aboutUrl = url.replace(/guide\.json(\?.*)?$/, "about.json");
      var showsUrl = url.replace(/guide\.json(\?.*)?$/, "shows.json");
      if (showsUrl !== url) fetchText(showsUrl).then(function (t) {
        var d = JSON.parse(t);
        if (d && d.t && d.s) { state.shows = d; if ($("gName")) markGuideSel(), showGuideInfo(state.shown[state.guideSel]); }
      }).catch(function () {});
      if (aboutUrl === url || state.aboutLoaded) return;
      return fetchText(aboutUrl).then(function (t) {
        state.about = JSON.parse(t) || {};
        state.aboutLoaded = true;
        if (state.profile && !$("browse").classList.contains("hidden")) renderCat(true);
        updatePlayerInfo();
      }).catch(function () {});
    });
  }
  // TVmaze details for a program title (shows.json: {t: {key: id}, s: {id: {...}}}).
  function showFor(title) {
    var d = state.shows; if (!d || !title) return null;
    var norm = function (x) { return x.toLowerCase().replace(/[^a-z0-9]/g, ""); };
    var id = d.t[norm(title)];
    if (!id && title.indexOf(":") > 0) id = d.t[norm(title.split(":")[0])];
    return id ? d.s[id] || null : null;
  }
  function aboutOf(url) { return (state.about && state.about[url]) || ""; }

  // ---------- On Demand ----------
  function loadOnDemand() {
    return fetchText(state.cfg.onDemandUrl || DEFAULT_ONDEMAND).then(function (t) {
      state.od = JSON.parse(t);
      if (state.cat && state.cat.kind === "od" && !$("browse").classList.contains("hidden")) renderCat(true);
    }).catch(function () { state.od = state.od || { shelves: [], items: {} }; });
  }
  function odAllowed(it, shelf) {
    if (!it) return false;
    if (isKids()) {
      if (KIDS_RATINGS[it.r]) return true;
      return it.src === "ia" && /animation|cartoon/i.test(shelf || "");
    }
    if (isTeen()) {
      if (it.mature || ADULT_RATINGS[it.r]) return false;
      if (/horror/i.test(shelf || "") || (it.tags || []).some(function (t) { return /horror/i.test(t); })) return false;
    }
    return true;
  }
  function odShelves() {
    if (!state.od) return [];
    var items = state.od.items || {};
    return (state.od.shelves || []).map(function (sh) {
      var list = sh.items.map(function (k) { var it = items[k]; if (it) it.key = k; return it; })
        .filter(function (it) { return odAllowed(it, sh.name); });
      return { name: sh.name, src: sh.src, items: list };
    }).filter(function (sh) { return sh.items.length >= (isKids() ? 1 : 3); });
  }
  function odMeta(it) {
    var bits = [];
    bits.push(it.yrs || it.y);
    if (it.net) bits.push(it.net);
    if (it.g && it.g.length) bits.push(it.g.slice(0, 2).join(", "));
    if (it.r) bits.push(it.r);
    if (it.tvr) bits.push(it.tvr + "/10");
    if (it.kind === "series") bits.push(it.eps ? it.eps.length + " episodes" : "Series");
    else if (it.m) bits.push(it.m >= 60 ? Math.floor(it.m / 60) + "h " + (it.m % 60) + "m" : it.m + " min");
    bits.push({ tubi: "Tubi", ia: "Internet Archive", yt: "YouTube", vimeo: "Vimeo", rss: "Video podcast" }[it.src] || "");
    return bits.filter(Boolean).join(" · ");
  }
  function posterTile(it, list, i) {
    var b = document.createElement("button");
    var wide = it.src === "yt" || it.src === "vimeo" || it.src === "rss";
    b.className = "tile poster" + (wide ? " wide" : "");
    var box = document.createElement("div"); box.className = "box";
    var label = document.createElement("div"); label.className = "label"; label.textContent = it.t;
    box.appendChild(label);
    if (it.img && /^https:/i.test(it.img)) {
      var img = document.createElement("img");
      img.loading = "lazy"; img.decoding = "async"; img.alt = ""; img.referrerPolicy = "no-referrer";
      img.className = "thumb"; img.src = it.img;
      img.onerror = function () { img.remove(); };
      box.appendChild(img);
    }
    var nm = document.createElement("div"); nm.className = "name"; nm.textContent = it.t;
    var nw = document.createElement("div"); nw.className = "now"; nw.textContent = odMeta(it);
    b.appendChild(box); b.appendChild(nm); b.appendChild(nw);
    b.title = it.t;
    b.onclick = function () { openDetail(it, list, i); };
    return b;
  }
  // On Demand sources that launch another app or site instead of playing inside HedrickTV.
  var OD_OUTSIDE = { tubi: "Tubi", yt: "YouTube" };
  function renderOnDemand(frag) {
    var shelves = odShelves();
    if (!state.od) { emptyText("Loading movies and shows…", true); return "On Demand"; }
    if (!shelves.length) { emptyText("Nothing here right now. Check back later.", true); return "On Demand"; }
    if (state.odShelf) {
      var sh = shelves.filter(function (x) { return x.name === state.odShelf; })[0];
      if (sh) {
        $("backBtn").classList.remove("hidden");
        $("sectionCount").textContent = sh.items.length + " titles";
        var g = document.createElement("div"); g.className = "grid posters";
        sh.items.forEach(function (it, i) { g.appendChild(posterTile(it, sh.items, i)); });
        frag.appendChild(g);
        return sh.name;
      }
      state.odShelf = null;
    }
    // Rows that play inside HedrickTV come first. Tubi and YouTube rows go in a second section at
    // the bottom, because they launch another app (or site), and YouTube rows come before Tubi.
    var here = shelves.filter(function (x) { return !OD_OUTSIDE[x.src]; });
    var outside = shelves.filter(function (x) { return OD_OUTSIDE[x.src]; });
    outside = outside.filter(function (x) { return x.src === "yt"; }).concat(outside.filter(function (x) { return x.src !== "yt"; }));
    function addRow(sh) {
      var row = document.createElement("section"); row.className = "od-row";
      var head = document.createElement("button"); head.className = "od-head";
      head.textContent = sh.name;
      if (OD_OUTSIDE[sh.src]) { var tag = document.createElement("em"); tag.className = "od-tag"; tag.textContent = "Opens " + OD_OUTSIDE[sh.src]; head.appendChild(tag); }
      head.appendChild(document.createElement("span")).textContent = "See all ›";
      head.onclick = function () { state.odShelf = sh.name; renderCat(); $("grid").parentNode.scrollTop = 0; };
      var strip = document.createElement("div"); strip.className = "od-strip";
      sh.items.slice(0, 24).forEach(function (it, i) { strip.appendChild(posterTile(it, sh.items, i)); });
      row.appendChild(head); row.appendChild(strip); frag.appendChild(row);
    }
    function addSection(title, note) {
      var h = document.createElement("h3"); h.className = "od-section"; h.textContent = title;
      frag.appendChild(h);
      if (note) { var p = document.createElement("p"); p.className = "od-note"; p.textContent = note; frag.appendChild(p); }
    }
    if (here.length && outside.length) addSection("Plays in HedrickTV", "");
    here.forEach(addRow);
    if (outside.length) {
      addSection("Launches in another app", "These open YouTube or Tubi. On a Roku they open in that app. On the web, YouTube plays here when the channel allows it, and Tubi opens tubitv.com.");
      outside.forEach(addRow);
    }
    $("sectionCount").textContent = shelves.length + " rows";
    return "On Demand";
  }
  function searchOnDemand(q) {
    if (!state.od) return [];
    var seen = {}, out = [];
    odShelves().forEach(function (sh) {
      sh.items.forEach(function (it) {
        if (seen[it.key] || it.t.toLowerCase().indexOf(q) < 0) return;
        seen[it.key] = true; out.push(it);
      });
    });
    return out.slice(0, 60);
  }

  // Detail panel for one movie or show.
  function openDetail(it, list, index) {
    state.detailItem = it;
    var d = $("detail");
    $("dImg").src = it.img && /^https:/i.test(it.img) ? it.img : "";
    $("dImg").classList.toggle("hidden", !it.img);
    $("dImg").classList.toggle("wide", it.src === "yt" || it.src === "vimeo" || it.src === "rss");
    $("dTitle").textContent = it.t;
    $("dMeta").textContent = odMeta(it);
    $("dDesc").textContent = it.d || "";
    var acts = $("dActs"); acts.innerHTML = "";
    var eps = $("dEps"); eps.innerHTML = ""; eps.classList.add("hidden");
    if (it.src === "tubi") {
      var a = document.createElement("a");
      a.className = "btn primary"; a.target = "_blank"; a.rel = "noopener";
      a.href = "https://tubitv.com/" + (it.kind === "series" ? "series/" : "movies/") + encodeURIComponent(it.id);
      a.textContent = "Watch free on Tubi";
      acts.appendChild(a);
      var note = document.createElement("p"); note.className = "muted small"; note.textContent = "Opens on tubitv.com. On the Roku it opens in the Tubi app.";
      acts.appendChild(note);
    } else if (it.kind === "series" && it.eps) {
      var playAll = document.createElement("button"); playAll.className = "btn primary"; playAll.textContent = "Play episode 1";
      playAll.onclick = function () { playVod(it, 0); };
      acts.appendChild(playAll);
      eps.classList.remove("hidden");
      it.eps.forEach(function (ep, i) {
        var b = document.createElement("button"); b.className = "ep";
        b.innerHTML = "<span></span><span class=\"muted\"></span>";
        b.firstChild.textContent = (i + 1) + ". " + ep.t;
        b.lastChild.textContent = ep.m ? ep.m + " min" : "";
        b.onclick = function () { playVod(it, i); };
        eps.appendChild(b);
      });
    } else {
      var play = document.createElement("button"); play.className = "btn primary"; play.textContent = "Play";
      play.onclick = function () { playVod(it, 0, list, index); };
      acts.appendChild(play);
      if (it.src === "yt" || it.src === "vimeo") {
        var p = document.createElement("p"); p.className = "muted small";
        p.textContent = it.src === "yt" ? "Plays from YouTube. Some studios only allow their movies on youtube.com." : "Plays from Vimeo.";
        acts.appendChild(p);
      }
    }
    d.classList.remove("hidden");
    d.querySelector(".detail-card").scrollTop = 0;
  }
  function closeDetail() { $("detail").classList.add("hidden"); state.detailItem = null; }
  function vodEntry(it) {
    var url = it.src === "yt" ? "youtube:" + it.id : it.src === "vimeo" ? "vimeo:" + it.id : it.url;
    return { name: it.t, url: url, vod: true, sub: odMeta(it), about: it.d || "" };
  }
  // Series: the episodes become the play list (up/down = next/previous episode).
  // Movies: the rest of the row, so up/down moves to the next title.
  function playVod(it, i, list, index) {
    closeDetail();
    if (it.kind === "series" && it.eps) {
      play(it.eps.map(function (ep, n) {
        return { name: it.t + " · " + ep.t, url: ep.url, vod: true, sub: "Episode " + (n + 1) + " of " + it.eps.length + (ep.m ? " · " + ep.m + " min" : "") };
      }), i);
      return;
    }
    var pl = (list || [it]).filter(function (x) { return x.src !== "tubi" && !(x.kind === "series" && x.eps); }).map(vodEntry);
    var at = list ? pl.map(function (x) { return x.name; }).indexOf(it.t) : 0;
    play(pl, Math.max(0, at));
  }

  // ---------- Guide ----------
  function nowNext(url) {
    var items = state.guide[url];
    if (!items) return null;
    var t = Date.now() / 1000, now = null, next = null;
    for (var i = 0; i < items.length; i++) {
      var p = items[i];
      if (p[0] <= t && p[1] > t) { now = p; next = items[i + 1] || null; break; }
      if (p[0] > t) { next = p; break; }
    }
    return { now: now, next: next };
  }
  function progress(p) { var t = Date.now() / 1000; return Math.max(0, Math.min(1, (t - p[0]) / (p[1] - p[0]))); }
  function fmtTime(sec) {
    var d = new Date(sec * 1000), h = d.getHours(), m = d.getMinutes();
    return (h % 12 || 12) + ":" + (m < 10 ? "0" : "") + m + (h < 12 ? "am" : "pm");
  }
  // Rated TV-MA or R. Many programs come with no rating, so shows made for the adult pay channels count too
  // (same rule as forAdults in the Roku app; films that share a name with a series are left alone).
  var ADULT_NETS = ["HBO", "HBO Max", "STARZ", "Showtime", "Paramount+ with Showtime", "Cinemax", "Adult Swim"];
  function forAdults(p) {
    if (p.length > 3) return true;
    var show = p[1] - p[0] < 4800 ? showFor(p[2]) : null;
    return !!show && ADULT_NETS.indexOf(show.net) >= 0;
  }
  function matureNow(url) { var nn = nowNext(url); return !!(nn && nn.now && forAdults(nn.now)); }

  // ---------- Profiles and limits ----------
  function setProfiles(raw) {
    var list = [];
    (Array.isArray(raw) ? raw : []).forEach(function (p, i) {
      if (!p || !p.name) return;
      var level = String(p.level || (p.kids ? "kids" : "adult")).toLowerCase();
      list.push({ id: "c_" + p.name.toLowerCase(), name: p.name, kids: level === "kids", teen: level === "teen", color: COLORS[i % COLORS.length] });
    });
    if (!list.length) list.push({ id: "c_me", name: "Me", kids: false, teen: false, color: COLORS[0] });
    state.profiles = list;
  }
  function setTeenRules(teen) {
    try { state.teenHide = new RegExp(teen.hideNames || TEEN_HIDE, "i"); } catch (e) {}
    try { state.teenAllow = new RegExp(teen.allowNames || TEEN_ALLOW, "i"); } catch (e) {}
    state.teenHideGroups = {}; state.teenAllowNames = {};
    (teen.hideGroups || []).forEach(function (g) { state.teenHideGroups[g] = true; });
    (teen.allowChannels || []).forEach(function (n) { state.teenAllowNames[String(n).toLowerCase()] = true; });
  }
  function isTeen() { return !!(state.profile && state.profile.teen); }
  function isKids() { return !!(state.profile && state.profile.kids); }
  function teenOk(ch) {
    if (!isTeen()) return true;
    if (state.teenAllowNames[ch.name.toLowerCase()]) return true;
    if (state.mature[ch.url]) return false;
    if (state.teenHide.test(ch.name) && !state.teenAllow.test(ch.name)) return false;
    return true;
  }
  function groupAllowed(name) {
    if (name === "My channels") return false;
    if (isKids()) return state.kidsGroups.indexOf(name) >= 0;
    if (isTeen() && state.teenHideGroups[name]) return false;
    return true;
  }
  // Every channel this profile may see (for favorites, recents and search).
  function allowedSet() {
    var ok = {};
    state.groupNames.forEach(function (g) {
      if (g === "My channels" ? (isKids() || isTeen()) : !groupAllowed(g)) return;
      state.groups[g].forEach(function (ch) { if (teenOk(ch)) ok[ch.url] = ch; });
    });
    return ok;
  }

  // Everyone shares the first grown-up profile's lists, without teen limits. "showProfiles": true in
  // config.json brings back the "Who's watching?" screen, the other lists and the limits.
  function askWho() { return state.cfg.showProfiles === true; }
  function everyone() { return state.profiles.filter(function (p) { return !p.kids && !p.teen; })[0] || state.profiles[0]; }

  function renderProfiles() {
    $("whoTitle").classList.toggle("hidden", !askWho());
    $("whoBtn").classList.toggle("hidden", !askWho());
    var box = $("profileList");
    box.innerHTML = "";
    if (!askWho()) return;
    state.profiles.forEach(function (p) {
      var b = document.createElement("button");
      b.className = "profile";
      b.innerHTML = '<span class="avatar"></span><span></span>';
      b.firstChild.style.background = p.color;
      b.firstChild.textContent = initials(p.name);
      b.lastChild.textContent = p.name;
      b.onclick = function () { pickProfile(p); };
      box.appendChild(b);
    });
  }
  function initials(name) { return name.length <= 3 ? name.toUpperCase() : name.charAt(0).toUpperCase(); }

  function pickProfile(p) {
    state.profile = p;
    try { sessionStorage.setItem("htv.profile", p.id); } catch (e) {}
    $("whoCircle").style.background = p.color;
    $("whoCircle").textContent = initials(p.name);
    $("whoName").textContent = p.name;
    $("search").value = "";
    $("search").parentNode.classList.toggle("hidden", isKids());
    show("browse");
    buildCats(true);
    goHome(true);
  }

  // Home is the live guide: the category of this profile's last channel, with that channel playing
  // in the preview. Discover opens the category browser.
  function goHome(autoplay) {
    var ok = allowedSet(), last = null;
    load("recent_" + state.profile.id, []).some(function (u) {
      if (u.indexOf("youtube:") === 0 || !ok[u]) return false;
      last = u; return true;
    });
    var list = [], title = "", key = "";
    if (last) {
      state.groupNames.some(function (g) {
        if (!groupAllowed(g)) return false;
        var l = (state.groups[g] || []).filter(teenOk);
        if (l.some(function (ch) { return ch.url === last; })) {
          list = l; title = shortName(g); key = g; return true;
        }
        return false;
      });
    }
    if (!list.length) { list = urlsToChannels(favs()); title = "Favorites"; }
    if (!list.length) {
      state.groupNames.some(function (g) {
        if (!groupAllowed(g)) return false;
        list = (state.groups[g] || []).filter(teenOk); title = g; key = g; return list.length > 0;
      });
    }
    if (!list.length) return;
    var idx = 0;
    list.forEach(function (ch, i) { if (ch.url === last) idx = i; });
    homeGuide(list, title, idx, key || title);
    if (autoplay && last && !isPlaying(last)) guidePick(list, idx);
  }
  // Every category this profile can see, folders opened up (Shows: Drama, Local: Ohio...).
  var floridaTeams = /Jacksonville Jaguars|Jacksonville Jumbo Shrimp|Jacksonville Icemen|Miami Dolphins|Miami Heat|Miami Marlins|Tampa Bay Buccaneers|Tampa Bay Lightning|Tampa Bay Rays|Florida Panthers|Florida Gators|Florida State Seminoles|Orlando Magic|Orlando City SC|Inter Miami|Miami Hurricanes|UCF Knights/i;
  function schedulePicks(view) {
    var now = Date.now() / 1000, seen = new Set(), picks = [];
    state.groupNames.forEach(function (group) {
      if (!groupAllowed(group) || group === "Having trouble") return;
      if (view === "Movies Starting Soon" && group !== "Movies" && group !== "Holiday") return;
      state.groups[group].forEach(function (ch) {
        var programs = state.guide[ch.url];
        if (!programs || !teenOk(ch) || seen.has(ch.url)) return;
        var match = programs.find(function (p) {
          if (!p[2] || p[2].toLowerCase() === ch.name.toLowerCase() || (isTeen() && forAdults(p))) return false;
          if (view === "Florida Sports") return p[1] > now && p[0] < now + 86400 && floridaTeams.test(p[2]);
          if (view === "On Now") return p[0] <= now && p[1] > now;
          return view === "Movies Starting Soon" && p[0] > now && p[0] <= now + 14400 && p[1] - p[0] >= 4800;
        });
        if (match) {
          seen.add(ch.url);
          picks.push(Object.assign({}, ch, { listing: match }));
        }
      });
    });
    return picks.sort(function (a, b) { return a.listing[0] - b.listing[0]; });
  }

  function homeCats() {
    var out = [];
    if (favs().length) out.push({ title: "Favorites", favs: true });
    ["On Now", "Movies Starting Soon", "Florida Sports"].forEach(function (title) {
      out.push({ title: title, schedule: true });
    });
    state.groupNames.forEach(function (g) {
      if (!groupAllowed(g)) return;
      var f = folderFor(g);
      out.push({ title: g, short: shortName(g), name: g, folder: f && f.key, folderTitle: f && f.title });
    });
    return out;
  }
  function homeCatList(hc) {
    return hc.favs ? urlsToChannels(favs()) : (state.groups[hc.name] || []).filter(teenOk);
  }
  // The menu on the left of the home guide: pick a category to see its channels in the guide.
  function renderHomeNav(active) {
    var nav = $("cats");
    nav.innerHTML = "";
    var d = document.createElement("button"); d.className = "cat discover-cat"; d.textContent = "Discover";
    d.onclick = function () { closeMenu(); discover(); };
    nav.appendChild(d);
    var sep = document.createElement("div"); sep.className = "cat-sep"; nav.appendChild(sep);
    var cats = homeCats().filter(function (hc) { return hc.schedule || homeCatList(hc).length > 0; });
    var open = state.navOpen || (state.navOpen = {}), drawn = {};
    cats.forEach(function (hc) { if (hc.folder && hc.title === active) open[hc.folder] = true; });
    cats.forEach(function (hc) {
      if (hc.folder && !drawn[hc.folder]) {
        drawn[hc.folder] = true;
        var key = hc.folder, fb = document.createElement("button");
        fb.className = "cat folder-cat" + (open[key] ? " open" : "");
        fb.textContent = hc.folderTitle;
        fb.onclick = function () { open[key] = !open[key]; renderHomeNav(state.homeKey); };
        nav.appendChild(fb);
      }
      if (hc.folder && !open[hc.folder]) return;
      var b = document.createElement("button");
      b.className = "cat" + (hc.folder ? " sub-cat" : "") + (hc.title === active ? " active" : "");
      b.textContent = hc.folder ? hc.short : hc.title;
      b.onclick = function () {
        closeMenu();
        if (hc.schedule) {
          var picks = schedulePicks(hc.title);
          if (!picks.length) return toast("No matching listings right now.");
          return homeGuide(picks, hc.title, 0, hc.title);
        }
        // Cams have no schedule, so they open as pictures to browse instead of an empty time grid.
        if (hc.name && hc.name.indexOf("Cams: ") === 0) return openCams(hc.name);
        homeGuide(homeCatList(hc), hc.short || hc.title, 0, hc.title);
      };
      nav.appendChild(b);
      if (hc.title === active) setTimeout(function () { b.scrollIntoView({ block: "center" }); }, 0);
    });
  }
  function homeGuide(list, title, idx, key) {
    if (!list.length) return;
    state.homeKey = key || title;
    state.home = true;
    document.body.classList.add("home");
    $("search").value = "";
    state.cats.forEach(function (x) { if (x.el) x.el.classList.remove("active"); });
    state.cat = { kind: "home", title: title, list: list, schedule: !!list[0].listing };
    state.sub = null;
    state.guideSel = idx;
    renderCat();
    $("grid").parentNode.scrollTop = 0;
    var rows = document.querySelectorAll(".guide .grow:not(.ghead)");
    if (rows[idx] && idx > 3) rows[idx].scrollIntoView({ block: "center" });
    renderHomeNav(state.homeKey);
  }
  function openCams(name) {
    discover();
    var f = folderFor(name);
    var folder = f && state.cats.filter(function (c) { return c.kind === "folder" && c.key === f.key; })[0];
    if (folder) openCat(folder, name);
  }
  function discover() {
    state.home = false;
    document.body.classList.remove("home");
    buildCats(true);
  }
  function show(id) {
    ["profiles", "browse"].forEach(function (s) { $(s).classList.toggle("hidden", s !== id); });
  }

  // ---------- Categories ----------
  // config.json "folders": [{ name, groups }]; "Shows: *" takes every category starting with "Shows: ".
  function folderFor(name) {
    var unit = name.indexOf("Cams: ") === 0 ? "cams" : "channels";
    var found = null;
    (state.cfg.folders || []).some(function (f) {
      var hit = (f.groups || []).some(function (g) {
        return g === name || (g.slice(-1) === "*" && name.indexOf(g.slice(0, -1)) === 0);
      });
      if (hit) found = { key: "folder:" + f.name, title: f.name, unit: unit };
      return hit;
    });
    if (found) return found;
    if (name.indexOf("Cams: ") === 0) return { key: "Cams: ", title: "Live cams", unit: "cams" };
    if (name.indexOf("Local: ") === 0) return { key: "Local: ", title: "Local channels by state", unit: "channels" };
    if (name.indexOf("Shows: ") === 0) return { key: "Shows: ", title: "TV shows", unit: "channels" };
    return null;
  }
  function shortName(name) {
    return name.replace(/^(Shows|Cams|Local|Sports): /, "");
  }
  function buildCats(fresh) {
    var cats = [];
    cats.push({ title: "Favorites", kind: "favs" });
    cats.push({ title: "Recently watched", kind: "recent" });
    cats.push({ title: "On Demand", kind: "od" });
    if (!isKids() && !isTeen() && state.groups["My channels"]) cats.push({ title: "My channels", kind: "mine" });
    cats.push({ sep: true });
    state.groupNames.forEach(function (name) {
      if (!groupAllowed(name)) return;
      var f = folderFor(name);
      if (!f) { cats.push({ title: name, kind: "group", name: name }); return; }
      var found = cats.filter(function (c) { return c.kind === "folder" && c.key === f.key; })[0];
      if (!found) { found = { title: f.title, kind: "folder", key: f.key, unit: f.unit, subs: [] }; cats.push(found); }
      found.subs.push(name);
    });
    state.cats = cats;
    var nav = $("cats");
    nav.innerHTML = "";
    cats.forEach(function (c) {
      if (c.sep) { var s = document.createElement("div"); s.className = "cat-sep"; nav.appendChild(s); return; }
      var b = document.createElement("button");
      b.className = "cat";
      b.textContent = c.title;
      b.onclick = function () { $("search").value = ""; openCat(c); closeMenu(); };
      c.el = b;
      nav.appendChild(b);
    });
    var start = null;
    if (fresh) {
      start = favs().length ? cats[0] : cats.filter(function (c) { return c.kind === "group" || c.kind === "folder"; })[0];
    } else if (state.cat) {
      start = cats.filter(function (c) { return c.title === state.cat.title; })[0];
    }
    if (state.home && !fresh) { renderHomeNav(state.homeKey); return renderCat(true); }
    openCat(start || cats[0], fresh ? null : state.sub);
  }
  function openCat(c, sub) {
    if (state.home) { state.home = false; document.body.classList.remove("home"); }
    if (c !== state.cat) state.odShelf = null;
    state.cat = c; state.sub = sub || null;
    state.cats.forEach(function (x) { if (x.el) x.el.classList.toggle("active", x === c); });
    renderCat();
    $("grid").parentNode.scrollTop = 0;
  }
  function urlsToChannels(urls) {
    var ok = allowedSet();
    return urls.map(function (u) { return ok[u]; }).filter(Boolean);
  }
  function channelsFor(c) {
    if (c.kind === "home") return c.schedule ? schedulePicks(c.title) : c.list;
    if (c.kind === "favs") return urlsToChannels(favs());
    if (c.kind === "recent") return urlsToChannels(load("recent_" + state.profile.id, []));
    if (c.kind === "mine") return state.groups["My channels"] || [];
    if (c.kind === "group") return (state.groups[c.name] || []).filter(teenOk);
    return [];
  }

  function renderCat(keepScroll) {
    var c = state.cat, grid = $("grid"), q = $("search").value.trim();
    if (!c && !q) return;
    var scroller = grid.parentNode, top = scroller.scrollTop;
    grid.innerHTML = "";
    $("empty").classList.add("hidden");
    $("backBtn").classList.add("hidden");
    var frag = document.createDocumentFragment(), list, title, count;

    if (q) {
      list = searchChannels(q);
      var vods = searchOnDemand(q.toLowerCase());
      title = 'Search: "' + q + '"';
      count = list.length + (list.length === 1 ? " channel" : " channels") + (vods.length ? " · " + vods.length + " on demand" : "");
      emptyText("Nothing matches that. Try fewer letters.", !list.length && !vods.length);
      if (vods.length) {
        var vh = document.createElement("h3"); vh.className = "od-sub"; vh.textContent = "On Demand";
        frag.appendChild(vh);
        var vg = document.createElement("div"); vg.className = "grid posters od-results";
        vods.forEach(function (it, i) { vg.appendChild(posterTile(it, vods, i)); });
        frag.appendChild(vg);
      }
    } else if (c.kind === "od") {
      list = null;
      title = renderOnDemand(frag);
      count = $("sectionCount").textContent;
    } else if (c.kind === "folder" && !state.sub) {
      title = c.title;
      var subs = c.subs.filter(function (n) { return (state.groups[n] || []).some(teenOk); });
      count = subs.length + " groups";
      subs.forEach(function (n) { frag.appendChild(folderTile(c, n)); });
      list = null;
    } else {
      var name = state.sub || null;
      list = name ? (state.groups[name] || []).filter(teenOk) : channelsFor(c);
      title = name ? shortName(name) : c.title;
      if (name) $("backBtn").classList.remove("hidden");
      count = list.length.toLocaleString() + ((name || "").indexOf("Cams: ") === 0 || c.unit === "cams" ? (list.length === 1 ? " cam" : " cams") : (list.length === 1 ? " channel" : " channels"));
      if (c.schedule) emptyText("No matching listings right now.", !list.length);
      if (c.kind === "favs") emptyText("No favorites yet. Open a channel and tap the star to add it here.", !list.length);
      if (c.kind === "recent") emptyText("Channels you watch will show up here.", !list.length);
    }
    $("sectionTitle").textContent = title;
    $("sectionCount").textContent = count;
    // On Demand rows and mixed search results stack their own grids inside this one.
    var stack = (c && c.kind === "od" && !q) || frag.childNodes.length > 0 && !!q;
    grid.classList.toggle("stack", stack);
    var guideMode = !stack && !!list && list.length > 0 && (state.view === "guide" || (c && c.kind === "home" && !q));
    grid.classList.toggle("guide-mode", guideMode);
    $("viewTiles").classList.toggle("on", !guideMode && state.view !== "guide");
    $("viewGuide").classList.toggle("on", state.view === "guide");
    if (list) {
      state.shown = list;
      var into = frag;
      if (stack && list.length) {
        into = document.createElement("div"); into.className = "grid";
        var h = document.createElement("h3"); h.className = "od-sub"; h.textContent = "Channels";
        frag.appendChild(h); frag.appendChild(into);
      }
      if (guideMode) frag.appendChild(guideView(list));
      else list.forEach(function (ch, i) { into.appendChild(channelTile(ch, i)); });
    }
    grid.appendChild(frag);
    if (keepScroll) scroller.scrollTop = top;
    dockMini();
  }

  // ---------- Live guide view: channel rows across the next two hours, with a preview on top ----------
  var SPAN = 7200;
  function pct(x) { return (Math.max(0, Math.min(1, x)) * 100).toFixed(3) + "%"; }
  function guideView(list) {
    var now = Date.now() / 1000, ws = Math.floor(now / 1800) * 1800, we = ws + SPAN;
    var wrap = document.createElement("div"); wrap.className = "guide";
    var top = document.createElement("div"); top.className = "gtop";
    top.innerHTML = '<div class="ginfo"><div id="gName" class="gname"></div><div id="gNow" class="gnow"></div>' +
      '<div class="ptrack"><div id="gProg"></div></div><div id="gNext" class="gnext muted"></div><div id="gAbout" class="gabout muted"></div></div>' +
      '<img id="gPoster" class="gposter hidden" alt="" referrerpolicy="no-referrer">' +
      '<div id="previewSlot" class="pslot"><span id="pslotMsg"></span></div>';
    wrap.appendChild(top);
    var head = document.createElement("div"); head.className = "grow ghead";
    var times = "";
    for (var k = 0; k < 4; k++) times += '<span style="left:' + (k * 25) + '%">' + fmtTime(ws + k * 1800) + "</span>";
    head.innerHTML = '<div class="gch muted">Channels</div><div class="gprogs gtimes">' + times + "</div>";
    if (list.length && list[0].listing) head.lastChild.textContent = "Program and start time · Select to watch the channel live";
    wrap.appendChild(head);
    var playingUrl = !$("player").classList.contains("hidden") && state.playList[state.playIndex] ? state.playList[state.playIndex].url : "";
    if (state.guideSel == null || state.guideSel >= list.length) state.guideSel = 0;
    list.forEach(function (ch, i) {
      var row = document.createElement("button"); row.className = "grow";
      if (ch.url === playingUrl) { row.classList.add("playing"); state.guideSel = i; }
      var c = document.createElement("div"); c.className = "gch";
      if (ch.logo && /^https:/i.test(ch.logo)) {
        var img = document.createElement("img"); img.loading = "lazy"; img.alt = ""; img.referrerPolicy = "no-referrer"; img.src = ch.logo;
        img.onerror = function () { img.remove(); };
        c.appendChild(img);
      }
      var nm = document.createElement("span"); nm.textContent = ch.name; c.appendChild(nm);
      if (isFav(ch.url)) { var f = document.createElement("span"); f.className = "fav"; f.textContent = "★"; c.appendChild(f); }
      row.appendChild(c);
      var progs = document.createElement("div"); progs.className = "gprogs";
      if (ch.listing) {
        var pick = document.createElement("div");
        pick.className = "gp air";
        pick.style.width = "100%";
        pick.textContent = fmtTime(ch.listing[0]) + " · " + ch.listing[2];
        if (ch.listing[0] <= now) pick.style.borderImage = "linear-gradient(to right, var(--accent) " + pct(progress(ch.listing)) + ", transparent 0) 1";
        if (ch.listing[0] <= now) pick.style.borderBottom = "3px solid";
        progs.appendChild(pick);
        row.appendChild(progs);
        row.onclick = function () { guidePick(list, i); };
        wrap.appendChild(row);
        return;
      }
      var shown = 0;
      (state.guide[ch.url] || []).forEach(function (p) {
        if (p[1] <= ws || p[0] >= we) return;
        var a = Math.max(p[0], ws), b = Math.min(p[1], we);
        var d = document.createElement("div"); d.className = "gp" + (p[0] <= now && p[1] > now ? " air" : "");
        d.style.left = pct((a - ws) / SPAN); d.style.width = "calc(" + pct((b - a) / SPAN) + " - 4px)";
        d.textContent = p[2]; d.title = fmtTime(p[0]) + " " + p[2];
        progs.appendChild(d); shown++;
      });
      if (!shown) {
        var d = document.createElement("div"); d.className = "gp none";
        d.style.left = "0"; d.style.width = "calc(100% - 4px)";
        d.textContent = ch.url.indexOf("youtube:") === 0 ? "Live on YouTube" : (aboutOf(ch.url) || "Live channel (no listings)");
        progs.appendChild(d);
      }
      var line = document.createElement("div"); line.className = "gline"; line.style.left = pct((now - ws) / SPAN);
      progs.appendChild(line);
      row.appendChild(progs);
      row.onclick = function () { guidePick(list, i); };
      wrap.appendChild(row);
    });
    setTimeout(function () { showGuideInfo(list[state.guideSel]); markGuideSel(); }, 0);
    return wrap;
  }
  function markGuideSel() {
    var rows = document.querySelectorAll(".guide .grow:not(.ghead)");
    rows.forEach(function (r, i) { r.classList.toggle("sel", i === state.guideSel); });
  }
  function showGuideInfo(ch) {
    if (!ch || !$("gName")) return;
    $("gName").textContent = ch.name;
    var nn = nowNext(ch.url);
    $("gNow").textContent = nn && nn.now ? nn.now[2] + "  ·  " + fmtTime(nn.now[0]) + " - " + fmtTime(nn.now[1]) : "Live";
    $("gProg").parentNode.classList.toggle("hidden", !(nn && nn.now));
    if (nn && nn.now) $("gProg").style.width = (progress(nn.now) * 100).toFixed(1) + "%";
    $("gNext").textContent = nn && nn.next ? "Next: " + fmtTime(nn.next[0]) + " " + nn.next[2] : "";
    var text = aboutOf(ch.url), show = nn && nn.now ? showFor(nn.now[2]) : null, poster = $("gPoster");
    if (show) {
      var meta = [show.y, show.net, show.g && show.g[0]].filter(Boolean).join(" · ");
      text = (meta ? meta + "   " : "") + (show.s || text);
    }
    $("gAbout").textContent = text;
    if (show && show.img && /^https:/i.test(show.img)) { poster.onerror = function () { poster.classList.add("hidden"); }; poster.src = show.img; poster.classList.remove("hidden"); }
    else { poster.classList.add("hidden"); poster.removeAttribute("src"); }
    var msg = $("pslotMsg");
    if (msg) msg.textContent = state.previewMsg || (isMini() ? "" : "Pick a channel to watch it here");
  }
  // First tap previews a channel in the box at the top; tapping the playing one goes full screen.
  function guidePick(list, i) {
    var ch = list[i];
    state.guideSel = i; state.previewMsg = "";
    markGuideSel(); showGuideInfo(ch);
    if (isMini() && isPlaying(ch.url)) return expand();
    if (ch.url.indexOf("youtube:") === 0) return play(list, i);
    state.playList = list;
    $("player").classList.remove("hidden");
    setMini(true);
    startChannel(i);
    document.querySelectorAll(".guide .grow.playing").forEach(function (r) { r.classList.remove("playing"); });
    var rows = document.querySelectorAll(".guide .grow:not(.ghead)");
    if (rows[i]) rows[i].classList.add("playing");
    dockMini();
  }
  // In the guide view the small player sits in the preview box instead of the corner.
  function dockMini() {
    var pl = $("player"), slot = $("previewSlot");
    var dock = isMini() && slot && !$("browse").classList.contains("hidden");
    pl.classList.toggle("docked", !!dock);
    if (!dock) { pl.style.left = pl.style.top = pl.style.width = pl.style.height = ""; return; }
    var r = slot.getBoundingClientRect();
    pl.style.left = r.left + "px"; pl.style.top = r.top + "px"; pl.style.width = r.width + "px"; pl.style.height = r.height + "px";
  }
  window.addEventListener("resize", dockMini);
  document.querySelector(".content").addEventListener("scroll", function () { if (isMini()) dockMini(); }, { passive: true });
  function setView(v) { state.view = v; save("view", v); renderCat(true); }
  function emptyText(text, on) { $("empty").textContent = text; $("empty").classList.toggle("hidden", !on); }

  function searchChannels(q) {
    q = q.toLowerCase();
    var ok = allowedSet(), byName = [], byShow = [];
    Object.keys(ok).forEach(function (u) {
      var ch = ok[u];
      if (ch.name.toLowerCase().indexOf(q) >= 0) byName.push(ch);
      else {
        var nn = nowNext(u);
        if (nn && nn.now && nn.now[2].toLowerCase().indexOf(q) >= 0) byShow.push(ch);
      }
    });
    byName.sort(function (a, b) {
      var as = a.name.toLowerCase().indexOf(q) === 0 ? 0 : 1, bs = b.name.toLowerCase().indexOf(q) === 0 ? 0 : 1;
      return as - bs || a.name.localeCompare(b.name);
    });
    return byName.concat(byShow).slice(0, 400);
  }

  function folderTile(c, name) {
    var n = (state.groups[name] || []).filter(teenOk).length;
    var b = document.createElement("button");
    b.className = "tile folder";
    b.innerHTML = '<div class="box"><div class="label"></div></div><div class="name"></div><div class="now"></div>';
    b.querySelector(".label").textContent = shortName(name);
    b.querySelector(".name").textContent = shortName(name);
    b.querySelector(".now").textContent = n + " " + (name.indexOf("Cams: ") === 0 ? "cams" : "channels");
    b.onclick = function () { openCat(c, name); };
    return b;
  }

  function channelTile(ch, i) {
    var b = document.createElement("button");
    var yt = ch.url.indexOf("youtube:") === 0;
    b.className = "tile" + (isBad(ch.url) ? " weak" : "");
    var box = document.createElement("div");
    box.className = "box";
    var label = document.createElement("div");
    label.className = "label";
    label.textContent = ch.name;
    if (ch.logo && /^https:/i.test(ch.logo)) {
      var img = document.createElement("img");
      img.loading = "lazy"; img.decoding = "async"; img.alt = ""; img.referrerPolicy = "no-referrer";
      img.className = yt ? "thumb" : "logo";
      img.src = ch.logo;
      img.onerror = function () { img.replaceWith(label); var s = box.querySelector(".shade"); if (s) s.remove(); };
      box.appendChild(img);
      if (yt) { var sh = document.createElement("div"); sh.className = "shade"; box.appendChild(sh); }
    } else {
      box.appendChild(label);
    }
    if (yt) { var live = document.createElement("span"); live.className = "live"; live.textContent = "LIVE"; box.appendChild(live); }
    var nn = nowNext(ch.url), nowText = "";
    if (nn && nn.now) {
      nowText = nn.now[2];
      var tr = document.createElement("div"); tr.className = "track";
      var bar = document.createElement("div"); bar.style.width = (progress(nn.now) * 100).toFixed(1) + "%";
      tr.appendChild(bar); box.appendChild(tr);
    }
    if (isFav(ch.url)) { var f = document.createElement("span"); f.className = "fav"; f.textContent = "★"; box.appendChild(f); }
    var nm = document.createElement("div"); nm.className = "name"; nm.textContent = ch.name;
    var nw = document.createElement("div"); nw.className = "now"; nw.textContent = nowText;
    b.appendChild(box); b.appendChild(nm); b.appendChild(nw);
    var about = aboutOf(ch.url);
    if (about) { var ab = document.createElement("div"); ab.className = "about"; ab.textContent = about; b.appendChild(ab); }
    if (isPlaying(ch.url)) b.classList.add("playing");
    b.title = ch.name + (nowText ? " · Now: " + nowText : "") + (about ? "\n" + about : "");
    b.onclick = function () { play(state.shown.slice(), i); };
    return b;
  }

  // ---------- Player ----------
  var video = $("video");

  function isMini() { return $("player").classList.contains("mini"); }
  function isPlaying(url) {
    var ch = state.playList && state.playList[state.playIndex];
    return !!ch && ch.url === url && !$("player").classList.contains("hidden");
  }

  function play(list, index) {
    // Tapping the channel that's already playing in the corner just makes it big again.
    if (isMini() && list[index] && isPlaying(list[index].url)) { state.playList = list; state.playIndex = index; return expand(); }
    state.playList = list;
    if ($("player").classList.contains("hidden") || isMini()) {
      $("player").classList.remove("hidden");
      setMini(false);
      history.pushState({ player: true }, "");
    }
    startChannel(index);
  }

  // Back while watching keeps the channel playing in a small window in the corner while you browse.
  function setMini(on) {
    $("player").classList.toggle("mini", on);
    document.body.classList.toggle("has-mini", on);
    video.controls = !on;
    if (!on) dockMini();
  }
  function minimize(fromHistory) {
    if (document.fullscreenElement) document.exitFullscreen().catch(function () {});
    if (!$("failBox").classList.contains("hidden")) return closePlayer(fromHistory);
    setMini(true);
    $("player").classList.remove("idle");
    if (!fromHistory && history.state && history.state.player) history.back();
    renderCat(true);
  }
  function expand() {
    setMini(false);
    history.pushState({ player: true }, "");
    updatePlayerInfo();
    wakeBar();
  }

  function stopPlayback() {
    clearTimeout(state.startTimer);
    if (state.hls) { state.hls.destroy(); state.hls = null; }
    video.onerror = null; video.onplaying = null; video.onwaiting = null;
    video.pause();
    video.removeAttribute("src");
    video.load();
    $("ytBox").innerHTML = "";
    $("ytBox").classList.add("hidden");
    $("failBox").classList.add("hidden");
    $("spinner").classList.add("hidden");
    $("ytOpen").classList.add("hidden");
  }

  function startChannel(index) {
    stopPlayback();
    var ch = state.playList[index];
    if (!ch) return;
    state.playIndex = index;
    updatePlayerInfo();
    wakeBar();
    if ("mediaSession" in navigator) {
      try { navigator.mediaSession.metadata = new MediaMetadata({ title: ch.name, artist: "HedrickTV" }); } catch (e) {}
    }
    if (!ch.vod && isTeen() && matureNow(ch.url)) {
      return fail(what() + " isn't available right now", "Try another one.", false);
    }
    if (!ch.vod) addRecent(ch.url);

    if (ch.url.indexOf("youtube:") === 0) return playYouTube(ch.url.slice(8));
    if (ch.url.indexOf("vimeo:") === 0) return playVimeo(ch.url.slice(6));
    var backups = !ch.vod && state.backups[ch.url];
    var feeds = [ch.url];
    if (Array.isArray(backups)) {
      backups.forEach(function (url) {
        if (typeof url === "string" && /^https:\/\//i.test(url) && feeds.indexOf(url) < 0) feeds.push(url);
      });
    }
    function attempt(index) {
      var url = feeds[index];
      function nextFeed() {
        if (index + 1 >= feeds.length) return false;
        stopPlayback();
        if (isTeen() && matureNow(ch.url)) {
          fail(what() + " isn't available right now", "Try another one.", false);
        } else {
          attempt(index + 1);
        }
        return true;
      }
      playFeed(ch, url, nextFeed);
    }
    attempt(0);
  }

  function playFeed(ch, url, nextFeed) {
    if (/^http:/i.test(url) && location.protocol === "https:") {
      if (nextFeed()) return;
      markBad(ch.url, true);
      return fail(what() + " won't play in a web browser", "It may still work on the Roku.", false);
    }
    video.classList.remove("hidden");
    $("spinner").classList.remove("hidden");
    var appleNative = video.canPlayType("application/vnd.apple.mpegurl") && /Apple/.test(navigator.vendor || "");
    var isHls = /\.m3u8(\?|$)/i.test(url) || !/\.(mp4|webm|mov)(\?|$)/i.test(url);

    state.startTimer = setTimeout(function () {
      if (nextFeed()) return;
      markBad(ch.url, true);
      fail(what() + " isn't starting", "It may be down right now, or it may only play on the Roku.", true);
    }, START_TIMEOUT);

    video.onplaying = function () {
      clearTimeout(state.startTimer);
      $("spinner").classList.add("hidden");
      markBad(ch.url, false);
    };
    video.onwaiting = function () { $("spinner").classList.remove("hidden"); };

    if (isHls && !appleNative && window.Hls && Hls.isSupported()) {
      var hls = new Hls({ enableWorker: true, lowLatencyMode: false, backBufferLength: 30, manifestLoadingMaxRetry: 2, levelLoadingMaxRetry: 2 });
      state.hls = hls;
      var recovered = false;
      hls.on(Hls.Events.ERROR, function (ev, data) {
        if (!data.fatal || state.hls !== hls) return;
        if (data.type === Hls.ErrorTypes.MEDIA_ERROR && !recovered) { recovered = true; hls.recoverMediaError(); return; }
        // Blocked by the stream's server (CORS) or gone. Some browsers can still play it on their own.
        hls.destroy(); state.hls = null;
        if (video.canPlayType("application/vnd.apple.mpegurl")) return playNative(viaHelper(url), ch, nextFeed);
        if (nextFeed()) return;
        clearTimeout(state.startTimer);
        markBad(ch.url, true);
        fail(what() + " won't play in a web browser", data.type === Hls.ErrorTypes.NETWORK_ERROR
          ? "The channel's owner only allows it in their own apps, or it's down right now. It may still work on the Roku."
          : "Its video format isn't supported here. It may still work on the Roku.", true);
      });
      hls.loadSource(viaHelper(url));
      hls.attachMedia(video);
      hls.on(Hls.Events.MANIFEST_PARSED, function () { tryPlay(); });
    } else {
      // iPhone, iPad and Safari: use the helper here too, then the plain link if that fails.
      playNative(viaHelper(url), ch, nextFeed, url);
    }
  }

  function playNative(url, ch, nextFeed, backup) {
    video.onerror = function () {
      if (backup && backup !== url) return playNative(backup, ch, nextFeed);
      if (nextFeed()) return;
      clearTimeout(state.startTimer);
      markBad(ch.url, true);
      fail(what() + " won't play in a web browser", "It may be down right now, or it may only play on the Roku.", true);
    };
    video.src = url;
    tryPlay();
  }

  function tryPlay() {
    var p = video.play();
    if (p && p.catch) p.catch(function (e) {
      if (e && e.name === "NotAllowedError") {
        // The browser wants a tap before playing sound. Start muted; the user can unmute.
        video.muted = true;
        video.play().catch(function () {});
        toast("Tap the speaker to turn the sound on");
      }
    });
  }

  function playYouTube(id) {
    video.classList.add("hidden");
    var box = $("ytBox");
    box.classList.remove("hidden");
    var link = $("ytOpen");
    link.textContent = "Open in YouTube";
    link.href = "https://www.youtube.com/watch?v=" + encodeURIComponent(id);
    link.classList.remove("hidden");
    var f = document.createElement("iframe");
    f.allow = "autoplay; encrypted-media; picture-in-picture; fullscreen";
    f.allowFullscreen = true;
    f.referrerPolicy = "strict-origin-when-cross-origin";
    f.src = "https://www.youtube-nocookie.com/embed/" + encodeURIComponent(id) +
      "?autoplay=1&playsinline=1&rel=0&enablejsapi=1&origin=" + encodeURIComponent(location.origin);
    f.onload = function () {
      try {
        f.contentWindow.postMessage(JSON.stringify({ event: "listening", id: 1, channel: "widget" }), "*");
        f.contentWindow.postMessage(JSON.stringify({ event: "command", func: "addEventListener", args: ["onError"], id: 1, channel: "widget" }), "*");
      } catch (e) {}
    };
    box.appendChild(f);
  }
  function playVimeo(id) {
    video.classList.add("hidden");
    var parts = id.split(":"), box = $("ytBox");
    box.classList.remove("hidden");
    var link = $("ytOpen");
    link.href = "https://vimeo.com/" + encodeURIComponent(parts[0]) + (parts[1] ? "/" + encodeURIComponent(parts[1]) : "");
    link.textContent = "Open in Vimeo";
    link.classList.remove("hidden");
    var f = document.createElement("iframe");
    f.allow = "autoplay; fullscreen; picture-in-picture";
    f.allowFullscreen = true;
    f.src = "https://player.vimeo.com/video/" + encodeURIComponent(parts[0]) + "?autoplay=1&dnt=1" + (parts[1] ? "&h=" + encodeURIComponent(parts[1]) : "");
    box.appendChild(f);
  }

  // YouTube tells the page when a video can't be shown inside another site.
  window.addEventListener("message", function (e) {
    if (!/youtube(-nocookie)?\.com$/.test((e.origin || "").replace(/^https:\/\/(www\.)?/, ""))) return;
    var d; try { d = typeof e.data === "string" ? JSON.parse(e.data) : e.data; } catch (x) { return; }
    if (!d) return;
    var code = d.event === "onError" ? d.info : (d.info && d.info.errorCode);
    if (code) {
      $("ytBox").innerHTML = "";
      fail("This one only plays on YouTube", "Its owner doesn't allow it inside other sites. Tap \"Open in YouTube\" to watch it there.", false);
    }
  });

  function what() {
    var ch = state.playList[state.playIndex];
    return ch && ch.vod ? "This video" : "This channel";
  }
  function fail(title, text, canRetry) {
    clearTimeout(state.startTimer);
    if (isMini()) {
      var inGuide = !!$("previewSlot");
      if (inGuide) state.previewMsg = title + ".";
      closePlayer(true);
      if (!inGuide) toast(title);
      return;
    }
    $("spinner").classList.add("hidden");
    video.classList.add("hidden");
    $("failTitle").textContent = title;
    $("failText").textContent = text;
    $("failRetry").classList.toggle("hidden", !canRetry);
    $("failBox").classList.remove("hidden");
    $("player").classList.remove("idle");
  }

  function zap(step) {
    var list = state.playList, n = list.length;
    if (!n) return;
    var i = state.playIndex;
    for (var tries = 0; tries < n; tries++) {
      i = (i + step + n) % n;
      var u = list[i].url;
      if (!isBad(u) && !(isTeen() && matureNow(u))) break;
    }
    startChannel(i);
  }

  function updatePlayerInfo() {
    var ch = state.playList[state.playIndex];
    if (!ch || $("player").classList.contains("hidden")) return;
    $("pName").textContent = ch.name;
    $("pFav").classList.toggle("hidden", !!ch.vod);
    if (ch.vod) {
      $("pNow").textContent = ch.sub || "";
      $("pProg").parentNode.classList.add("hidden");
      $("pNext").textContent = state.playList[state.playIndex + 1] ? "Next: " + state.playList[state.playIndex + 1].name : "";
      $("pAbout").textContent = ch.about || "";
      return;
    }
    var nn = nowNext(ch.url);
    if (nn && nn.now) {
      var left = Math.max(1, Math.round((nn.now[1] - Date.now() / 1000) / 60));
      $("pNow").textContent = "Now: " + nn.now[2] + " (" + left + " min left)";
      $("pProg").style.width = (progress(nn.now) * 100).toFixed(1) + "%";
      $("pProg").parentNode.classList.remove("hidden");
    } else {
      $("pNow").textContent = ch.url.indexOf("youtube:") === 0 ? "Live on YouTube" : "";
      $("pProg").parentNode.classList.add("hidden");
    }
    $("pNext").textContent = nn && nn.next ? "Next: " + fmtTime(nn.next[0]) + " " + nn.next[2] : "";
    $("pAbout").textContent = aboutOf(ch.url);
    $("pFav").classList.toggle("on", isFav(ch.url));
  }

  function closePlayer(fromHistory) {
    stopPlayback();
    video.muted = false;
    if (isMini()) fromHistory = true;   // the corner player has no history entry of its own
    setMini(false);
    $("player").classList.add("hidden");
    if (document.fullscreenElement) document.exitFullscreen().catch(function () {});
    if (!fromHistory && history.state && history.state.player) history.back();
    renderCat(true);
  }

  // Teen profiles: re-check the rating every 2 minutes while watching.
  setInterval(function () {
    if (!isTeen() || $("player").classList.contains("hidden")) return;
    var ch = state.playList[state.playIndex];
    if (ch && matureNow(ch.url) && $("failBox").classList.contains("hidden")) {
      stopPlayback();
      fail(what() + " isn't available right now", "Try another one.", false);
    }
  }, 120000);

  // The top bar fades away while watching; any touch or mouse move brings it back.
  var idleTimer = 0;
  function wakeBar() {
    $("player").classList.remove("idle");
    clearTimeout(idleTimer);
    idleTimer = setTimeout(function () {
      // YouTube's player catches the mouse, so the bar stays put for YouTube channels.
      if ($("failBox").classList.contains("hidden") && $("ytBox").classList.contains("hidden")) $("player").classList.add("idle");
    }, 4000);
  }
  ["mousemove", "touchstart", "click"].forEach(function (ev) { $("player").addEventListener(ev, wakeBar, { passive: true }); });

  // ---------- Small things ----------
  var toastTimer = 0;
  function toast(text) {
    var t = $("toast");
    t.textContent = text; t.classList.remove("hidden");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.classList.add("hidden"); }, 2600);
  }
  function updateClock() {
    var d = new Date(), h = d.getHours(), m = d.getMinutes();
    $("clock").textContent = (h % 12 || 12) + ":" + (m < 10 ? "0" : "") + m + " " + (h < 12 ? "AM" : "PM");
  }
  function closeMenu() { $("cats").classList.remove("open"); $("scrim").classList.add("hidden"); }

  // ---------- Wiring ----------
  $("whoBtn").onclick = function () { show("profiles"); };
  $("menuBtn").onclick = function () { $("cats").classList.add("open"); $("scrim").classList.remove("hidden"); };
  $("scrim").onclick = closeMenu;
  $("backBtn").onclick = function () {
    if (state.cat && state.cat.kind === "od") { state.odShelf = null; renderCat(); return; }
    openCat(state.cat, null);
  };
  $("dClose").onclick = closeDetail;
  $("detail").onclick = function (e) { if (e.target === $("detail")) closeDetail(); };
  state.view = load("view", "tiles");
  $("discoverBtn").onclick = discover;
  $("homeBtn").onclick = function () { goHome(false); };
  $("viewTiles").onclick = function () { setView("tiles"); };
  $("viewGuide").onclick = function () { setView("guide"); };
  $("closePlayer").onclick = function () { minimize(false); };
  $("miniExpand").onclick = function (e) { e.stopPropagation(); expand(); };
  $("miniClose").onclick = function (e) { e.stopPropagation(); closePlayer(true); renderCat(true); };
  $("stage").addEventListener("click", function () { if (isMini()) expand(); });
  $("pPrev").onclick = function () { zap(-1); };
  $("pNextCh").onclick = function () { zap(1); };
  $("failNext").onclick = function () { zap(1); };
  $("failRetry").onclick = function () { markBad(state.playList[state.playIndex].url, false); startChannel(state.playIndex); };
  $("pFav").onclick = function () {
    var ch = state.playList[state.playIndex]; if (!ch) return;
    var added = toggleFav(ch.url);
    $("pFav").classList.toggle("on", added);
    toast(added ? "Added to Favorites" : "Removed from Favorites");
  };
  var searchTimer = 0;
  $("search").addEventListener("input", function () {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(function () {
      if (!$("search").value.trim()) { openCat(state.cat, state.sub); return; }
      state.cats.forEach(function (x) { if (x.el) x.el.classList.remove("active"); });
      renderCat();
      $("grid").parentNode.scrollTop = 0;
    }, 180);
  });
  $("search").addEventListener("keydown", function (e) { if (e.key === "Enter") $("search").blur(); });

  window.addEventListener("popstate", function () {
    if (!$("player").classList.contains("hidden") && !isMini()) minimize(true);
  });
  document.addEventListener("keydown", function (e) {
    if ($("player").classList.contains("hidden") || isMini()) {
      if (e.key === "Escape" && state.detailItem) { closeDetail(); return; }
      if (e.key === "Escape" && isMini()) { closePlayer(true); renderCat(true); return; }
      if (e.key === "/" && document.activeElement !== $("search") && !isKids()) { e.preventDefault(); $("search").focus(); }
      return;
    }
    if (e.key === "Escape" || e.key === "Backspace") { e.preventDefault(); minimize(false); }
    else if (e.key === "ArrowUp" || e.key === "PageUp") { e.preventDefault(); zap(-1); }
    else if (e.key === "ArrowDown" || e.key === "PageDown") { e.preventDefault(); zap(1); }
    else if (e.key === "f" || e.key === "F") {
      var el = $("stage");
      if (document.fullscreenElement) document.exitFullscreen(); else if (el.requestFullscreen) el.requestFullscreen().catch(function () {});
    } else if (e.key === "*" || e.key === "s") { $("pFav").click(); }
    wakeBar();
  });

  updateClock();
  setInterval(updateClock, 15000);
  setInterval(function () {
    if (state.home && state.cat && state.cat.schedule && !$("search").value && ($("player").classList.contains("hidden") || isMini())) renderCat(true);
  }, 60000);
  setInterval(function () { loadGuide(); }, 30 * 60000);
  // Re-check the channel list now and then (the Roku uses refreshHours from config.json too).
  var lastLoad = Date.now();
  document.addEventListener("visibilitychange", function () {
    var hours = Number(state.cfg.refreshHours) || 12;
    if (document.visibilityState === "visible" && Date.now() - lastLoad > hours * 3600e3) {
      lastLoad = Date.now();
      loadAll().then(function () { if (state.profile) buildCats(false); loadOnDemand(); return loadGuide(); });
    } else if (document.visibilityState === "visible") {
      if (state.profile && ($("player").classList.contains("hidden") || isMini())) renderCat(true);
    }
  });

  if ("serviceWorker" in navigator && location.protocol === "https:") {
    navigator.serviceWorker.register("sw.js").catch(function () {});
  }

  loadAll().then(function () {
    renderProfiles();
    $("loadNote").textContent = state.total ? state.total.toLocaleString() + " channels" : "Couldn't load the channel list. Check your connection and reload.";
    var last = null;
    try { last = sessionStorage.getItem("htv.profile"); } catch (e) {}
    var p = state.profiles.filter(function (x) { return x.id === last; })[0];
    // With no channels, stay here: the note says what went wrong.
    if (!askWho()) p = state.total ? everyone() : null;
    if (p) pickProfile(p);
    loadOnDemand();
    return loadGuide();
  });
})();
