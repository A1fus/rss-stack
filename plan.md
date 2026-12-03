# Plan: Unified Reader — RSS + Email Newsletters in One App

## Context
Updates arrive in two places today: RSS/Atom feeds and email newsletters. The goal is a single
reading app that treats both as equal "sources" feeding one timeline.

**Feasibility:** proven pattern (Feedbin, Readwise Reader, Kill the Newsletter all do this). Both
source types normalise into the same `Item` record; only ingestion differs.

**Decisions made:**
- **Email intake:** dedicated Gmail account (e.g. `yourname.reads@gmail.com`) read over IMAP with a
  Gmail App Password. No domain required. Intake sits behind an interface so a domain + Cloudflare
  Email Worker webhook can replace it later.
- **Platform:** local web app — FastAPI server on `localhost`, used in the browser. No server needed
  now; the same code can be deployed to a host later unchanged.
- **Refresh:** manual only ("Refresh" button). No background scheduler for the proof of concept.
- **Users:** single user, no auth (bound to 127.0.0.1).
- **Stack:** Python.

## Tech stack
| Concern | Choice |
|---|---|
| Packaging | `uv`, `pyproject.toml` |
| Web | FastAPI + Jinja2 templates + **HTMX** (all-Python, no JS build step) |
| DB | SQLite via SQLModel; FTS5 virtual table for search |
| RSS | `feedparser` + `httpx` (async, conditional GET with ETag/Last-Modified) |
| Feed discovery | `beautifulsoup4` (find `<link rel="alternate">` from a site URL) |
| IMAP | `imapclient` |
| Email parsing | stdlib `email` with `policy.default` |
| HTML sanitising | `nh3` + custom tracking-pixel stripping |
| Secrets | `keyring` (macOS Keychain) for the Gmail App Password; `.env` fallback |
| Tests | `pytest`, `respx` (mock httpx) |

## Project layout
```
rss-stack/
  pyproject.toml
  app/
    main.py            # FastAPI app, mounts routes/static
    config.py          # settings (pydantic-settings), keyring lookup
    db.py              # engine, session, FTS5 setup
    models.py          # Source, Item, Folder, MailSyncState
    ingest/
      base.py          # Ingestor protocol: async fetch() -> list[NormalisedItem]
      rss.py           # feed fetch + parse + conditional GET
      discovery.py     # site URL -> feed URL
      imap_gmail.py    # IMAP intake (INBOX + [Gmail]/Spam)
      email_parse.py   # MIME -> NormalisedItem, sender grouping
      sanitise.py      # nh3 allowlist, strip trackers/1x1 imgs, rewrite links
    services/
      refresh.py       # runs all ingestors, upserts items, returns summary
      opml.py          # import/export
    routes/
      reader.py        # timeline, item view, read/star actions
      sources.py       # add/edit/remove sources, new-senders queue
      settings.py      # Gmail credentials, test connection
    templates/         # base.html, sidebar, item_list, item_view, partials
    static/            # htmx.min.js, app.css, keyboard.js
  tests/
    fixtures/          # sample feeds (.xml), sample newsletters (.eml)
```

## Data model
- **Source**: `id, kind (rss|email), title, folder_id, status (active|pending|muted)`,
  RSS: `feed_url, site_url, etag, last_modified`; Email: `sender_key` (List-Id, else From address),
  `list_unsubscribe`.
- **Item**: `id, source_id, external_id` (RSS guid/link or email Message-ID; unique per source),
  `title, author, url, published_at, content_html, summary, is_read, is_starred, fetched_at`.
- **Folder**: `id, name`.
- **MailSyncState**: `mailbox, uidvalidity, last_uid`. Only fetch UIDs > last_uid. Reset if
  UIDVALIDITY changes.
- **items_fts** (FTS5): title + text content, kept in sync on insert.

## Key behaviours
1. **Add RSS source**: paste a site or feed URL → discovery → preview → save. OPML import for bulk adds.
2. **Email intake**: on refresh, connect to Gmail IMAP (`imap.gmail.com:993`). Fetch new UIDs from
   INBOX and `[Gmail]/Spam`. Parse each message: subject→title, From→author, Date→published_at,
   HTML part (fallback: text→`<pre>`). Group by `sender_key` into a Source. Optionally archive the
   message in Gmail after import (setting).
3. **New senders queue**: mail from an unknown sender creates a `pending` Source. It shows under
   "New senders" so you can approve, mute, or file it. Subscription-confirmation emails are visible
   and clickable here.
4. **Rendering**: sanitise all HTML (feeds and email). Strip tracking pixels and remote images can be
   toggled off. Render newsletter bodies in a sandboxed `<iframe srcdoc sandbox>` so their styling
   doesn't break the app layout and scripts can't run. Links open in a new tab.
5. **Refresh**: `POST /refresh` runs RSS fetches concurrently (`asyncio.gather` with a semaphore)
   plus the IMAP pass. Per-source errors are recorded and shown, not fatal. Returns an HTMX partial
   such as "12 new items, 1 feed failed".
6. **Reading UI**: 3 panes: sidebar (All, Unread, Starred, Feeds, Newsletters, folders, sources) |
   item list | reader. Mark read on open, star, mark-all-read, search box (FTS5), keyboard shortcuts
   (`j/k` next/prev, `s` star, `m` toggle read, `r` refresh). Newsletters get an "Unsubscribe"
   button from the `List-Unsubscribe` header.

## Milestones
1. **Skeleton + RSS**: project setup, models, add a feed, refresh, timeline + reader view.
2. **Gmail intake**: settings page (save App Password to keyring, "Test connection"), IMAP fetch,
   MIME parsing, sender grouping, new-senders queue.
3. **Reading quality**: sanitiser, iframe rendering, read/star, folders, FTS search, OPML import/export.
4. **Polish**: keyboard shortcuts, unsubscribe, error display, empty states.

**Later (out of scope now):** deploy to a host, background scheduler (APScheduler), domain +
Cloudflare Email Worker webhook ingestor, PWA install for mobile, auth.

## One-time Gmail setup (user)
1. Create a new Gmail account for newsletters.
2. Turn on 2-Step Verification → create an **App Password**.
3. Make sure IMAP is enabled (Settings → Forwarding and POP/IMAP).
4. Enter the address + App Password in the app's Settings page.

## Verification
- **Unit tests** (`uv run pytest`): RSS parsing against fixture feeds (RSS 2.0, Atom, JSON Feed),
  conditional-GET handling (mocked with respx), `.eml` fixtures → correct title/author/sender_key,
  sanitiser removes `<script>`, tracking pixels, and `on*` attributes, dedupe on re-ingest.
- **IMAP**: test the ingestor against a fake IMAP client object; then a manual end-to-end run.
- **End-to-end manual**: `uv run fastapi dev app/main.py` → open http://127.0.0.1:8000 → add 2–3
  feeds → subscribe the Gmail address to a newsletter → click Refresh → confirm the confirmation
  email appears in New senders → approve → refresh again after the next issue arrives → read, star,
  search.
