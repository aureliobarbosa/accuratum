# ADR-0019: The library silences only the expected astropy warnings, where it calls astropy

- **Status:** Accepted (2026-12-19; recorded after the fact, from the issue's PROJECT_KNOWLEDGE.md section)
- **Issue:** #65

## Context

Years the spec allows (1901–2100) make ERFA and astropy warn: "dubious
year" from the leap-second table, epv00's "date outside the range
1900-2100 AD", and polar motions outside the bundled IERS tables. None of
them moves the shadow visibly, but `accuratum --year 2030` printed them on
stderr to every user, not only in the tests. A pytest-only filter would
have hidden the symptom from the developer and left it to everyone else.

## Decision

- `core/astronomy.py`, the only module that touches astropy time scales,
  runs its public functions under `silence_expected_warnings()`: a
  `catch_warnings` block with one ignore filter per entry of
  `EXPECTED_WARNINGS`, each matching a category *and* a message regex.
- Every other warning still reaches the caller (tested with a different
  `ErfaWarning` message and a `UserWarning` with the same words).
- **No module-level `warnings.filterwarnings`** anywhere in the library:
  it would change the filters of every program that imports accuratum.
- **Warnings are not errors** in the test suites (no
  `filterwarnings = ["error"]`); both suites end with 0 warnings, so a
  new one is easy to see.

## Consequences

- A new expected warning (a new astropy, a wider year range) is added to
  `EXPECTED_WARNINGS`, with its message, not silenced by category.
- `catch_warnings` swaps the process-wide filter list, so threads calling
  the library at once could leak or drop one of these filters. Harmless,
  and the website computes in worker processes.
- `pyerfa` is a declared dependency: the library imports
  `erfa.ErfaWarning`.

## Alternatives considered

- **Filter in `pyproject.toml`'s pytest settings only:** users would keep
  seeing the warnings.
- **Turn warnings into errors:** a font or deprecation warning from a
  dependency upgrade would fail unrelated tests.

## References

- Issue #65; commits 27081be (library), 4fd1efa (anyio).
- [PROJECT_KNOWLEDGE.md § Expected astropy warnings](../PROJECT_KNOWLEDGE.md#expected-astropy-warnings-issue-65-2026-12-19).
