# Alabama Regrid Parcel Validation Pipeline (ArcPy v0.1)

A reproducible **data preparation and quality-control prototype** for the Geographic Focus and Execute Portion of the Model teams. Tested manually in the source notebook on Limestone and Madison County Regrid exports; the packaged command-line script still requires a fresh-session test in ArcGIS Pro.

## What it does

- Discovers a single polygon layer in a county GeoPackage, with optional explicit layer name.
- Audits required field presence, missing values, and repeated source identifiers **without changing source records**.
- Writes aggregate JSON and CSV quality reports.
- Optionally creates new derived polygon feature classes, checks geometry, and projects to an explicitly supplied WKID. Refuses to overwrite existing outputs.

**Not implemented:** Stage 0 analytical-universe construction, CI vulnerability scoring, Stage 1 beneficial-ownership probability modeling, or legal eligibility decisions. Missing ownership fields and duplicate parcel numbers are quality indicators, not evidence of wrongdoing.

## Requirements

- ArcGIS Pro with its included ArcPy Python environment (run from an ArcGIS Pro Notebook or the ArcGIS Pro Python Command Prompt).
- Authorized access to Regrid GeoPackage files. Source files remain on the approved local/shared drive.
- Python standard library only, in addition to ArcPy.

## Directory conventions

The source root contains `Limestone_AL/al_limestone.gpkg` and `Madison_AL/al_madison.gpkg`. Some Regrid packages expose an additional nested workspace; the script searches both layouts. Inspect any error about multiple polygon layers instead of choosing one arbitrarily.

## Run: read-only audit (Windows PowerShell)

From the repository root, set your source root (do not commit this personal path):

```powershell
$env:REGRID_ROOT = 'C:\path\to\Regrid_HuntsvilleAL_Data_27Oct26'
python -m src.run_pipeline --config config/limestone_al.example.json --report-root reports
python -m src.run_pipeline --config config/madison_al.example.json --report-root reports
```

## Optional derived working copy

Only after confirming project permissions and an appropriate projection:

```powershell
python -m src.run_pipeline --config config/limestone_al.example.json --report-root reports --make-copy --output-gdb 'C:\path\to\Alabama_Processing.gdb' --target-wkid 26916
```

This **does not modify** the source GeoPackage. It creates new outputs and stops if a destination already exists. EPSG:26916 is a pilot choice for these northern Alabama counties, **not** a default for all states. Confirm any required geographic transformation before production use.

## Expected initial audit reference (from notebook runs)

| Metric | Limestone | Madison |
|---|---:|---:|
| Polygon records | 64,993 | 206,246 |
| Owner completeness | 95.53% | 99.99% |
| Transfer-date completeness | 50.47% | 56.05% |
| Repeated parcel-number values | 1,320 | 13,395 |
| Repeated `ll_uuid` values | 0 | 0 |

Limestone geometry check: 0 reported errors. Madison geometry check and projected output should be independently verified before claiming those steps complete.

## Tests

```powershell
python -m unittest discover -s tests -v
```

These tests cover pure audit helpers; they do **not** substitute for an ArcPy integration test with authorized local data.

## Data governance

Do not commit Regrid parcel files, raw owner names, mailing addresses, local absolute paths, restricted CI datasets, or parcel-level derived outputs. Review aggregate reports for source licensing and sensitive metadata before sharing. Git ignore rules do not remove files already tracked by Git.

## Next steps

1. Fresh-session test of the packaged CLI on Limestone and Madison.
2. Verify source/import/projected counts and Madison geometry separately.
3. Document county-specific schema differences and create synthetic fixtures.
4. Agree on approved handoff requirements before extending the pipeline to further model stages.
