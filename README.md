# Reader
A local, single-user reader that will combine RSS/Atom/JSON feeds and email newsletters in one timeline. **Milestone 1 (RSS) is done**; newsletter intake is milestone 2.

## Setup
Clone the repo and run
```sh
uv sync
```
to initialse the local environment. This will point to the latest commit, for the latest stable version checkout the [latest release](https://github.com/A1fus/rss-stack/releases).
## Run
```sh
uv run fastapi dev app/main.py     # http://127.0.0.1:8000
```
Data lives in `./data/reader.db` (override with `READER_DATA_DIR`).

## Tests
```sh
uv run pytest
```

## Layout
```
app/
  ingest/      rss.py (fetch/parse), discovery.py, sanitise.py, base.py (NormalisedItem)
  services/    refresh.py (fetch all, dedupe, store)
  routes/      reader.py (timeline, reader, refresh), sources.py (add/delete)
  templates/   Jinja + htmx partials
  static/      app.css, app.js, vendored htmx
```

## TODO
Separate to the main `plan.md`, some ideas for improvements:
- [ ] Come up with a better name
- [ ] Ability to rename feeds
- [ ] Pull favicons from feeds
- [ ] Convert a page without a native feed to a feed-like object and pull that in
- [ ] On-schedule updates
- [ ] Add the ability to create custom groupings for feeds that have their own in-app feeds
- [ ] Add a script to autogenerate the release from the changelog
- [x] Make it so refreshing the page refreshes all feeds