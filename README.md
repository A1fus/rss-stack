# Reader

A local, single-user reader that will combine RSS/Atom/JSON feeds and email
newsletters in one timeline. **Milestone 1 (RSS) is done**; Gmail newsletter
intake is milestone 2.

## Run

```sh
uv sync
uv run fastapi dev app/main.py     # http://127.0.0.1:8000
```

Data lives in `./data/reader.db` (override with `READER_DATA_DIR`).

## Use

- **Add**: paste a website or feed URL in the sidebar. Feeds are auto-discovered;
  if a site has several, you pick one.
- **Refresh**: fetches all feeds (in parallel, with ETag/Last-Modified caching).
  Updates only happen when you click it.
- **Read**: opening an item marks it read. Switch between Unread and All with the toggle at the top of the list (globally or per feed).
- **Mark all as read**: button in a feed's header marks every item in that feed as read.
- **Settings**: "Start new feeds as read" decides whether the items a feed has when you first
  add it are marked read or unread. Later items are always unread.
- **Default view**: Unread (or All) opens on launch and when you open a feed. Set it in Settings (gear icon, bottom of the sidebar).
- **Unsubscribe**: open a feed and use the button in the list header.

## Tests

```sh
uv run pytest
```

## Layout

```
app/
  ingest/      rss.py (fetch/parse), discovery.py, sanitize.py, base.py (NormalizedItem)
  services/    refresh.py (fetch all, dedupe, store)
  routes/      reader.py (timeline, reader, refresh), sources.py (add/delete)
  templates/   Jinja + htmx partials
  static/      app.css, app.js, vendored htmx
```
