# Free TV

The channel list and settings my Roku "Free TV" app loads every time it opens.

- `channels.m3u`: the channel list. Rebuilt every day by GitHub Actions (`.github/workflows/update.yml`) from iptv-org, The Roku Channel, Pluto TV, Samsung TV Plus, Tubi and Free-TV/IPTV, keeping only free, legitimate streams (see `scripts/`).
- `my-channels.m3u`: your own channels. They show under "My channels" in the app and survive any reinstall. Edit with the pencil icon; the Roku web page has a box you can copy from.
- `config.json`: app settings you can edit right on GitHub (pencil icon):
  - `notice`: a line of text shown at the top of the app.
  - `playlists`: the lists to load. Add more `{ "url": "..." }` entries; add `"group": "Name"` to put a list in one category.
  - `firstGroups`: categories to show at the top, in order.
  - `hideGroups`: categories to hide, e.g. `["Kids", "Music"]`.
  - `refreshHours`: how often the app re-checks while it stays open.

Changes reach the Roku the next time the app opens.
