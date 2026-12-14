# Alabama Geographic Focus ArcPy Workflow

This package adapts the Spring 2026 USC-NGA CRADA Geographic Focus SOPs into a reusable ArcPy workflow for the Alabama pilot. The current implementation has been tested conceptually around Limestone and Madison Counties and is structured so additional counties can be added through configuration rather than by rewriting the workflow.

## Current scope

The pipeline supports:

- Regrid parcel import from county GeoPackages
- parcel geometry, schema, completeness, and duplicate-ID QA
- county boundary preparation
- critical-infrastructure source validation and county clipping (SOP 3)
- sector-level statutory and shadow buffer processing (SOP 4)
- Regrid parcel selection by buffer intersection (SOP 5)
- CSV/JSON audit outputs and run summaries
- ArcGIS Pro map preparation for manual cartographic finishing

The workflow preserves source Regrid datasets and writes derived outputs to a separate processing geodatabase.

## Repository structure

```text
alabama_arcpy_github/
├── README.md
├── .gitignore
├── config/
│   ├── limestone_al.example.json
│   └── madison_al.example.json
├── src/
│   └── run_pipeline.py
└── tests/
    └── test_helpers.py
```

## Requirements

- ArcGIS Pro with ArcPy
- access to the team ArcGIS Pro project containing the national CI source map (`Map1` in the Fall 2026 project)
- authorized Regrid county GeoPackages stored outside GitHub
- Python 3 environment supplied with ArcGIS Pro

## Before running

1. Copy `src/run_pipeline.py` into the ArcGIS Pro project environment or run it from an ArcGIS Pro Notebook/Python environment.
2. Edit the `PROJECT_ROOT` and, if necessary, `REGRID_ROOT` configuration near the top of the script.
3. Confirm the county folder names and prefixes in `COUNTIES`.
4. Confirm the ArcGIS Pro project contains the national CI source layers and `USA_Counties` layer in the expected source map.
5. Run the workflow against working copies/derived outputs only. Do not edit the original Regrid source data.

## Pilot counties

- Limestone County, Alabama
- Madison County, Alabama

Example county configuration files are included for documentation and future refactoring. The current script keeps the active county registry in one configuration block at the top so a future cohort has one place to edit.

## Outputs

Generated outputs are intentionally excluded from GitHub. Typical outputs include:

- `Alabama_Processing.gdb`
- parcel QA CSV/JSON reports
- CI clip audit tables
- sector buffer outputs
- parcel-selection outputs
- execution/run summaries
- final ArcGIS Pro maps and layouts

Store these in the approved shared-drive project workspace rather than in the repository.

## Next development steps

1. Add Marshall and Morgan Counties to the county configuration after source paths are confirmed.
2. Move the county registry into external JSON/YAML configuration once the team agrees on the interface.
3. Expand automated tests around naming, configuration validation, and non-ArcPy helper functions.
4. Standardize the Geographic Focus output schema for downstream Stage 0 / Stage 1 integration.
5. Preserve reviewed `.lyrx` templates and `CRADA_Styles.stylx` in the shared-drive handoff package where licensing and project policy permit.

## Data governance

Do not commit Regrid source data, processing geodatabases, generated parcel outputs, credentials, local absolute-path configuration files, or other restricted/licensed project data to GitHub. The repository should contain code, example configurations, tests, and documentation only.
