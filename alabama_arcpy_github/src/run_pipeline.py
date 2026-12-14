"""
USC-NGA CRADA | Alabama Geographic Focus ArcPy Workflow
=======================================================
Purpose
-------
Replicate the Spring 2026 Geographic Focus SOPs for Alabama using ArcPy.
The workflow preserves source Regrid data and writes derived outputs to a project
geodatabase and QA/report folders.

Current pilot counties: Limestone and Madison, Alabama.

Before running
--------------
1. Open the ArcGIS Pro project containing Map1 with the national CI source layers.
2. Update PROJECT_ROOT below for the local/shared-drive workspace.
3. Confirm the Regrid county folders and CRADA_Styles.stylx are available.
4. Run in an ArcGIS Pro Notebook/Python environment with ArcPy.
"""

from pathlib import Path
from collections import Counter, defaultdict
from datetime import datetime, timezone
from uuid import uuid4
import csv
import json
import arcpy

# =============================================================================
# 1. CONFIGURATION - EDIT THIS BLOCK FOR A NEW WORKSPACE/COHORT
# =============================================================================

PROJECT_ROOT = Path(
    r"C:\PATH\TO\Geographic Focus"
)

REGRID_ROOT = (
    PROJECT_ROOT
    / "Regrid_HuntsvilleAL_Data_27Oct26-20261029T205937Z-1-001"
    / "Regrid_HuntsvilleAL_Data_27Oct26"
)

OUTPUT_GDB = PROJECT_ROOT / "Alabama_Processing.gdb"
REPORTS_ROOT = PROJECT_ROOT / "Alabama_Audit_Reports"
GF_ROOT = PROJECT_ROOT / "Alabama_Geographic_Focus"
QA_DIR = GF_ROOT / "QA_Reports"
STYLE_DIR = GF_ROOT / "Styles"
LAYER_TEMPLATE_DIR = GF_ROOT / "Layer_Templates"

TARGET_WKID = 26916  # NAD 1983 UTM Zone 16N
TARGET_SR = arcpy.SpatialReference(TARGET_WKID)

COUNTIES = {
    "Limestone": {"fips": "01083", "folder": "Limestone_AL", "prefix": "al_limestone"},
    "Madison": {"fips": "01089", "folder": "Madison_AL", "prefix": "al_madison"},
}

REQUIRED_FIELDS = [
    "ll_uuid",
    "parcelnumb",
    "owner",
    "mailadd",
    "gisacre",
    "zoning",
    "last_ownership_transfer_date",
]

SECTOR_PREFIXES = {
    "Communications": "CI_Comm_",
    "DIB": "CI_DIB_",
    "Energy": "CI_Energy_",
    "IT": "CI_IT_",
    "Transportation": "CI_Transport_",
}

BUFFER_SCENARIOS = {
    "Statute": "1 Miles",
    "Shadow": "1.5 Miles",
}

for folder in [REPORTS_ROOT, QA_DIR, STYLE_DIR, LAYER_TEMPLATE_DIR]:
    folder.mkdir(parents=True, exist_ok=True)

if not arcpy.Exists(str(OUTPUT_GDB)):
    arcpy.management.CreateFileGDB(str(OUTPUT_GDB.parent), OUTPUT_GDB.name)

aprx = arcpy.mp.ArcGISProject("CURRENT")


# =============================================================================
# 2. REUSABLE HELPERS
# =============================================================================

def get_county_paths(county):
    cfg = COUNTIES[county]
    root = REGRID_ROOT / cfg["folder"]
    return {
        "root": root,
        "geopackage": root / f"{cfg['prefix']}.gpkg",
    }


def find_polygon_layer(gpkg_path):
    """Return the single polygon feature class in a Regrid GeoPackage."""
    candidates = [Path(gpkg_path), Path(gpkg_path) / Path(gpkg_path).name]
    polygons = []

    for candidate in candidates:
        if not arcpy.Exists(str(candidate)):
            continue
        for directory, _, names in arcpy.da.Walk(str(candidate), datatype="FeatureClass"):
            for name in names:
                fc = str(Path(directory) / name)
                if arcpy.Describe(fc).shapeType == "Polygon":
                    polygons.append(fc)

    polygons = list(dict.fromkeys(polygons))
    if len(polygons) != 1:
        raise ValueError(f"Expected one polygon layer in {gpkg_path}; found {len(polygons)}")
    return polygons[0]


def project_if_needed(source_fc, output_fc, target_sr=TARGET_SR):
    """Create a projected working copy while preserving the source dataset."""
    if not arcpy.Exists(output_fc):
        desc = arcpy.Describe(source_fc)
        transformations = arcpy.ListTransformations(
            desc.spatialReference, target_sr, desc.extent
        )
        transformation = transformations[0] if transformations else ""
        arcpy.management.Project(source_fc, output_fc, target_sr, transformation)
    return output_fc


def validate_parcels(feature_class, county):
    """Read-only completeness and duplicate-ID assessment."""
    desc = arcpy.Describe(feature_class)
    lookup = {f.name.lower(): f.name for f in arcpy.ListFields(feature_class)}
    available = [lookup[f.lower()] for f in REQUIRED_FIELDS if f.lower() in lookup]
    missing_fields = [f for f in REQUIRED_FIELDS if f.lower() not in lookup]

    missing_counts = Counter()
    id_fields = [f for f in available if f.lower() in ("ll_uuid", "parcelnumb")]
    id_counts = {f: Counter() for f in id_fields}
    total = 0

    with arcpy.da.SearchCursor(feature_class, available) as cursor:
        for row in cursor:
            total += 1
            for field, value in zip(available, row):
                missing = value is None or (isinstance(value, str) and not value.strip())
                if missing:
                    missing_counts[field] += 1
                elif field in id_counts:
                    id_counts[field][str(value).strip()] += 1

    completeness = []
    for field in available:
        missing = missing_counts[field]
        completeness.append({
            "field": field,
            "total": total,
            "populated": total - missing,
            "missing": missing,
            "completeness_pct": round(((total - missing) / total * 100), 2) if total else 0,
        })

    duplicates = []
    for field, counts in id_counts.items():
        duplicates.append({
            "field": field,
            "repeated_ids": sum(1 for n in counts.values() if n > 1),
            "additional_duplicate_rows": sum(n - 1 for n in counts.values() if n > 1),
        })

    return {
        "county": county,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "feature_class": str(feature_class),
        "feature_count": total,
        "geometry_type": desc.shapeType,
        "coordinate_system": desc.spatialReference.name,
        "wkid": desc.spatialReference.factoryCode,
        "missing_required_fields": missing_fields,
        "attribute_completeness": completeness,
        "duplicate_identifiers": duplicates,
    }


def write_csv(path, rows, fieldnames=None):
    if not rows:
        return
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames or list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)


# =============================================================================
# 3. REGRID IMPORT, PROJECTION AND DATA-QUALITY ASSESSMENT (SOP 6)
# =============================================================================

parcel_sources = {}
parcel_projected = {}
validation_results = []

for county in COUNTIES:
    gpkg = get_county_paths(county)["geopackage"]
    if not arcpy.Exists(str(gpkg)):
        raise FileNotFoundError(f"{county} GeoPackage not found: {gpkg}")

    source_fc = find_polygon_layer(gpkg)
    imported_fc = str(OUTPUT_GDB / f"AL_{county}_Parcels")
    projected_fc = str(OUTPUT_GDB / f"AL_{county}_Parcels_UTM16N")

    if not arcpy.Exists(imported_fc):
        arcpy.management.CopyFeatures(source_fc, imported_fc)

    if int(arcpy.management.GetCount(source_fc)[0]) != int(arcpy.management.GetCount(imported_fc)[0]):
        raise ValueError(f"{county}: source/imported parcel counts do not match")

    geometry_table = str(OUTPUT_GDB / f"AL_{county}_Geometry_Check")
    if not arcpy.Exists(geometry_table):
        arcpy.management.CheckGeometry(imported_fc, geometry_table)
    geometry_errors = int(arcpy.management.GetCount(geometry_table)[0])

    project_if_needed(imported_fc, projected_fc)
    parcel_sources[county] = imported_fc
    parcel_projected[county] = projected_fc

    result = validate_parcels(imported_fc, county)
    result["geometry_errors"] = geometry_errors
    validation_results.append(result)

    county_report_dir = REPORTS_ROOT / f"{county}_AL"
    county_report_dir.mkdir(parents=True, exist_ok=True)
    with open(county_report_dir / f"{county}_Validation.json", "w", encoding="utf-8") as f:
        json.dump(result, f, indent=2)

    print(f"{county}: {result['feature_count']:,} parcels | geometry errors: {geometry_errors}")

comparison_rows = []
duplicate_rows = []
for result in validation_results:
    for item in result["attribute_completeness"]:
        comparison_rows.append({"County": result["county"], **item})
    for item in result["duplicate_identifiers"]:
        duplicate_rows.append({"County": result["county"], **item})

cross_county_dir = REPORTS_ROOT / "Cross_County"
cross_county_dir.mkdir(parents=True, exist_ok=True)
write_csv(cross_county_dir / "Limestone_Madison_Attribute_Comparison.csv", comparison_rows)
write_csv(cross_county_dir / "Limestone_Madison_Duplicates.csv", duplicate_rows)


# =============================================================================
# 4. COUNTY BOUNDARIES (ALABAMA ADAPTATION OF SOP 1)
# =============================================================================

source_maps = aprx.listMaps("Map1")
if len(source_maps) != 1:
    raise ValueError("Expected one source map named 'Map1'.")
source_map = source_maps[0]

county_layers = [
    lyr for lyr in source_map.listLayers()
    if lyr.isFeatureLayer and not lyr.isBroken and lyr.name == "USA_Counties"
]
if len(county_layers) != 1:
    raise ValueError("Expected one USA_Counties layer in Map1.")
counties_fc = county_layers[0].dataSource

county_boundaries = {}
projected_boundaries = {}

for county, cfg in COUNTIES.items():
    local_fc = str(OUTPUT_GDB / f"AL_{county}_Boundary")
    projected_fc = str(OUTPUT_GDB / f"AL_{county}_Boundary_UTM16N")

    if not arcpy.Exists(local_fc):
        temp = arcpy.management.MakeFeatureLayer(
            counties_fc, f"county_{uuid4().hex[:8]}", f"FIPS = '{cfg['fips']}'"
        ).getOutput(0)
        try:
            if int(arcpy.management.GetCount(temp)[0]) != 1:
                raise ValueError(f"{county}: expected one county boundary")
            arcpy.management.CopyFeatures(temp, local_fc)
        finally:
            arcpy.management.Delete(temp)

    project_if_needed(local_fc, projected_fc)
    county_boundaries[county] = local_fc
    projected_boundaries[county] = projected_fc


# =============================================================================
# 5. MAP CONTAINERS AND CI SOURCE INVENTORY
# =============================================================================

map_registry = {}
for county in COUNTIES:
    for map_type in ["CI_Overview", "Coverage"]:
        name = f"AL_{county}_{map_type}"
        maps = aprx.listMaps(name)
        map_obj = maps[0] if maps else aprx.createMap(name, "MAP")
        map_obj.spatialReference = TARGET_SR
        map_registry[(county, map_type)] = map_obj

        boundary_fc = projected_boundaries[county]
        if boundary_fc.lower() not in {
            lyr.dataSource.lower() for lyr in map_obj.listLayers()
            if lyr.supports("DATASOURCE") and not lyr.isBroken
        }:
            layer = map_obj.addDataFromPath(boundary_fc)
            layer.name = f"{county} County Boundary"

        parcel_fc = parcel_projected[county]
        if parcel_fc.lower() not in {
            lyr.dataSource.lower() for lyr in map_obj.listLayers()
            if lyr.supports("DATASOURCE") and not lyr.isBroken
        }:
            layer = map_obj.addDataFromPath(parcel_fc)
            layer.name = f"{county} Regrid Parcels"
            layer.visible = False

ci_layers = [
    lyr for lyr in source_map.listLayers()
    if lyr.isFeatureLayer and lyr.name.startswith("CI_") and not lyr.isBroken
]

ci_inventory = []
for layer in ci_layers:
    desc = arcpy.Describe(layer)
    ci_inventory.append({
        "Layer": layer.name,
        "Source_Category": layer.name.split("_")[1],
        "Geometry": desc.shapeType,
        "CRS": desc.spatialReference.name,
        "WKID": desc.spatialReference.factoryCode,
        "Status": "Accessible",
    })
write_csv(QA_DIR / "CI_Source_Inventory.csv", ci_inventory)
print(f"CI source layers available: {len(ci_layers)}")


# =============================================================================
# 6. SOP 3 - CLIP CI TO EACH COUNTY AND ADD POPULATED OUTPUTS TO MAPS
# =============================================================================

clip_results = []
populated_ci = defaultdict(lambda: defaultdict(list))

for county, boundary in county_boundaries.items():
    for layer in ci_layers:
        output_name = f"{layer.name}_{county}_local"
        output_fc = str(OUTPUT_GDB / output_name)

        try:
            if not arcpy.Exists(output_fc):
                arcpy.analysis.Clip(layer, boundary, output_fc)
            count = int(arcpy.management.GetCount(output_fc)[0])
            status = "Populated" if count else "Empty"
        except Exception as exc:
            count = None
            status = f"ERROR: {exc}"

        clip_results.append({
            "County": county,
            "Source_Layer": layer.name,
            "Output_Feature_Class": output_name,
            "Feature_Count": count,
            "Status": status,
        })

        if count and count > 0:
            sector = next((s for s, p in SECTOR_PREFIXES.items() if layer.name.startswith(p)), None)
            if sector:
                populated_ci[county][sector].append({
                    "source_name": layer.name,
                    "clip_fc": output_fc,
                    "count": count,
                })

write_csv(QA_DIR / "SOP3_CI_Clip_Results.csv", clip_results)

for county in COUNTIES:
    ci_map = map_registry[(county, "CI_Overview")]
    for sector, records in populated_ci[county].items():
        groups = [g for g in ci_map.listLayers() if g.isGroupLayer and g.name == sector]
        group = groups[0] if groups else ci_map.createGroupLayer(sector)

        for record in records:
            fc = record["clip_fc"]
            existing = [
                lyr for lyr in ci_map.listLayers()
                if lyr.supports("DATASOURCE") and not lyr.isBroken
                and lyr.dataSource.lower() == fc.lower()
            ]
            if not existing:
                layer = ci_map.addDataFromPath(fc)
                layer.name = record["source_name"]
                ci_map.addLayerToGroup(group, layer, "BOTTOM")
                ci_map.removeLayer(layer)

    print(f"{county}: {sum(len(v) for v in populated_ci[county].values())} populated CI layers")


# =============================================================================
# 7. SOP 4 - PROJECT CI, CREATE STATUTE/SHADOW BUFFERS, MERGE AND DISSOLVE
# =============================================================================

buffer_registry = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
sector_outputs = defaultdict(lambda: defaultdict(dict))

for county in populated_ci:
    for sector, records in populated_ci[county].items():
        for record in records:
            projected_fc = str(OUTPUT_GDB / f"{record['source_name']}_{county}_UTM16N")
            project_if_needed(record["clip_fc"], projected_fc)
            record["projected_fc"] = projected_fc

        for scenario, distance in BUFFER_SCENARIOS.items():
            for record in records:
                buffer_fc = str(
                    OUTPUT_GDB / f"{record['source_name']}_{county}_{scenario}_Buffer"
                )
                if not arcpy.Exists(buffer_fc):
                    arcpy.analysis.Buffer(
                        record["projected_fc"], buffer_fc, distance,
                        line_side="FULL", line_end_type="ROUND",
                        dissolve_option="ALL", method="PLANAR"
                    )
                buffer_registry[county][sector][scenario].append(buffer_fc)

            inputs = buffer_registry[county][sector][scenario]
            merged_fc = str(OUTPUT_GDB / f"AL_{county}_{sector}_{scenario}_Merged")
            dissolved_fc = str(OUTPUT_GDB / f"AL_{county}_{sector}_{scenario}_Buffer")

            dissolve_input = inputs[0]
            if len(inputs) > 1:
                if not arcpy.Exists(merged_fc):
                    arcpy.management.Merge(inputs, merged_fc)
                dissolve_input = merged_fc

            if not arcpy.Exists(dissolved_fc):
                arcpy.management.Dissolve(dissolve_input, dissolved_fc)

            sector_outputs[county][sector][scenario] = dissolved_fc

sop4_rows = []
for county in sector_outputs:
    coverage_map = map_registry[(county, "Coverage")]
    for sector in sector_outputs[county]:
        for scenario, fc in sector_outputs[county][sector].items():
            sop4_rows.append({
                "County": county,
                "Sector": sector,
                "Scenario": scenario,
                "Distance": BUFFER_SCENARIOS[scenario],
                "Output": Path(fc).name,
                "Feature_Count": int(arcpy.management.GetCount(fc)[0]),
                "WKID": arcpy.Describe(fc).spatialReference.factoryCode,
            })
            if fc.lower() not in {
                lyr.dataSource.lower() for lyr in coverage_map.listLayers()
                if lyr.supports("DATASOURCE") and not lyr.isBroken
            }:
                layer = coverage_map.addDataFromPath(fc)
                layer.name = f"{sector} - {scenario}"

write_csv(QA_DIR / "SOP4_Buffer_Outputs.csv", sop4_rows)
print(f"SOP 4 final sector outputs: {len(sop4_rows)}")


# =============================================================================
# 8. SOP 5 - SELECT REGRID PARCELS INTERSECTING EACH SECTOR BUFFER
# =============================================================================

parcel_selection_results = []

for county in COUNTIES:
    parcels_fc = parcel_projected[county]
    total_parcels = int(arcpy.management.GetCount(parcels_fc)[0])

    for sector in sector_outputs[county]:
        for scenario, buffer_fc in sector_outputs[county][sector].items():
            output_name = f"AL_{county}_{sector}_{scenario}_Parcels"
            output_fc = str(OUTPUT_GDB / output_name)
            temp = arcpy.management.MakeFeatureLayer(
                parcels_fc, f"parcels_{uuid4().hex[:8]}"
            ).getOutput(0)

            try:
                arcpy.management.SelectLayerByLocation(
                    temp, "INTERSECT", buffer_fc, selection_type="NEW_SELECTION"
                )
                selected = int(arcpy.management.GetCount(temp)[0])
                if not arcpy.Exists(output_fc):
                    arcpy.management.CopyFeatures(temp, output_fc)
            finally:
                arcpy.management.Delete(temp)

            parcel_selection_results.append({
                "County": county,
                "Sector": sector,
                "Scenario": scenario,
                "Total_Parcels": total_parcels,
                "Selected_Parcels": selected,
                "Percent_of_County_Parcels": round(selected / total_parcels * 100, 2),
                "Output": output_name,
            })

write_csv(QA_DIR / "SOP5_Parcel_Selection_Results.csv", parcel_selection_results)

# Statute/Shadow QA: Shadow should contain at least as many parcels as Statute.
sop5_qa = []
for county in COUNTIES:
    for sector in sector_outputs[county]:
        statute = next(r for r in parcel_selection_results
                       if r["County"] == county and r["Sector"] == sector and r["Scenario"] == "Statute")
        shadow = next(r for r in parcel_selection_results
                      if r["County"] == county and r["Sector"] == sector and r["Scenario"] == "Shadow")
        sop5_qa.append({
            "County": county,
            "Sector": sector,
            "Statute_Parcels": statute["Selected_Parcels"],
            "Shadow_Parcels": shadow["Selected_Parcels"],
            "QA_Pass": shadow["Selected_Parcels"] >= statute["Selected_Parcels"],
        })

write_csv(QA_DIR / "SOP5_Statute_Shadow_QA.csv", sop5_qa)


# =============================================================================
# 9. FINAL RUN SUMMARY AND SAVE PROJECT
# =============================================================================

run_summary = {
    "project": "USC-NGA CRADA Alabama Geographic Focus",
    "timestamp_utc": datetime.now(timezone.utc).isoformat(),
    "counties": list(COUNTIES),
    "target_wkid": TARGET_WKID,
    "ci_source_layers": len(ci_layers),
    "sop3_clip_tests": len(clip_results),
    "sop3_errors": sum(1 for r in clip_results if r["Feature_Count"] is None),
    "sop4_sector_outputs": len(sop4_rows),
    "sop5_parcel_outputs": len(parcel_selection_results),
    "sop5_qa_passes": sum(1 for r in sop5_qa if r["QA_Pass"]),
    "source_regrid_modified": False,
}

with open(QA_DIR / "Alabama_Workflow_Run_Summary.json", "w", encoding="utf-8") as f:
    json.dump(run_summary, f, indent=2)

aprx.save()

print("\nWORKFLOW COMPLETE")
print(json.dumps(run_summary, indent=2))
print(f"QA/report folder: {QA_DIR}")
print("Final cartographic styling/layouts should be completed manually in ArcGIS Pro.")
