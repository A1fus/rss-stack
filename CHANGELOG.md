# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.3.0] - 2026-12-18

### Added
- Gmail newsletter intake:
  - Settings page for the Gmail address and App Password, with "Test connection". The App Password is kept in the macOS Keychain, with `READER_GMAIL_ADDRESS` and `READER_GMAIL_APP_PASSWORD` as a fallback
  - Refresh fetches new mail from Gmail's INBOX and Spam folders. The first sync covers the last 30 days
  - Each newsletter becomes a source, grouped by its `List-Id` (or sender address)
  - New senders wait in a "New senders" queue until approved. They can be muted and unmuted later
- Rename a feed or newsletter from its list header
  - The name persists across sessions
  - Dialogue box is pre-filled with the feed's current name
- Scroll articles with `<j>`, `<k>` and arrowkeys
- Added a favicon
- Newsletters now keep their own layout and styling

## [0.2.0] - 2026-12-04

### Added
- Loading or reloading the page refreshes all feeds

### Fixed
- Converted spelling to British English across the code and documentation
- Fixed typing errors across the codebase

### Misc.
- Tidied up the README
- Added a changelog
- Added a contributing guide
- Added type checking as a `pre-commit` check

## [0.1.0] - 2026-12-03

### Added
- Initial release of a functional RSS/Atom reader (milestone 1)
- A "mark all as read" button and setting

[Unreleased]: https://github.com/A1fus/rss-stack/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/A1fus/rss-stack/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/A1fus/rss-stack/releases/tag/v0.2.0
[0.1.0]: https://github.com/A1fus/rss-stack/releases/tag/v0.1.0
