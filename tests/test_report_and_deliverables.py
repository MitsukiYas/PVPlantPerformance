"""Phase B6 verification tests for technical report PDF and publishing deliverables."""

import re
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def test_technical_report_pdf_valid_six_pages():
    pdf_path = PROJECT_ROOT / "docs" / "technical_report.pdf"
    assert pdf_path.exists(), "docs/technical_report.pdf missing"
    data = pdf_path.read_bytes()
    assert data.startswith(b"%PDF-"), "Invalid PDF header"
    assert len(data) > 500_000, f"PDF unexpectedly small ({len(data)} bytes)"
    pages = re.findall(rb"/Type\s*/Page\b(?!s)", data)
    assert len(pages) == 6, f"Expected exact 6-page report, got {len(pages)}"


def test_readme_attribution_and_simulated_disclaimer():
    readme = (PROJECT_ROOT / "README.md").read_text(encoding="utf-8")
    assert "10.25984/1846021" in readme, "Missing NREL PVDAQ DOI citation in README.md"
    assert "CC BY 4.0" in readme, "Missing CC BY 4.0 license attribution in README.md"
    assert "SIMULATED" in readme, "Missing explicit simulated-benchmark disclosure in README.md"
    assert "547.0 ± 35.4 MWh" in readme, "Missing headline verified loss figure in README.md"


def test_run_all_stages_exist():
    import run_all

    assert len(run_all.STAGES) == 11
    for _, rel_script, _ in run_all.STAGES:
        assert (PROJECT_ROOT / rel_script).exists(), f"Missing stage script: {rel_script}"
