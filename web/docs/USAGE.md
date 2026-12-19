# Usage metrics

How many people use Accuratum, followed by visiting two web pages
(issue #54, [ADR-0016](../../docs/adr/0016-usage-counted-from-log-lines-without-cookies.md)):

- **The site:** the *Accuratum usage* dashboard in Google Cloud Monitoring,
  <https://console.cloud.google.com/monitoring/dashboards?project=PROJECT_ID>
  (replace `PROJECT_ID`; open it with the Google login that owns the
  project). It needs the one-time setup below.
- **The wheel:** <https://pypistats.org/packages/accuratum>, public, no setup.

## What the site counts

The app writes one JSON line to stdout per event
(`web/accuratum_web/usage.py`). Cloud Run sends it to Cloud Logging as a
structured entry, a log-based metric counts the entries, and the
dashboard draws the counts. Nothing is kept in the app, so scaling to
zero loses nothing.

| `event` | When | Fields, and why each is safe |
|---|---|---|
| `sundial_generated` | a *Draw* succeeded (one per request, both half-years) | `lang` (the page's language, 4 values), `design` (`classic`/`earth`/`grey`/`black`), `orientation` (`south_up`/`north_up`), `hemisphere` (`N`/`S`), `lat_band` (`\|lat\|` in 15° bands: `0-15` … `60-75`). A 15° band is ~1,700 km wide: it tells the tropics from Europe, not a town. |
| `sundial_refused` | a *Draw* failed | `reason`: `invalid` (422: bad input, often a stale page), `rate_limited` (429), `busy` (504: timeout or a full instance, worth watching for speed) |
| `download` | a click on *Download PDF* or *SVG* | `format`: `pdf` or `svg`; `paper` for a PDF: `a4`/`a3`/`a2`/`letter`, the sheet chosen at the download step (a page cached from before #50 sends none) |

Example line: `{"severity": "INFO", "event": "sundial_generated", "lang": "pt-BR", "design": "classic", "orientation": "south_up", "hemisphere": "S", "lat_band": "15-30"}`

**Never logged by the app:** cookies or any id (the site sets none;
`localStorage` holds only the chosen language, on the visitor's machine),
IP addresses, user agents, coordinates, place names, titles, uploaded
images, error messages (they can echo what the visitor typed).
`usage.record` drops any field not in the event's schema, and uvicorn's
access log is off (`--no-access-log` in the `Dockerfile`).

**Where IPs do live:** Cloud Run's own request log
(`run.googleapis.com/requests`), written by Google's infrastructure for
every request to any Cloud Run service, with the client IP and user agent.
It stays in the project's `_Default` log bucket for 30 days and only the
project's members can read it. The app adds nothing to it.

Downloads are links to files the browser already holds (`blob:` URLs), so
the server learns of a click only from a `navigator.sendBeacon` to
`POST /api/download` whose whole body is `pdf` or `svg`. It counts clicks,
not finished downloads: two clicks count twice.

## One-time setup (owner)

Run from the repository root, after the first site deploy that carries
the events (the first `site-v*` tag after 0.5.2). A log-based metric
counts only entries written after it exists; there is nothing to backfill.

```bash
PROJECT=<project-id>   # the same id as for scripts/setup-gcp.sh
gcloud services enable monitoring.googleapis.com --project="$PROJECT"
gcloud logging metrics create accuratum_usage --project="$PROJECT" \
    --config-from-file=web/ops/usage-metric.json
gcloud monitoring dashboards create --project="$PROJECT" \
    --config-from-file=web/ops/usage-dashboard.json
```

Then open the dashboard link above, and set the time range (top right)
to 30 days or more. The cards on top sum the last 30 days; the charts
show one bar per day. The first points appear a few minutes after the
first sundial.

- **Check the raw events:** Logs Explorer, query
  `jsonPayload.event="sundial_generated"` (or `="download"`).
- **Change the metric** after editing `web/ops/usage-metric.json`:
  `gcloud logging metrics update accuratum_usage --project="$PROJECT" --config-from-file=web/ops/usage-metric.json`.
- **Change the dashboard** after editing `web/ops/usage-dashboard.json`:
  delete it (`gcloud monitoring dashboards list --project="$PROJECT"
  --format="value(name,displayName)"`, then
  `gcloud monitoring dashboards delete <name>`) and create it again; or
  edit it in the console and copy its JSON back into the file.
- **A new event or field** needs its label in `usage-metric.json` and a
  chart in `usage-dashboard.json`; `web/tests/test_ops.py` checks that the
  two files agree with `usage.EVENTS`. A log-based metric holds at most 10
  labels; it has 9 (`event` and 8 fields). A label can be added to a
  metric that exists, not removed or renamed.

**Cost:** nothing at the site's scale. Log lines are ~150 bytes each,
against a free 50 GiB of logs a month per project. The log-based metric
is billed as metric ingestion, with the first 150 MiB a month free per
billing account; one counter with a few dozen label combinations stays
far below it. Dashboards are free. See
<https://cloud.google.com/stackdriver/pricing>. Cloud Monitoring keeps
the counts much longer than the 30 days of the logs (see
<https://cloud.google.com/monitoring/quotas#data_retention_policy>).

## The wheel on PyPI

<https://pypistats.org/packages/accuratum> shows daily, weekly and
monthly downloads, by Python version and by OS. Read it with care:

- **Use the "without mirrors" line.** "With mirrors" adds the copies
  that PyPI mirrors (bandersnatch) make of every release, whoever uses it.
- **Even without mirrors, the count is not people.** Security scanners,
  dependency bots and CI pipelines that install the package count too, so
  every release brings a small spike that isn't use. A steady rise
  between releases is the signal. This repo's own CI and deploy build the
  wheel from source and don't download it from PyPI.
- **pypistats.org keeps about 180 days.** Longer history is in Google's
  public BigQuery table `bigquery-public-data.pypi.file_downloads`
  (`WHERE file.project = 'accuratum'`), within BigQuery's free monthly
  query quota.
