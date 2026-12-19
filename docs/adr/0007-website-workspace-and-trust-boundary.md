# ADR-0007: The website is a workspace project with one route and one trust boundary

- **Status:** Accepted (2026-09-30; recorded 2026-12-19)
- **Amended 2026-12-19:** uploads above 2000 px a side are shrunk to it,
  not refused; the hard cap is 4096 × 4096 pixels (#39).
- **Amended 2026-12-19:** a second POST route, `POST /api/download`, is a
  beacon that counts downloads; its body is only `pdf` or `svg`
  ([ADR-0016](0016-usage-counted-from-log-lines-without-cookies.md), #54).
- **Amended 2026-12-19:** every visitor choice is a name from a fixed
  list, which `sundial.py` turns into colors, texts and images (#50):
  `design` (replaces the `#rrggbb` fields), `subtitle_kind` (one shared
  `title` replaces the four free texts), `orientation`, and
  `logo_choice`/`compass_choice` (package image, `custom` upload or
  `none`). `GET /api/half-years` takes `lang` and returns each kind's
  subtitle (`none` is `""`, added the same day). A page cached from
  before gets the defaults.
- **Amended 2026-12-19:** `paper` is no longer an input: the response
  carries the two-page PDF on every paper the site offers (`pdfs`), and
  the visitor picks one at the download step. A page cached from before
  still sends a `paper` (checked against the list) and gets its `pdf`.
  The compass images are served by file name, `api/image/compass_S` and
  `compass_N` (#50).
- **Issue:** PLAN Step 6

## Context

The site (goal 4) serves untrusted users from a public URL on a budget
(Cloud Run, scales to zero, ~100 teachers a year). The library's wheel must
stay library + CLI only. One developer, and early changes touch both
parts. The site edits no labels.

## Decision

- **One repo; `web/` is its own uv workspace project** (`accuratum-web`,
  `web/pyproject.toml`, one shared `uv.lock`). It imports only the
  library's public API.
- **One route, `POST /api/sundial`:** a multipart form in, JSON out (two
  PNGs and a two-page PDF, both half-years; since #50, that PDF on each
  paper). The grid is fixed server-side
  (`GridConfig()` defaults). The flow is fixed in
  [web/docs/UX.md](../../web/docs/UX.md).
- **`web/accuratum_web/sundial.py` is the trust boundary:** colors only as
  `#rrggbb` (since #50, only the server's own designs, chosen by name); titles ≤ 80 characters with `$` escaped; uploads PNG/JPEG ≤
  2 MB and ≤ 16.8 M pixels, re-encoded server-side at ≤ 2000 px a side; no user file paths and no
  user project folders; the server picks file names and formats.
- **`app.py` holds the limits:** request size, field and file counts, a
  per-client rate limit, one computation per instance, a timeout, and the
  CSP (`default-src 'self'`, no inline script or style).

## Consequences

- Sync with `uv sync --all-packages --extra dev --group dev`; a plain sync
  removes the site's packages. CI has a separate `test-web` job.
- Any new input to the site is validated in `sundial.py` before it
  reaches the library; the spec's own validation is the second line.

## Alternatives considered

- **Two routes** (`/api/plot` slow + `/api/render` live), as first
  planned: only needed for label editing on the site, which UX.md rules
  out.
- **Two repos:** a cleaner library repo, but early changes touch both
  parts (two commits and a pin each time, two sets of docs and CI).
  Splitting later is one `git filter-repo --subdirectory-filter web`.
- **The site inside the package** (`accuratum[web]`): the PyPI wheel
  would carry a web server.

## References

- Commits 0a7c182, 67c4f8e, 244676d, f5f250e, a89b43b.
- [PROJECT_KNOWLEDGE.md § Website first version](../PROJECT_KNOWLEDGE.md#website-first-version-step-61)
  and [§ Website groundwork](../PROJECT_KNOWLEDGE.md#website-groundwork-step-6).
