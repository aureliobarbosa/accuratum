# ADR-0009: GitHub issues are the backlog

- **Status:** Accepted (2026-12-19)
- **Issue:** #43, #44, #45

## Context

The backlog lived in PLAN.md, where items went stale, couldn't be linked
from commits or assigned to the unattended agent, and mixed with the
step history.

## Decision

- **New work is a GitHub issue**, titled `type(area): what`. PLAN.md keeps
  only the goals and the open steps, pointing to issues.
- **Labels: one type plus one or more areas.** Types are GitHub's
  defaults (`bug`, `enhancement`, `documentation`, `question`); areas are
  `area: library`, `area: cli`, `area: website`, `area: process`,
  `area: ci`, matching the package's seams plus the two kinds of non-code
  work. The table is in CLAUDE.md § Working conventions.
- **`agent` starts the unattended workflow** (`claude.yml`); only the owner
  adds it.
- **No `blocked` or priority labels:** GitHub's "blocked by" link does the
  first; with one developer, PLAN.md's status line says what is next.
- Commits end with `(#n)`, the last with `(closes #n)`.

## Consequences

- **Trap:** `gh` in a session is logged in as the owner, so adding `agent`
  or writing the workflow's at-mention in a comment starts the unattended
  workflow. Never do either from a session.
- Context for an issue goes in its body or a comment, with links to the
  docs; the docs name the issue numbers.

## Alternatives considered

- **Keep the backlog in PLAN.md:** see Context.

## References

- Commits 3877f7e, 07c9a39, 7d739ff.
- [PROJECT_KNOWLEDGE.md § GitHub issues and labels](../PROJECT_KNOWLEDGE.md#github-issues-and-labels-issues-4345-2026-12-19).
