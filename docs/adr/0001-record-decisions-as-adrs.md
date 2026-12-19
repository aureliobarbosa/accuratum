# ADR-0001: Record decisions as ADRs

- **Status:** Accepted (2026-12-19)
- **Issue:** #42

## Context

Decisions, findings, traps and release notes all went into
`docs/PROJECT_KNOWLEDGE.md`, one section per step or issue. At over 2,100
lines it can only be grepped, and a decision is hard to tell apart from a
measurement or from a finding that a later section overturned. Agents
start each session cold, so a decision they can't find is one they may
reopen. The owner pointed at the ADRs of the project foldyard as a clearer
model.

## Decision

Each document answers one question:

| Document | Answers |
|---|---|
| `CLAUDE.md` | How to work: commands, conventions, autonomy, traps every session needs |
| `docs/PLAN.md` | What is left: goals, open steps; the work itself is in GitHub issues |
| `docs/adr/` | Why things are the way they are: decisions and contracts, one file each |
| `docs/PROJECT_KNOWLEDGE.md` | What was found: a dated log of findings, measurements, traps and commits |

- A new decision becomes an ADR in the commit that closes its issue.
- PROJECT_KNOWLEDGE.md takes no new decisions. Findings, traps and lessons
  from an issue are still appended to it, one dated section per issue, and
  the ADR links to that section for the detail.
- The existing sections are not migrated. ADRs 0002–0009 were extracted
  for the decisions agents trip over most; others are written when their
  area is next touched.

## Consequences

- An agent reads the ADR index before changing a finished area, and
  must write a superseding ADR, not just code, to reverse one.
- Older decisions still live only in PROJECT_KNOWLEDGE.md until extracted.

## Alternatives considered

- **Migrate all of PROJECT_KNOWLEDGE.md:** too large for the gain; most of
  it is findings, not decisions.
- **Freeze PROJECT_KNOWLEDGE.md completely:** traps and measurements would
  have no home, or would bloat the ADRs.

## References

- Issue #42; foldyard's `docs/adrs/` (Status / Context / Decision /
  Consequences, supersede instead of rewrite).
