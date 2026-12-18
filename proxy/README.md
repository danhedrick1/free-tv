# HedrickTV helper

A tiny Vercel function (`api/hls.js`) that passes along the playlist files of free Pluto TV, Samsung TV Plus
and Roku Channel links (jmp2.uk), which those services won't hand to other websites. Video still loads
directly from their servers. Only jmp2.uk and pluto.tv links are accepted, and only for the HedrickTV web app.

Deployed as its own Vercel project with Root Directory `proxy`. The web app's `docs/app.js` has its address in `HELPER_URL`.
