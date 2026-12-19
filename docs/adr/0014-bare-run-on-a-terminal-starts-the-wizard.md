# ADR-0014: A bare run on a terminal starts the wizard, which only builds an argv

- **Status:** Accepted (2026-12-19)
- **Issue:** #49

## Context

A first-time user of the CLI faces about thirty flags. Issue #49 asks for
a wizard: a few questions, some multiple choice, few options. Two things
had to be settled for good: when it starts without being asked for, and
how it relates to the flags, so that the two never drift apart.

## Decision

- **Entry points.** `accuratum --wizard` (or `-i`) always starts it, even
  without a terminal, so a pipe can feed it. It takes no other argument.
- **A bare `accuratum` starts it only when stdin and stdout are both TTYs**
  (`cli._interactive`). Otherwise a bare run keeps its error, "provide a
  location string or --lat-long", exit status 1: a script or CI job is
  never left waiting on a prompt.
- **The wizard only builds argv lists** and runs each through
  `cli.main`, after printing it as a command (`shlex.join`). Validation,
  geocoding of the run, defaults and file writing stay in `cli.py`. A new
  CLI rule applies to the wizard for free; a new question is a new flag.
- **Only answers that differ from the CLI's defaults become flags**, except
  `--year` and `--period`, always explicit: "the one in progress" is
  resolved and shown when asked, so the printed command draws the same
  half-year whenever it is rerun.
- **Stdlib only** (`input`, injected with `print` and the runner, so
  tests script whole sessions). Questions are in English.
- **Ctrl-C or end of input** before the run exits with status 1 and
  creates nothing.

## Consequences

- A geocoded place is looked up twice, once to confirm it and once by the
  run; the questions in between keep it under Nominatim's 1 request/s.
- PDF and SVG go to `<project folder>/accuratum.<ext>`, using
  `cli.project_dir_name`, so "both half-years" writes two folders that
  don't overwrite each other's file.
- A user who answers north up or 15 min sees exactly which flag does it.

## Alternatives considered

- **A prompt library** (questionary, InquirerPy): arrow-key menus, but a
  dependency for a handful of questions, and harder to script in tests.
- **Starting the wizard on every bare run:** would hang scripts that
  call `accuratum` without arguments (and wait for input in CI).
- **A wizard that builds the `SundialSpec` itself:** duplicates the CLI's
  defaults, folder naming and checks, and teaches no flags.

## References

- Issue #49; commits 85ea149, c4bb7f3, 54f94c4, b2e3b45.
- [PROJECT_KNOWLEDGE.md § Wizard](../PROJECT_KNOWLEDGE.md#wizard-issue-49-2026-12-19).
