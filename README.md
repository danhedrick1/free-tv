# Free TV

The channel list and settings my Roku "Free TV" app loads every time it opens.

- `channels.m3u` (on the `channels` branch): the channel list. Rebuilt every day by GitHub Actions (`.github/workflows/update.yml`) from iptv-org, The Roku Channel, Pluto TV, Samsung TV Plus, Tubi and Free-TV/IPTV, keeping only free, legitimate streams (see `scripts/`).
- `my-channels.m3u`: your own channels. They show under "My channels" in the app and survive any reinstall. Edit with the pencil icon; the Roku web page has a box you can copy from.
- `config.json`: app settings you can edit right on GitHub (pencil icon):
  - `notice`: a line of text shown at the top of the app.
  - `playlists`: the lists to load. Add more `{ "url": "..." }` entries; add `"group": "Name"` to put a list in one category.
  - `loopPlaylists`: our own looping channels (needs Roku app 4.0 or later; older versions ignore it).
  - `firstGroups`: categories to show at the top, in order.
  - `folders`: categories shown together under one name, e.g. `{ "name": "Sports", "groups": ["Sports", "Sports: *"] }` (`*` takes every category starting with that text).
  - `hideGroups`: categories to hide, e.g. `["Kids", "Music"]`.
  - `refreshHours`: how often the app re-checks while it stays open.

Changes reach the Roku the next time the app opens.

## Watch in a web browser (HedrickTV web)

The `docs/` folder is a web version of the Roku app for phones and computers (Chrome, Safari, Edge):
https://danhedrick1.github.io/free-tv/

- It reads the same `config.json`, channel lists and guide as the Roku, so changes here show up in both.
- Favorites and recently watched are saved in each browser.
- Everyone shares one set of lists. To bring back the "Who's watching?" screen, separate lists and the teen limits, set `showProfiles` to `true` in `config.json`.
- Add it to your home screen: on iPhone tap Share, then "Add to Home Screen"; on Android or Windows Chrome use the menu's "Install app" or "Add to Home screen".
- Some channels only play on the Roku: their owners block web browsers. Those show a short message and are dimmed for a few days so channel up/down skips them.
- The web app is hosted by GitHub Pages (repo Settings, Pages: branch `main`, folder `/docs`).

## Where the daily lists live

Files the robots rebuild are kept on their own branches, each replaced on every run so `main` doesn't grow:
`channels` (channel lists), `ondemand` (On Demand), `guide` (program guide), `podcasts` (video podcast channels) and `reports` (stream checks).
`config.json` and `direct.json` stay in `main` because installed Roku apps read them from there.

## Our own looping channels

`loops/` holds channels made of a list of files that the app plays like live TV, at the same point on every TV.
"Ads You Can't Air Today" is old TV ads marked public domain on the Internet Archive.
To add or remove ads, edit `sources/vintage_ads.json`, then run `python scripts/loops.py --check`.
The channel is in the "Vintage Ads" category, which `teen.hideGroups` keeps out of the teen profiles.

## Workouts and Zen

On Demand's YouTube rows start with "Workouts" (Pilates, Yoga & Stretching, Cardio & Strength), then "Zen" for relaxing and unwinding (Gentle Yoga, Meditation, Sleep Stories & Calm Music, Calm Scenes). They come from the teachers' own YouTube channels, listed at the bottom of `sources/ondemand_youtube.txt`.
To add a channel, add a `youtube-channel | <channel id> | <row name> | <title pattern> |` line (write a regex "or" as `\|`). A video goes on the row of the last line it matches, so the Zen lines come after the Workouts lines and take the calm yoga videos.
"Zen: Kids Yoga" (Cosmic Kids Yoga, Kids Yoga Stories) ends its lines with the `kids` flag, which rates the videos TV-Y so kids profiles see them too.
Live channels for the same mood (nature, spa, yoga and meditation channels) are in the "Zen" category, and every fireplace, yule log and campfire channel is in "Fireplaces".

## Categories

- Sports channels are split by kind ("Sports: Soccer", "Sports: Fighting & Wrestling" and so on, see `SPORT_KINDS` in `scripts/categorize.py`) and shown together in the "Sports" folder.
- "Nightlife" is club and festival music and fashion channels. `teen.hideGroups` keeps it out of the teen profiles.
- "More channels" is channels without a clear category. Channels whose streams keep failing go to "Having trouble" at the bottom and move back once they play again.
- `sources/*.m3u` are hand-picked channels (for example `sources/vibes_extra.m3u`). Their streams must come from a host in `BQ_HOSTS` in `scripts/merge.py`, and their category comes from the channel name.

## Video podcast channels

"Tech & AI Podcasts", "Tech Clips (AI-made)" and "News & Stocks (AI-made)" play the newest episodes from the publishers' own video feeds, using the same looping format.
To add a show, put its feed in `sources/podcasts.json`. The feed must carry video: either the episodes are video files (`type="video/mp4"`), or a sound show lists an HLS video as a `podcast:alternateEnclosure`. Many feeds have neither.
`scripts/podcasts.py` checks that each video file can be joined partway through, or that the HLS stream is complete, five times a day.
