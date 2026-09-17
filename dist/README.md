# dist/

`dist/` no longer holds build output — it is kept only for this pointer.

Since the unified artifact root migration, **all** build output lands under the
repository's single artifact root `build/` (OutputFolder §0 / §9):

- `build/<platform>/<config>/stage/{lib,include}` — install prefix staged by
  `scripts/package.py`
- `build/dist/` — delivery staging root: output of `package`, input of `publish`

Run `python3 scripts/package.py` to build the Rust core and stage
`libkylinmask` + `kylinmask.h` into
`build/<platform>/<config>/stage/{lib,include}`.
