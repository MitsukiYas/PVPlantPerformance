"""Phase B1.1: Download PVDAQ System 2107 base CSV files and convert to Parquet.

Downloads the 4 base 2018-2023 Solar Data Prize CSVs (skipping the superseded
2107_electrical_data.csv in favor of 2107_electrical_data_v1.csv, and skipping
2024/2025 increments) into data/raw/, verifies exact row counts before and after
Parquet conversion, and writes clean-named Parquet tables into data/processed/raw_parquet/.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Dict

import duckdb
import requests

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = PROJECT_ROOT / "data" / "raw"
META_DIR = RAW_DIR / "metadata"
PARQUET_DIR = PROJECT_ROOT / "data" / "processed" / "raw_parquet"

S3_BASE = "https://oedi-data-lake.s3.amazonaws.com/pvdaq/2023-solar-data-prize/2107_OEDI"

# Active base files (2018-12-15 to 2023-11-15).
# Skipped intentionally:
#   - 2107_electrical_data.csv (superseded by _v1 per 2025-02-17 changelog: fixed 'iinv' typo)
#   - *_2024.csv, *_2025.csv (post-2023 increments excluded per scope decision)
BASE_FILES: Dict[str, dict] = {
    "electrical": {
        "url": f"{S3_BASE}/data/2107_electrical_data_v1.csv",
        "raw_name": "2107_electrical_data_v1.csv",
        "parquet_name": "electrical_raw.parquet",
    },
    "irradiance": {
        "url": f"{S3_BASE}/data/2107_irradiance_data.csv",
        "raw_name": "2107_irradiance_data.csv",
        "parquet_name": "irradiance_raw.parquet",
    },
    "environment": {
        "url": f"{S3_BASE}/data/2107_environment_data.csv",
        "raw_name": "2107_environment_data.csv",
        "parquet_name": "environment_raw.parquet",
    },
    "meter": {
        "url": f"{S3_BASE}/data/2107_meter_15m_data.csv",
        "raw_name": "2107_meter_15m_data.csv",
        "parquet_name": "meter_15m_raw.parquet",
    },
}

METADATA_URL = f"{S3_BASE}/metadata/2107_system_metadata.json"


def clean_column_name(col: str) -> str:
    """Map raw PVDAQ channel names to readable, explicit column names."""
    c = col.strip()
    if c.lower() in ("measured_on", "timestamp", "datetime"):
        return "measured_on"

    # Known non-inverter signals (keep raw units explicit until B1.2 SI conversion)
    direct_map = {
        "poa_irradiance_o_149574": "poa_irradiance_wm2",
        "ambient_temperature_o_149575": "ambient_temp_f",
        "wind_speed_o_149576": "wind_speed_mph",
        "wind_direction_o_149577": "wind_direction_deg",
        "meter_revenue_grade_ac_output_meter_149578": "meter_ac_power_kw",
    }
    if c in direct_map:
        return direct_map[c]

    # Inverter channels: inv_01_ac_power_inv_149583 -> inv_01_ac_power_kw
    m = re.match(r"^inv_(\d{2})_(ac|dc)_(power|voltage|current)_i?inv_\d+$", c)
    if m:
        inv_num, side, qty = m.groups()
        unit = {"power": "kw", "voltage": "v", "current": "a"}[qty]
        return f"inv_{inv_num}_{side}_{qty}_{unit}"

    return re.sub(r"[^a-zA-Z0-9_]+", "_", c).lower()


def download_file(url: str, dest: Path, chunk_size: int = 1024 * 1024) -> None:
    """Stream-download a file if missing or incomplete."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    head = requests.head(url, timeout=30)
    head.raise_for_status()
    expected_size = int(head.headers.get("Content-Length", 0))

    if dest.exists() and expected_size > 0 and dest.stat().st_size == expected_size:
        print(f"[skip] {dest.name} already downloaded ({expected_size / 1e6:.2f} MB)")
        return

    print(f"[download] {dest.name} ({expected_size / 1e6:.2f} MB)...")
    t0 = time.perf_counter()
    tmp_dest = dest.with_suffix(dest.suffix + ".part")
    with requests.get(url, stream=True, timeout=60) as r:
        r.raise_for_status()
        downloaded = 0
        with open(tmp_dest, "wb") as f:
            for chunk in r.iter_content(chunk_size=chunk_size):
                if chunk:
                    f.write(chunk)
                    downloaded += len(chunk)
    tmp_dest.replace(dest)
    dt = time.perf_counter() - t0
    if expected_size > 0 and dest.stat().st_size != expected_size:
        raise IOError(
            f"Size mismatch for {dest.name}: got {dest.stat().st_size}, expected {expected_size}"
        )
    print(f"[done] {dest.name} downloaded in {dt:.1f}s ({downloaded / 1e6:.2f} MB)")


def count_csv_data_rows(csv_path: Path) -> int:
    """Count exact non-header lines in a CSV file quickly in binary mode."""
    with open(csv_path, "rb") as f:
        lines = sum(buf.count(b"\n") for buf in iter(lambda: f.read(8 * 1024 * 1024), b""))
    return lines - 1  # subtract header


def convert_csv_to_parquet(csv_path: Path, parquet_path: Path) -> dict:
    """Convert raw CSV to ZSTD-compressed Parquet using DuckDB with clean column names."""
    parquet_path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect()

    # Inspect raw header via DuckDB
    rel = con.sql(f"SELECT * FROM read_csv_auto('{csv_path.as_posix()}', header=true, sample_size=20000)")
    raw_cols = rel.columns
    col_mapping = {raw: clean_column_name(raw) for raw in raw_cols}
    if len(set(col_mapping.values())) != len(raw_cols):
        raise ValueError(f"Column name collision detected in {csv_path.name}")

    select_exprs = []
    for raw, clean in col_mapping.items():
        if clean == "measured_on":
            # Preserve raw timestamp string as TIMESTAMP without silent timezone shifting
            select_exprs.append(f'CAST("{raw}" AS TIMESTAMP) AS "{clean}"')
        else:
            select_exprs.append(f'CAST("{raw}" AS DOUBLE) AS "{clean}"')

    select_sql = ", ".join(select_exprs)
    t0 = time.perf_counter()
    con.sql(
        f"""
        COPY (
            SELECT {select_sql}
            FROM read_csv_auto('{csv_path.as_posix()}', header=true, all_varchar=false, nullstr=['', 'NA', 'NaN', 'null', 'None'])
        ) TO '{parquet_path.as_posix()}' (FORMAT PARQUET, COMPRESSION ZSTD)
        """
    )
    dt = time.perf_counter() - t0

    parquet_rows = con.execute(
        f"SELECT COUNT(*) FROM read_parquet('{parquet_path.as_posix()}')"
    ).fetchone()[0]
    ts_bounds = con.execute(
        f"SELECT MIN(measured_on), MAX(measured_on) FROM read_parquet('{parquet_path.as_posix()}')"
    ).fetchone()
    csv_rows = count_csv_data_rows(csv_path)

    # Note: handle possible trailing newline absence
    csv_rows_duck = con.execute(
        f"SELECT COUNT(*) FROM read_csv_auto('{csv_path.as_posix()}', header=true)"
    ).fetchone()[0]
    if parquet_rows != csv_rows_duck:
        raise AssertionError(
            f"Row count mismatch for {csv_path.name}: csv={csv_rows_duck}, parquet={parquet_rows}"
        )

    con.close()
    summary = {
        "csv_file": csv_path.name,
        "parquet_file": parquet_path.name,
        "csv_size_mb": round(csv_path.stat().st_size / 1e6, 2),
        "parquet_size_mb": round(parquet_path.stat().st_size / 1e6, 2),
        "compression_ratio": round(csv_path.stat().st_size / max(parquet_path.stat().st_size, 1), 2),
        "csv_rows_linecount": csv_rows,
        "csv_rows_parsed": csv_rows_duck,
        "parquet_rows": parquet_rows,
        "n_columns": len(raw_cols),
        "min_timestamp": str(ts_bounds[0]),
        "max_timestamp": str(ts_bounds[1]),
        "convert_seconds": round(dt, 2),
        "column_mapping_sample": dict(list(col_mapping.items())[:8]),
    }
    print(
        f"[parquet] {parquet_path.name}: {parquet_rows:,} rows, {len(raw_cols)} cols, "
        f"{summary['csv_size_mb']} MB -> {summary['parquet_size_mb']} MB "
        f"({summary['compression_ratio']}x) in {dt:.1f}s"
    )
    return summary


def main() -> None:
    download_file(METADATA_URL, META_DIR / "2107_system_metadata.json")

    manifest = {}
    for key, spec in BASE_FILES.items():
        csv_path = RAW_DIR / spec["raw_name"]
        parquet_path = PARQUET_DIR / spec["parquet_name"]
        download_file(spec["url"], csv_path)
        manifest[key] = convert_csv_to_parquet(csv_path, parquet_path)

    manifest_path = PARQUET_DIR / "conversion_manifest.json"
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    print(f"\nSaved conversion manifest to {manifest_path}")


if __name__ == "__main__":
    main()
