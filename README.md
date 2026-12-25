# lean-toolchain-diff

Zero-dependency Python 3.9+ CLI and composite GitHub Action for diffing Lean 4 `lean-toolchain` and `lake-manifest.json` files (v7/v8/v9/v10), estimating rebuild impact, and scanning repositories for Lean 4 / Mathlib upgrade migrations.

## Features

- **Toolchain & Manifest Diff (`diff`)**: Compares two project directories, `lean-toolchain` files, or `lake-manifest.json` files (v7/v8/v9/v10). Parses major/minor/patch/rc/nightly versions, warns on downgrades and release-channel changes, tracks package additions/removals/`rev`/`inputRev`/`url`/`inherited` updates, and estimates rebuild impact (`none`, `package`, `downstream`, `full-toolchain`) with core dependency awareness (`mathlib`, `batteries`, `Qq`, `aesop`, `std`).
- **Curated Migration Scanner (`scan-migrations`)**: Comment- and string-aware Lean 4 source scanner with a built-in migration database covering `v4.33`–`v4.36` Mathlib and Lean 4 changes (`Mathlib.Data.Real.Basic` -> `Mathlib.Basic.Real.Basic`, `Mathlib.Data.Real.Sqrt` -> `Mathlib.Analysis.Real.Sqrt`, `if_pos` -> `ite_eq_left`, `dif_pos` -> `dite_eq_left`, `Set.mem_setOf_eq` -> `Set.mem_ofPred_eq`, `push_neg` -> `push Not`, `Nat.strong_induction_on` branch naming, `module` headers, `Elab.async`, and classic tactics).
- **Toolchain & Manifest Sanity Check (`check-pair`)**: Validates `lean-toolchain` format and `lake-manifest.json` schema, rejecting duplicate package names, non-SHA commit pins, and unpinned git URLs.
- **Zero runtime dependencies**: Pure Python 3.9+ standard library.

## Installation

```bash
pip install --no-deps .
```

Or run directly from source:

```bash
PYTHONPATH=src python3 -m lean_toolchain_diff --help
```

## CLI Usage

### Diff two project states or manifests

```bash
lean-toolchain-diff diff ./old-checkout ./new-checkout \
  --format markdown \
  --fail-on-downgrade \
  --fail-on-removed
```

### Scan for Lean 4 / Mathlib upgrade migrations

```bash
lean-toolchain-diff scan-migrations . \
  --from-version 4.33.0 \
  --to-version 4.36.0 \
  --format text
```

### Validate a `(lean-toolchain, lake-manifest.json)` pair

```bash
lean-toolchain-diff check-pair lean-toolchain lake-manifest.json --format text
```

## GitHub Action

```yaml
name: Lean Toolchain Diff
on: [pull_request]

jobs:
  diff:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - id: tc-diff
        uses: liuhua3251/lean-toolchain-diff@v0.1.0
        with:
          old-path: "base-checkout"
          new-path: "."
          scan-path: "."
          format: "markdown"
          fail-on-downgrade: "true"
          fail-on-removed: "false"
```

### Action Inputs

| Input | Default | Description |
| :--- | :--- | :--- |
| `old-path` | *(required)* | Old directory, `lean-toolchain`, or `lake-manifest.json` |
| `new-path` | *(required)* | New directory, `lean-toolchain`, or `lake-manifest.json` |
| `scan-path` | `""` | Optional repo/file path to run `scan-migrations` |
| `format` | `text` | Output format (`text`, `json`, `markdown`) |
| `fail-on-downgrade` | `false` | Fail when a toolchain downgrade is detected |
| `fail-on-removed` | `false` | Fail when any package is removed |

### Action Outputs

| Output | Description |
| :--- | :--- |
| `toolchain-changed` | `true` or `false` |
| `impact` | `none`, `package`, `downstream`, or `full-toolchain` |
| `packages-changed` | Total added/removed/updated packages |
| `migration-hits` | Total migration hits when `scan-path` is provided |

## License

Apache-2.0. Copyright 2026 liuhua.
