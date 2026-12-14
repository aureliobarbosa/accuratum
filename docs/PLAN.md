# Accuratum — what's left to do

> **Status (2026-12-10):** Steps 0–5.5 and 7 are closed. Version 0.4.0:
> the library is released (`v0.4.0`, PyPI). The site's code is at 0.4.0 but
> still deployed as `site-v0.3.0`: `site-v0.4.0` waits for a GCP
> configuration change (next session). 0.3.0 closed issues #5, #13, #18,
> #20, #21 and the gallery page of #22. From now on new bugs and features go
> through GitHub issues (#29 moves this file's backlog there).
> Next: the rest of Step 6, then the collaborators' meeting and the paper.

This file holds only what is **still to do**. When a step closes, it shrinks
here to one line per decision plus a pointer. The detail (findings, traps,
commits) moves to [PROJECT_KNOWLEDGE.md](PROJECT_KNOWLEDGE.md) in the same
commit. Working rules are in [CLAUDE.md](../CLAUDE.md).

## Long-term goals

Set by the user in May 2026, in priority order. Each one depends on the ones
before it.

1. **A library for drawing sundials**, starting with the accuratum type only.
   Other types can plug in later if the structure allows it. If it grows too
   complex, fall back to one simple program per sundial type with shared
   plotting.
2. **Large printed panels**, e.g. 6 m (east–west) × 2 m (north–south) in
   Brasília. Vector output (SVG/PDF) through matplotlib, scaled to the panel
   at print time. No cairo, no custom SVG writer.
3. **Human in the loop.** No single heuristic will place labels well from the
   poles to the equator, so the user gets fine control over which dates and
   hours are drawn and can nudge each label by hand.
4. **A web system** for generating sundials, started only after 1–3 succeed.
5. **A paper**, plus conferences on astronomy education and computer science,
   after the web system ships. A second sundial type was a prerequisite;
   since 2026-09-29 comparing against other people's sundial software may
   replace it (see the backlog).

The wheel (library + CLI) goes out on every `v*` tag, to the GitHub Releases
and, from 0.2.2 on, to PyPI (Step 5.5). The user moved PyPI ahead of the
paper on 2026-10-01.

---

## Step 0 — Consolidate the trunk — **done**

`rewrite-core` was merged into `main` (fbe6857), and the stale branches were
deleted locally and on origin. See
[PROJECT_KNOWLEDGE.md § Core rewrite](PROJECT_KNOWLEDGE.md#core-rewrite-spec--plot--renderer).

## Step 1 — Project folders with editable labels — **done**

- A run is saved like a simulation result, in a project folder:
  `project.json` (spec, render settings, labels, provenance) and
  `polylines.npz` (geometry).
- Labels are plain data. Suppressed labels are kept with `hidden: true`, and
  every endpoint has its own selector. This replaces overrides.
- `--project DIR` renders without recomputing. An edited spec is refused
  until `--regenerate` is run.
- `--year` added, and `year` and `period` are recorded in the spec.

See [PROJECT_KNOWLEDGE.md § Project folders](PROJECT_KNOWLEDGE.md#project-folders-and-editable-labels).

## Step 2 — SVG output as good as matplotlib — **dropped**

- The custom SVG backend was removed instead of matched to matplotlib.
  `.svg` goes through `fig.savefig`, the same drawing as the PNG.
- `--canvas-size-mm` is gone; a print shop scales the vector file.
- Labels are nudged in `project.json`, not in Inkscape.

See [PROJECT_KNOWLEDGE.md § SVG backend dropped](PROJECT_KNOWLEDGE.md#svg-backend-dropped-step-2).

## Step 3 — Which side the date labels go on — **done**

- It was a bug, not a latitude effect: each label collided with its own
  twin. Labels now collide only with labels on the same side.
- No "choose the side by latitude" rule: dates show on both sides at every
  latitude checked (0° to ±56°).
- Missing 09h–14h at Planaltina was the plumb exclusion (resized in
  issue #13).

See [PROJECT_KNOWLEDGE.md § Label sides](PROJECT_KNOWLEDGE.md#label-sides-step-3).

## Step 4 — Duplicate hour label under daylight saving time — **done**

- Hour lines are labelled in the zone's standard time (`utcoffset − dst`),
  not the DST clock. Lines don't move; zones without DST are unchanged.
- The README tells dial users to add an hour in summer.

See [PROJECT_KNOWLEDGE.md § DST hour labels](PROJECT_KNOWLEDGE.md#dst-hour-labels-step-4).

## Step 5 — Latitudes from −75° to +75° — **done**

- Days with the sun below the 10° cut all day (|lat| > 56.5°, winter) are
  skipped; the dial ends before the winter solstice there.
- Days are local days from local mean midnight: hour lines had vanished
  wherever the local day straddles 00 UTC (lon ±120°…±170°).
- `MAX_LATITUDE = 75` (target was ±62°; confirmed by the user): clean at
  every longitude tried; hour labels repeat from ~75.5°. Library and CLI
  reject the rest.
- The 10° horizon cut stays fixed. Losing winter weeks at high latitudes is
  accepted; no feature should lower the cut.

See [PROJECT_KNOWLEDGE.md § Latitude range](PROJECT_KNOWLEDGE.md#latitude-range-step-5).

### Step 5.1 — Logo and compass overlap the drawing — **done**

- A header band above the drawing holds the overlays (`RenderHints.axes_rect`,
  drawing anchored to its top). No corner heuristic: the overlap depended on
  hemisphere *and* period.

See [PROJECT_KNOWLEDGE.md § Header band](PROJECT_KNOWLEDGE.md#header-band-step-51).

### Step 5.2 — Title and subtitle — **done**

- Centered in the header band, between the logo and the compass. Defaults:
  the location name (coordinates without one) and `yyyy-mm-dd / yyyy-mm-dd`.
- `--title`/`--subtitle` (`""` leaves one out). Placement and font sizes
  are render hints.

### Step 5.3 — One definition of the title and subtitle — **done**

- The texts are `Plot` data like labels: `build_plot` fills the defaults,
  `project.json` saves the exact text, every renderer draws it. Replaced
  5.2's `render.title` with `null` meaning "default", resolved only by the
  CLI.
- `--regenerate` keeps an edited text and recomputes a default one.

See [PROJECT_KNOWLEDGE.md § Title and subtitle](PROJECT_KNOWLEDGE.md#title-and-subtitle-steps-5253).

### Step 5.4 — Dayline and hourline colors — **done**

- Two colors instead of one green: daylines Okabe–Ito vermillion
  `#d55e00`, hourlines blue `#0072b2`. They stay apart under protan-,
  deutan- and tritanopia.
- `--dayline-color`/`--hourline-color` take any matplotlib color and save
  it as `#rrggbb`, the format of a browser's `<input type="color">`.
- Daylines dashed by default (issue #14), `--dayline-style` /
  `RenderHints.dayline_style` to change it. See
  [PROJECT_KNOWLEDGE.md § Dashed daylines](PROJECT_KNOWLEDGE.md#dashed-daylines-issue-14-2026-12-02).

See [PROJECT_KNOWLEDGE.md § Line colors](PROJECT_KNOWLEDGE.md#line-colors-step-54).

### Step 5.5 — Publish the wheel on PyPI — **done**

- A `pypi` job in `ci.yml` uploads the wheel only, through Trusted
  Publishing (no token), after the tests. It runs on every `v*` tag.
- It's in `ci.yml`, not in its own workflow, because `needs:` can't wait on
  another workflow's tests.
- First upload: 0.2.1 (2026-10-01), ahead of the paper, to secure the name.
  Deleted on 2026-10-04 with the old repo; 0.2.2 replaced it.
- No approval gate until the repo is public (backlog).

See [PROJECT_KNOWLEDGE.md § PyPI publishing](PROJECT_KNOWLEDGE.md#pypi-publishing-step-55).

## Step 6 — Create the website

A web front end for generating sundials (goal 4). Scope to be decided at the
start of the step. It accepts latitudes within ±`MAX_LATITUDE` (75°).

- **Decided:** one repo. `web/` is its own project (own `pyproject.toml`,
  uv workspace member); the library stays at the root and its wheel stays
  library + CLI only. Bingo's approach carries over, except two routes
  (`/api/plot` slow, `/api/render` live) instead of regenerating on every
  edit (superseded by the single route in UX.md, see below).

- **Going public — done** (2026-10-04):
  - the leaked `.claude-data/` commit was cut from history (2026-09-30),
    then the clean `main` went to a fresh repo, since the old one still
    served the leak by hash; the old repo is deleted;
  - the leaked OAuth tokens were tested dead; passwords rotated, devices
    signed out; every machine works from a fresh clone;
  - the old tags and PyPI 0.2.1 stayed behind; the new repo's first
    release is v0.2.2;
  - keeping Claude's setup in the repo was dropped: it caused the leak.

  See [PROJECT_KNOWLEDGE.md § Security cleanup](PROJECT_KNOWLEDGE.md#security-cleanup-before-going-public-step-6).

- **Library prep — done** (2026-09-30): `solstice_timeframe` in
  `core/spec`, default overlays and `resolve_image_path` (confined to the
  package) in `defaults/overlays`; rendering on a bare `Figure`; IERS
  tables bundled, no downloads; every `SundialSpec` input validated; the
  wheel smoke-tested in CI. See
  [PROJECT_KNOWLEDGE.md § Library prep for the website](PROJECT_KNOWLEDGE.md#library-prep-for-the-website-step-61).
- **Website, first version — done** (2026-09-30): `web/` workspace
  project; `POST /api/sundial` (both half-years, parallel, 13–15 s);
  limits, CSP and rate limit; the four-view page in pt-BR/en with map,
  search, upload and PDF download. See
  [PROJECT_KNOWLEDGE.md § Website first version](PROJECT_KNOWLEDGE.md#website-first-version-step-61).
- **Done since** (2026-09-30): long titles and their subtitles shrink by
  one factor to fit between the overlays (b471546); a one-image carousel
  of ten university sundials on the landing page (bf6caa1), titled by
  city, with the Accuratum logo except at UnB; the project logo
  (`fig/logo.png`, `ACCURATUM_LOGO`) on the landing page (17aeb6e).
  The Contact page in all four languages (issue #2), see
  [PROJECT_KNOWLEDGE.md § Contact page](PROJECT_KNOWLEDGE.md#contact-page-issue-2-2026-12-09).
  The Gallery page (issue #22), see
  [PROJECT_KNOWLEDGE.md § Gallery page](PROJECT_KNOWLEDGE.md#gallery-page-issue-22-2026-12-04).
- **Left in Step 6:**
  - the one-line description (owner);
- **Security requirements for `web/`** (the trust boundary):
  - no file paths from users: logo and compass uploads with size and type
    limits, re-encoded server-side; never load a user's project folder
    as-is, since its overlay paths would be trusted;
  - never expose the grid: the spec bounds stop absurd values, not slow
    ones (1-minute steps at 10,000 points would take minutes);
  - cap the length of the title, subtitle and label texts (matplotlib
    parses `$…$` as math);
  - accept line colors only as `#rrggbb` (a regex), not any string
    matplotlib would parse;
  - geocoding: cache or rate-limit Nominatim (1 req/s per app), or geocode
    in the browser;
  - the server picks the output file name and format;
  - a timeout per request, a cap on concurrent renders, and Cloud Run
    memory and concurrency limits.
- **User experience decided** (2026-09-30), in
  [web/docs/UX.md](../web/docs/UX.md): landing page → world map → form
  → PNG preview + Download PDF. pt-BR by default, multilingual from the start. No label
  editing on the site, so a single spec → PNG + PDF route replaces the
  `/api/plot` + `/api/render` pair. The logo and compass are uploads.
  UX.md lists its own open questions.
- **Decided** (2026-10-06): the site deploys on a `site-v*` tag, apart
  from the `v*` tags that publish the wheel. Bingo stays as it is, and
  the site gets its own Cloud Run service behind Firebase Hosting at
  `accuratum.web.app`, if that name is free.
- **Decided** (2026-10-06): a new Google Cloud/Firebase project for the
  site, on the same billing account as Bingo, so the two stay separate. The
  free tier is shared either way, since it's counted per billing account.
  Cloud Run runs with `--max-instances 3`, so a spike can't run up the bill.

See [PROJECT_KNOWLEDGE.md § Website groundwork](PROJECT_KNOWLEDGE.md#website-groundwork-step-6).

## Step 7 — Host the website in the cloud — **done**

- Live at accuratum.web.app: Cloud Run (2 vCPU, 2 GiB, 0–3 instances,
  `southamerica-east1`) behind Firebase Hosting, deployed by `deploy.yml`
  on `site-v*` tags; a manual run on `main` is a dry run.
- The image is built and smoke-tested only in GitHub Actions (no Docker in
  the dev container).
- Next, outside the code: call the collaborators for a meeting and start
  the paper (goal 5).

See [PROJECT_KNOWLEDGE.md § Hosting](PROJECT_KNOWLEDGE.md#hosting-step-7).

## Step 8 — Time to a sundial (issue #34)

Branch `perf/issue-34-speed`. No timing tests (that would need asv);
each change is timed once by hand and its *correctness* is tested.

**Measured 2026-12-14.** Live site (`site-v0.3.0`): 36 s cold, 27 s
warm. Dev container, one half-year at Brasília: `build_plot` 10.0 s, of
which astroplan's rise/set is 6.6 s (~63k sun samples: 150 per day for
each rise and set, over 183 + 27 days) and the drawn points 3.4 s (19k
samples, 13.5k of them daylines). Over 80 % is erfa's `epv00`/`pnm06a`
per sample. Render (2 × PNG + PDF + SVG, main process, serial) 2.9 s.
Cloud Run cores are ~2× slower than the dev container's.

**The issue's three ideas, weighed:**

1. *Fewer points:* works, but changes the drawing, and once a sample is
   cheap (A1) it buys little. Kept as a last knob (C1), with a visual check.
2. *Cache by location:* map clicks give continuous coordinates, so exact
   hits are rare; colors, texts, logos and language vary, so only the
   geometry could be cached; an in-memory cache dies when Cloud Run scales
   to zero, and a persistent one (GCS) needs a role the runtime account
   doesn't have on purpose. Dropped unless A and B leave the site slow.
3. *More cores:* already done: two spawn workers, one half-year each.
   Cloud Run gives up to 4 vCPU with 2 GiB, but there are only two tasks
   to spread, and the bill is per vCPU-second. Dropped; cut the work instead.

**Plan:**

- **A1** Wrap `build_plot`'s astronomy in `ErfaAstromInterpolator(1 h)`
  (was in the backlog). Measured today: 10.0 → 3.8 s per half-year.
  Test: interpolated geometry within 1×10⁻⁵ plumb lengths of the exact one.
- **A2** Own rise/set solver instead of astroplan's 150-point grid search:
  an analytic first guess (declination, hour angle at the cut), then a few
  vectorized Newton/secant steps on the exact altitude, about 1k samples
  instead of 63k. Drops the astroplan dependency. Test: the sun's altitude
  at each instant equals the cut; never-up days are NaT.
- **A3** One rise/set computation for both grids (dayline days are a
  subset of hourline days).
- **B1** Render each page in its worker, next to its compute (PNG, SVG and
  a PDF page), so the two renders run in parallel.
- **B2** Cold start: `--cpu-boost` on Cloud Run (startup CPU boost). A
  `min-instances=1` would remove cold starts but bills an idle instance:
  the owner's call.
- **C1** Only if still slow: fewer `line_points` (500 → ~200), checked
  visually at a print scale.

## Backlog (not scheduled)

- **Sun map:** a plot of the sun's position (altitude, azimuth), comparing
  astropy against skyfield.
- **Guard test** that `core/` never imports matplotlib.
- **`notebooks/accuratum.ipynb` still imports the deleted v0.1 modules**
  (`accuratum.astronomy`, `datetime_utils`, `graph`). Port it to
  `build_plot`, or delete it.
- **Second sundial type**, once a prerequisite for goal 5. Before building
  one, look for open-source packages that draw sundials on the web. The
  user's view (2026-09-29): comparing Accuratum against someone else's
  software may be enough for the paper, and such a package could even serve
  as a backend later. Delivering the website and the paper fast comes first.
- **Keep label edits across `--regenerate`**, by matching labels by
  `selector`. Today a regenerate resets the labels.
- **Custom overlay images are stored as absolute paths**, so a project folder
  that uses one isn't portable. Copy the image into the folder instead.
- **Approval gate for PyPI uploads**, now that the repo is public:
  add the owner as required reviewer of the GitHub environment `pypi`
  (Settings → Environments). Until then a `v*` tag uploads to PyPI without
  a click (Step 5.5).
