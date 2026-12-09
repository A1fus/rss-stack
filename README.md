# Reader
A local, single-user reader that combines RSS/Atom/JSON feeds and email newsletters in one timeline. **Milestones 1 (RSS) and 2 (Gmail intake) are done.**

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

## Newsletters (Gmail)
1. Create a Gmail account for newsletters, turn on 2-Step Verification, and create an **App Password**.
2. Turn on IMAP in Gmail (Settings → Forwarding and POP/IMAP).
3. In the app, open **Settings**, enter the address and App Password, then press **Test connection**.
4. Press **Refresh**. Senders you haven't seen before appear under **New senders**, where you approve or mute them.

The App Password is stored in the macOS Keychain. If you'd rather not use the Keychain, set
`READER_GMAIL_ADDRESS` and `READER_GMAIL_APP_PASSWORD` in a `.env` file instead.

## Tests
```sh
uv run pytest
```

## Layout
```
app/
  ingest/      rss.py (fetch/parse), discovery.py, sanitise.py, base.py (NormalisedItem),
               imap_gmail.py (IMAP fetch), email_parse.py (MIME -> NormalisedItem)
  services/    refresh.py (fetch all, dedupe, store), mail.py (Gmail sync),
               credentials.py (App Password in the Keychain)
  routes/      reader.py (timeline, reader, refresh), sources.py (add/delete),
               settings.py (preferences, Gmail), senders.py (new senders queue)
  templates/   Jinja + htmx partials
  static/      app.css, app.js, vendored htmx
```

## TODO
Separate to the main `plan.md`, some ideas for improvements:
- [ ] Come up with a better name
- [x] Ability to rename feeds
- [ ] Pull favicons from feeds
- [ ] Convert a page without a native feed to a feed-like object and pull that in
  - [ ] Maybe avoid with network updates for now
- [ ] On-schedule refreshes
- [ ] Add the ability to create custom groupings for feeds
- [ ] Add a script to autogenerate the release from the changelog
- [x] Make it so refreshing the page refreshes all feeds
- [ ] The ability to manually mark an item as read
- [ ] The ability to manually add links to a 'reading list' feed
