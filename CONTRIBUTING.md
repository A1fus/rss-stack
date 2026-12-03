kj# Contributing

This document covers how to set up the project, how to make changes, and how releases are made.

## Making changes
1. Create a branch from `main`.
2. Make your change, and add or update tests where it makes sense.
3. Run `uv run pytest` and check that everything passes.
4. Add a changelog entry (see below) if the change is visible to users.
5. Open a pull request against `main`.

## Releasing
The steps are:
1. **Check that `main` is clean and up to date**, with everything merged:
   ```sh
   git switch main && git pull --ff-only && git status
   ```

2. **Choose the next version** using the table above, and preview the bump:
   ```sh
   uv version --bump patch --dry-run   # or minor / major
   ```

3. **Bump the version.** This updates `pyproject.toml` and `uv.lock` together:
   ```sh
   uv version --bump patch             # or minor / major
   uv run pytest
   ```

4. **Update the changelog.** Rename `## [Unreleased]` to the new version and today's date, add a fresh empty `## [Unreleased]` section above it, and update the comparison links at the bottom of the file:
   ```markdown
   ## [Unreleased]

   ## [0.1.1] - 2026-12-04
   ...
   [Unreleased]: https://github.com/A1fus/rss-stack/compare/v0.1.1...HEAD
   [0.1.1]: https://github.com/A1fus/rss-stack/compare/v0.1.0...v0.1.1
   ```

5. **Commit the release:**
   ```sh
   git add pyproject.toml uv.lock CHANGELOG.md
   git commit -m "Release v0.1.1"
   ```

6. **Tag the commit** with an annotated tag, then push the commit and the tag:
   ```sh
   git tag -a v0.1.1 -m "v0.1.1"
   git push origin main v0.1.1
   ```

7. **Create the GitHub release** using the version's section of the changelog as the notes:
   ```sh
   gh release create v0.1.1 --title "v0.1.1" --notes-file RELEASE_NOTES.md
   ```

   Copy the section for this version (without its heading) into `RELEASE_NOTES.md`, and delete the file afterwards. Add `--prerelease` while the version is below `1.0.0` and not yet considered stable.
