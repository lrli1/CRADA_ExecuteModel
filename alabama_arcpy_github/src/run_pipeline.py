"""Read-only Regrid parcel audit; optional derived spatial working copies.
Run using the Python environment supplied with ArcGIS Pro.
"""
import argparse
import csv
import json
import os
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

REQUIRED = ('ll_uuid','parcelnumb','owner','mailadd','gisacre','zoning','last_ownership_transfer_date')
IDENTIFIERS = ('ll_uuid','parcelnumb')


def missing(value):
    return value is None or isinstance(value, str) and not value.strip()


def summarize(rows, fields):
    nulls = Counter()
    ids = {name: Counter() for name in IDENTIFIERS if name in fields}
    total = 0
    for row in rows:
        total += 1
        for name, value in zip(fields, row):
            if missing(value):
                nulls[name] += 1
            elif name in ids:
                ids[name][str(value).strip()] += 1
    completeness = [dict(field=f, total=total, populated=total-nulls[f], missing=nulls[f], completeness_pct=round(100*(total-nulls[f])/total, 4) if total else None) for f in fields]
    duplicates = [dict(field=f, distinct_ids=len(counts), repeated_ids=sum(n>1 for n in counts.values()), additional_duplicate_rows=sum(n-1 for n in counts.values() if n>1)) for f, counts in ids.items()]
    return completeness, duplicates, total


def find_polygon(arcpy, gpkg, layer_name=None):
    candidates = []
    # Regrid downloads can expose the workspace directly or through a nested folder.
    for workspace in (gpkg, gpkg / gpkg.name):
        if not arcpy.Exists(str(workspace)):
            continue
        for root, _, names in arcpy.da.Walk(str(workspace), datatype='FeatureClass'):
            for name in names:
                fc = str(Path(root) / name)
                if arcpy.Describe(fc).shapeType == 'Polygon' and fc not in candidates:
                    candidates.append(fc)
    if layer_name:
        candidates = [fc for fc in candidates if Path(fc).name.casefold() == layer_name.casefold()]
    if len(candidates) != 1:
        raise ValueError(f'Expected one polygon layer; found {len(candidates)}: {candidates}')
    return candidates[0]


def run(config_path, source_root, report_root, output_gdb=None, make_copy=False, target_wkid=None):
    try:
        import arcpy
    except ImportError as exc:
        raise RuntimeError('Run this script in the ArcGIS Pro Python environment (ArcPy required).') from exc
    config = json.loads(Path(config_path).read_text(encoding='utf-8'))
    county = config['county']
    state_abbr = config['state_abbr'].lower()
    prefix = config.get('source_prefix', f'{state_abbr}_{county.lower()}')
    folder = config.get('county_folder', f'{county}_{state_abbr.upper()}')
    gpkg = Path(source_root) / folder / f'{prefix}.gpkg'
    if not gpkg.is_file() and not (gpkg / gpkg.name).is_file():
        raise FileNotFoundError(f'GeoPackage not found at {gpkg}; verify county configuration.')
    fc = find_polygon(arcpy, gpkg, config.get('layer_name'))
    desc = arcpy.Describe(fc)
    if desc.spatialReference.factoryCode in (0, None):
        raise ValueError('Input spatial reference is unknown; verify before processing.')
    actual_fields = {f.name.casefold(): f.name for f in arcpy.ListFields(fc)}
    required = config.get('required_fields', list(REQUIRED))
    found = [actual_fields[f.casefold()] for f in required if f.casefold() in actual_fields]
    absent = [f for f in required if f.casefold() not in actual_fields]
    if not found:
        raise ValueError('No configured audit fields found in source.')
    with arcpy.da.SearchCursor(fc, found) as cursor:
        completeness, duplicates, total = summarize(cursor, found)
    count = int(arcpy.management.GetCount(fc)[0])
    if count != total:
        raise RuntimeError(f'Cursor count {total} does not match source feature count {count}')
    result = dict(county=county, state=config['state'], source_format='GeoPackage', source_layer=Path(fc).name, feature_count=total, geometry_type=desc.shapeType, source_wkid=desc.spatialReference.factoryCode, missing_required_fields=absent, attribute_completeness=completeness, duplicate_identifiers=duplicates, field_mapping=config.get('field_mapping', {}), timestamp_utc=datetime.now(timezone.utc).isoformat(), original_source_modified=False)
    if make_copy:
        if not output_gdb or not target_wkid:
            raise ValueError('--make-copy requires --output-gdb and --target-wkid')
        outgdb = Path(output_gdb)
        if not arcpy.Exists(str(outgdb)):
            outgdb.parent.mkdir(parents=True, exist_ok=True)
            arcpy.management.CreateFileGDB(str(outgdb.parent), outgdb.name)
        if arcpy.Describe(str(outgdb)).dataType != 'Workspace':
            raise ValueError('Output GDB is not a valid ArcGIS workspace')
        stem = f'{state_abbr.upper()}_{county}_Parcels'
        copied = str(outgdb / stem)
        projected = str(outgdb / f'{stem}_Projected')
        check = str(outgdb / f'{stem}_Geometry_Check')
        for dest in (copied, projected, check):
            if arcpy.Exists(dest):
                raise FileExistsError(f'Refusing to overwrite existing output: {dest}')
        arcpy.management.CopyFeatures(fc, copied)
        if int(arcpy.management.GetCount(copied)[0]) != total:
            raise RuntimeError('Imported feature count differs from source')
        arcpy.management.CheckGeometry(copied, check)
        errors = int(arcpy.management.GetCount(check)[0])
        result['geometry_errors'] = errors
        result['derived_copy_created'] = copied
        if errors:
            result['projection_status'] = 'skipped: geometry issues require review'
        else:
            arcpy.management.Project(copied, projected, arcpy.SpatialReference(int(target_wkid)))
            if int(arcpy.management.GetCount(projected)[0]) != total:
                raise RuntimeError('Projected feature count differs from source')
            result['projected_wkid'] = arcpy.Describe(projected).spatialReference.factoryCode
            result['projection_status'] = 'completed'
    report_dir = Path(report_root) / f'{county}_{state_abbr.upper()}'
    report_dir.mkdir(parents=True, exist_ok=True)
    (report_dir / 'validation_summary.json').write_text(json.dumps(result, indent=2), encoding='utf-8')
    for filename, data in [('attribute_completeness.csv', completeness), ('identifier_duplicates.csv', duplicates)]:
        with (report_dir / filename).open('w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=list(data[0]) if data else ['field'])
            writer.writeheader()
            writer.writerows(data)
    print(f"{county}: {total:,} records audited; {len(absent)} missing required fields")
    print(f'Reports: {report_dir}')
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config', required=True)
    p.add_argument('--source-root', default=os.getenv('REGRID_ROOT'))
    p.add_argument('--report-root', default=os.getenv('AUDIT_ROOT', 'reports'))
    p.add_argument('--make-copy', action='store_true', help='Create derived feature classes; original source remains unchanged')
    p.add_argument('--output-gdb', default=os.getenv('OUTPUT_GDB'))
    p.add_argument('--target-wkid', type=int)
    args = p.parse_args()
    if not args.source_root:
        p.error('Provide --source-root or set REGRID_ROOT')
    run(args.config, args.source_root, args.report_root, args.output_gdb, args.make_copy, args.target_wkid)

if __name__ == '__main__':
    main()
