# ADR-0017: A project folder holds its own images, at paths relative to it

- **Status:** Accepted (2026-12-19)
- **Issue:** #60

## Context

`project.json` stored a `--logo`/`--compass` image as an absolute path, so
a folder broke once moved to another directory or machine. Bundled images
were already portable (`accuratum:fig/...`). No path feature of Python
3.12/3.13 removes the dependency on a file outside the folder: a relative
path that walks up (`relative_to(..., walk_up=True)`) or a `file:` URI
(`Path.from_uri`) still points outside it.

## Decision

- An overlay's `image_path` in `project.json` is one of:
  - `accuratum:fig/...`, a bundled image, kept as it is;
  - a POSIX path **relative to the project folder**, written by
    `save_project` for every other image. An image outside the folder is
    first copied to `images/<overlay name><suffix>` (`images/logo.png`);
    a name another overlay still uses gets `-2`, `-3`...; one already
    inside is only made relative;
  - an absolute path, from projects saved before #60: still read; the
    next save (`--regenerate`) copies the file in.
- `load_project` joins relative paths to the folder, so a loaded `Project`
  holds ordinary file paths, and **refuses a path that leads out of the
  folder** (`..`, or a link pointing outside; checked on the resolved path).
- The copy and the checks live in `core/project_io.py`, the one module of
  `core/` that does I/O ([ADR-0002](0002-pure-data-pipeline.md)).
- `--project DIR --logo X` still applies to that run only
  ([ADR-0003](0003-project-folder-format.md)); nothing is copied.
- The format `version` stays 2: the change only adds a value form.

## Consequences

- A folder can be zipped, moved or mailed and renders as it is.
- The copy is named after its role, not its file: `images/logo.png`
  whatever the user's file was called.
- A build from before #60 reading a new folder looks for `images/logo.png`
  in its working directory and fails with "logo file not found".
- Replacing a logo for good means editing `image_path` (a path relative
  to the folder, or an absolute one) or dropping the file in `images/`.

## Alternatives considered

- **Relative paths that may walk up** (`../logos/x.png`): works only if
  the neighbours move along; and the folder would read files outside it.
- **Embedding the image in `project.json`** (base64): unreadable by hand.
- **Keeping the user's file name**: two overlays can share one
  (`image.png`); the role name never collides.

## References

- Issue #60; commit 9c832a9.
- [PROJECT_KNOWLEDGE.md § Portable project folders](../PROJECT_KNOWLEDGE.md#portable-project-folders-issue-60-2026-12-19).
