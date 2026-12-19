# ADR-0008: One version number; `v*` and `site-v*` tags

- **Status:** Accepted (2026-12-04; recorded 2026-12-19)
- **Issue:** release 0.3.0

## Context

The library (wheel on PyPI) and the site (Cloud Run) release on different
schedules, but a user or a bug report should be able to tell which library
a site runs from one number. A PyPI version can never be reused.

## Decision

- **The site carries the library's version.** A joint release is tagged
  `vX.Y.Z` (CI builds the wheel, a GitHub Release, and uploads to PyPI)
  and `site-vX.Y.Z` (`deploy.yml` deploys the site).
- **A site-only release adds a letter:** `site-vX.Y.Za`, then `b`, `c`…,
  written `X.Y.Z+a` in `web/pyproject.toml` (a PEP 440 local version).
  The next library release drops the letter.
- **A bump edits both `pyproject.toml` files and runs `uv lock`**, then
  commits, then tags. Tags are created only by the owner.

## Consequences

- A bare `X.Y.Za` would parse as the alpha `X.Y.Za0`, which sorts before
  `X.Y.Z`; hence `+a`.
- CI checks `v*` tags against `pyproject.toml`; `deploy.yml` doesn't check
  `site-v*`, and the Docker build syncs `--frozen`, so a stale lock goes
  unnoticed there.
- A library release may ship before its site release (0.4.0 and 0.6.0
  did). Once, for 0.6.1, the library was even bumped alone and the site
  caught up in a later commit (e5e9eee); both files carry one number
  again.

## Alternatives considered

- **Independent version numbers:** the site was at 0.1.6 while the
  library was at 0.2.x; nobody could tell which library the site ran.

## References

- Commit f21beab (0.3.0); traps in a9b2620 and 80a1786 (0.4.0).
- [PROJECT_KNOWLEDGE.md § Release 0.3.0](../PROJECT_KNOWLEDGE.md#release-030-one-version-number-for-library-and-site-2026-12-04)
  and [§ Release 0.4.0](../PROJECT_KNOWLEDGE.md#release-040-library-first-site-later-2026-12-10);
  the 0.6.1 split in [§ Release 0.6.1](../PROJECT_KNOWLEDGE.md#release-061-2026-12-19)
  and [§ Site release 0.6.1](../PROJECT_KNOWLEDGE.md#site-release-061-2026-12-19).
