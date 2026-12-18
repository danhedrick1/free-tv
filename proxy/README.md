# HedrickTV helper

A tiny Vercel function (`api/hls.js`) that passes along the playlist files of free Pluto TV, Samsung TV Plus
and Roku Channel links (jmp2.uk), which those services won't hand to other websites. Video still loads
directly from their servers. Only jmp2.uk and pluto.tv links are accepted, and only for the HedrickTV web app.

Deployed as its own Vercel project with Root Directory `proxy`. The web app's `docs/app.js` has its address in `HELPER_URL`.

## Not depending on jmp2.uk

jmp2.uk has started refusing or stalling requests, so the helper now goes around it where it can:
- Pluto TV links (`plu-<id>`) are opened the way Pluto's own website does it: a viewing session from
  `boot.pluto.tv` (kept for 4 hours), then the channel's address on Pluto's servers.
- Samsung TV Plus and Roku links (`stvp-`, `rok-`) are looked up in `direct.json` in the repo, which the
  twice-daily list build writes (`scripts/direct.py`). Most Samsung channels turn out to be Pluto-hosted;
  Roku's go straight to Roku's servers.
- Anything not covered still goes through jmp2.uk as before.
