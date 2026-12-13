"""Single-command end-to-end pipeline runner for PVDAQ System 2107 analysis.

Usage:
    python run_all.py                  # Full reproduction (download -> PDF report)
    python run_all.py --skip-download  # Skip S3 download/CSV->Parquet if already cached
    python run_all.py --run-tests      # Also execute pytest verification suite at the end
    python run_all.py --from-stage model  # Resume from a specific stage
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent

STAGES: list[tuple[str, str, str]] = [
    ("download", "src/download.py", "B1.1 — Download base PVDAQ 2107 CSVs & convert to ZSTD Parquet"),
    ("units_time", "src/units_time.py", "B1.2 — SI unit conversion, UTC 15-min grid & timestamp lag audit"),
    ("cleaning", "src/cleaning.py", "B1.3 — Non-destructive quality flags & SCADA dropout reconciliation"),
    ("performance", "src/performance.py", "B2 — IEC 61724-1 PR, temperature-corrected PR' & fleet diagnosis"),
    ("model", "src/model.py", "B3 — pvlib SAPM+PVWatts expected-power calibration & validation"),
    ("detector", "src/detector.py", "B4.1–B4.2 — Physics rule-based fault detection (2018–2023)"),
    ("fault_injection", "src/fault_injection.py", "B4.3 — Simulated fault injection & MDFS benchmark (2021/2023)"),
    ("ml_comparison", "src/ml_comparison.py", "B4.4 — Isolation Forest ML vs. rule-based detector benchmark"),
    ("losses", "src/losses.py", "B5.1–B5.2 — Energy loss quantification, GUM uncertainty & Pareto"),
    ("sensor_error_study", "src/sensor_error_study.py", "B5.3 — Thesis irradiance sensor error study (EKO MS-80 & ±0.5°)"),
    ("build_report", "src/build_report.py", "B6.1 — Compile 6-page consultant Technical Report PDF"),
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Reproduce the complete PVDAQ System 2107 performance & fault-detection pipeline."
    )
    parser.add_argument(
        "--skip-download",
        action="store_true",
        help="Skip Stage 1 (src/download.py) when local raw CSVs and Parquet files are already present.",
    )
    parser.add_argument(
        "--from-stage",
        choices=[name for name, _, _ in STAGES],
        default=None,
        help="Start execution from a specific pipeline stage.",
    )
    parser.add_argument(
        "--run-tests",
        action="store_true",
        help="Run the pytest unit-test suite after completing the pipeline.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    python_exe = sys.executable

    selected = list(STAGES)
    if args.from_stage is not None:
        idx = next(i for i, (name, _, _) in enumerate(selected) if name == args.from_stage)
        selected = selected[idx:]
    elif args.skip_download:
        selected = [s for s in selected if s[0] != "download"]

    print("=" * 78)
    print("PVDAQ System 2107 (Farm Solar Array) — End-to-End Pipeline Runner")
    print(f"Python: {python_exe}")
    print(f"Stages to run: {len(selected)}")
    print("=" * 78)

    t_all = time.perf_counter()
    for step_idx, (name, rel_script, desc) in enumerate(selected, start=1):
        script_path = PROJECT_ROOT / rel_script
        if not script_path.exists():
            print(f"[ERROR] Missing stage script: {script_path}", file=sys.stderr)
            return 1

        print(f"\n[{step_idx}/{len(selected)}] {desc}")
        print(f"    Running: {rel_script}")
        t0 = time.perf_counter()
        result = subprocess.run([python_exe, str(script_path)], cwd=str(PROJECT_ROOT))
        dt = time.perf_counter() - t0
        if result.returncode != 0:
            print(
                f"[FAILED] Stage '{name}' ({rel_script}) exited with code {result.returncode} after {dt:.1f}s.",
                file=sys.stderr,
            )
            return result.returncode
        print(f"    Completed '{name}' in {dt:.1f}s")

    total_dt = time.perf_counter() - t_all
    print("\n" + "=" * 78)
    print(f"All {len(selected)} pipeline stages completed successfully in {total_dt:.1f}s.")
    print(f"Technical Report: {PROJECT_ROOT / 'docs' / 'technical_report.pdf'}")
    print("=" * 78)

    if args.run_tests:
        print("\nRunning pytest verification suite...")
        test_res = subprocess.run([python_exe, "-m", "pytest", "-v"], cwd=str(PROJECT_ROOT))
        return test_res.returncode

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
