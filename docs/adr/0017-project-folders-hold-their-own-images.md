# ADR-0017: A project folder holds its own images, at paths relative to it

- **Status:** Accepted (2026-12-19)
- **Amended 2026-12-19:** `--project DIR --logo X` (or `--compass X`)
  saves the image into the folder; a replaced copy in `images/` is
  deleted; the format `version` becomes 3 (owner's decision, #60
  follow-up).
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
- `--project DIR --logo X` and `--compass X` **save the image**: it is
  copied in as above and `project.json` points at it, so later runs use
  it. A bundled image named on the command line (`accuratum:fig/<file>`)
  is stored as it is. `--logo-rect`, `--compass-rect` and the other
  render flags stay for that run only
  ([ADR-0003](0003-project-folder-format.md)); `--help` says which is which.
- **Saving over a project** replaces `project.json` in one step (a
  temporary file, then `os.replace`) and then deletes the copies in
  `images/` that the old file used and the new one doesn't, plus
  `images/` if that empties it. Files elsewhere in the folder are never
  deleted. No `.bak` is written for an image save: it changes one field
  and keeps the labels; `.bak` stays the `--regenerate` safety net.
- The format `version` is **3**: relative image paths plus this saving.
  Version 2 folders load as they are and are written back as 3 on the
  next save (`--regenerate`, a saved logo). A higher version is refused:
  "saved by a newer accuratum ... Upgrade accuratum", by `--regenerate`
  too, before it writes anything.

## Consequences

- A folder can be zipped, moved or mailed and renders as it is.
- The copy is named after its role, not its file: `images/logo.png`
  whatever the user's file was called.
- A build from before format 3 refuses a format 3 folder ("declares
  version 3 ... Upgrade the package") instead of failing on a missing
  `images/logo.png`.
- Replacing a logo for good is `--project DIR --logo X`; the old copy
  goes, so `images/` holds exactly the project's images. Undoing it means
  giving the old image again.

## Alternatives considered

- **Relative paths that may walk up** (`../logos/x.png`): works only if
  the neighbours move along; and the folder would read files outside it.
- **Embedding the image in `project.json`** (base64): unreadable by hand.
- **Keeping the user's file name**: two overlays can share one
  (`image.png`); the role name never collides.
- **Keeping replaced copies** (as first decided): with the same suffix
  the new copy overwrites the old one anyway, so only some old images
  would survive, and `images/` would stop telling what the project uses.
- **Saving every render flag given with `--project`**: not asked for; a
  one-off `--title` or `--label-fontsize` trial would change the project.

## References

- Issue #60; commits 9c832a9 (copies), 91ff031 (`--project` saves
  images), f4530ca (format 3).
- [PROJECT_KNOWLEDGE.md § Portable project folders](../PROJECT_KNOWLEDGE.md#portable-project-folders-issue-60-2026-12-19).
