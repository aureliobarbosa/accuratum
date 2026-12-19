# ADR-0016: Site usage is counted from structured log lines, without cookies

- **Status:** Accepted (2026-12-19)
- **Amended 2026-12-19:** `sundial_generated` carries `design` and
  `orientation` instead of `paper`; the paper is chosen at the download
  step, so the beacon's body is `svg` or `pdf:<paper>` and `download`
  carries `paper` (a bare `pdf` from an older page still counts) (#50).
- **Issue:** #54

## Context

The owner wants to know whether people use the site and the wheel, and to
follow it just by visiting a web page. No cookies and no personal data,
so no consent banner is needed (LGPD, GDPR); Firebase Analytics was left
off. The site scales to zero, so in-memory counters die with the
instance, and a database would be one more thing to run and pay for.

## Decision

- **One JSON line on stdout per event** (`web/accuratum_web/usage.py`),
  which Cloud Run turns into a structured Cloud Logging entry. Three
  events, each with a fixed field whitelist (`usage.EVENTS`):
  `sundial_generated` (`lang`, `paper`, `hemisphere`, `lat_band` in 15°
  bands), `sundial_refused` (`reason`: `invalid`, `rate_limited`,
  `busy`), `download` (`format`: `pdf`, `svg`). `record` drops any other
  field and never raises.
- **Never logged by the app:** IPs, user agents, ids, coordinates, place
  names, titles, images, error messages. uvicorn runs with
  `--no-access-log`; Cloud Run's own request log is the only place an IP
  lives.
- **Downloads are counted by a beacon:** `POST /api/download`, body
  exactly `pdf` or `svg` (≤ 16 bytes), rate-limited per client, 204.
  This is the site's second POST route (amends ADR-0007).
- **The owner reads a Cloud Monitoring dashboard** built from one
  log-based counter metric. Both are files in `web/ops/`, created once
  with the `gcloud` commands of [web/docs/USAGE.md](../../web/docs/USAGE.md).
  No public stats page. The wheel is read on pypistats.org.

## Consequences

- No cookie, no banner, no database; nothing to keep when instances stop.
- Counting starts when the owner creates the metric; nothing is backfilled.
- A new event or field means editing `usage.EVENTS`, the metric's labels
  and the dashboard; `web/tests/test_ops.py` checks that they agree. A
  field must stay coarse: nothing that points to a place or a person.
- Download counts are clicks, not finished downloads, and a blocked
  beacon is a lost count. Good enough for trends.

## Alternatives considered

- **Firebase/Google Analytics or another tracker:** cookies or
  fingerprinting, a consent banner, a third-party script under the CSP.
- **A database or Firestore counter:** survives scale-to-zero, but adds a
  service, a role for the runtime account and code to read it back.
- **A public stats page:** the owner asked only to follow it himself.
- **Counting Cloud Run request logs (`POST /api/sundial` with 200):**
  no setup in the app, but no breakdown and no client-side downloads.

## References

- Issue #54; commits 61d163f, 0308990, a620cd3, b6e1e4f.
- [PROJECT_KNOWLEDGE.md § Usage counters](../PROJECT_KNOWLEDGE.md#usage-counters-issue-54-2026-12-19).
