"""Phase B6.1: Consultant-Style Technical Report PDF Generator.

Reads verified results from results/tables/ and high-DPI figures from
results/figures/ to produce a concise, owner-first 6-page consulting report:
    docs/technical_report.pdf

Structure (non-chronological, executive-first per Task B6.1):
  Page 1: Executive Summary, KPI Cards & Priority O&M Action Plan
  Page 2: Six-Year Plant Performance Evolution & Temperature Correction
  Page 3: Energy Loss Pareto, Cause Ranking & PR Consistency Check
  Page 4: Fleet Peer Heatmap & Three Actionable O&M Case Studies
  Page 5: Irradiance Sensor Error Study (Thesis Connection: EKO MS-80 & +/-0.5 deg)
  Page 6: Methodology, Validation, Simulated Detector Evaluation, Limitations & References
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Image,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FIG_DIR = PROJECT_ROOT / "results" / "figures"
TABLE_DIR = PROJECT_ROOT / "results" / "tables"
DOCS_DIR = PROJECT_ROOT / "docs"

# Consulting color palette (clean navy + emerald + slate + amber)
NAVY = colors.HexColor("#0f2942")
SLATE = colors.HexColor("#334155")
MUTED = colors.HexColor("#64748b")
LIGHT_BG = colors.HexColor("#f1f5f9")
ACCENT_TEAL = colors.HexColor("#0f766e")
ACCENT_RED = colors.HexColor("#b91c1c")
ACCENT_AMBER = colors.HexColor("#b45309")
BORDER = colors.HexColor("#cbd5e1")
WHITE = colors.white


def _add_header_footer(canvas, doc):
    """Draw subtle running header (pages 2+) and page-numbered footer."""
    canvas.saveState()
    w, h = letter
    if doc.page > 1:
        canvas.setFont("Helvetica", 7.8)
        canvas.setFillColor(MUTED)
        canvas.drawString(0.55 * inch, h - 0.38 * inch, "Farm Solar Array (PVDAQ System 2107) — Technical Performance & Fault Audit")
        canvas.drawRightString(w - 0.55 * inch, h - 0.38 * inch, "892.8 kW DC | Open Telemetry 2018–2023")
        canvas.setStrokeColor(BORDER)
        canvas.setLineWidth(0.5)
        canvas.line(0.55 * inch, h - 0.44 * inch, w - 0.55 * inch, h - 0.44 * inch)

    canvas.setStrokeColor(BORDER)
    canvas.setLineWidth(0.5)
    canvas.line(0.55 * inch, 0.48 * inch, w - 0.55 * inch, 0.48 * inch)
    canvas.setFont("Helvetica", 7.8)
    canvas.setFillColor(MUTED)
    canvas.drawString(0.55 * inch, 0.33 * inch, "Data source: NREL PVDAQ OpenEI 4568 (CC BY 4.0) | Independent Analysis")
    canvas.drawRightString(w - 0.55 * inch, 0.33 * inch, f"Page {doc.page} of 6")
    canvas.restoreState()


def _scaled_image(img_path: Path, max_w: float, max_h: float) -> Image:
    """Create a ReportLab Image preserving exact aspect ratio within (max_w, max_h)."""
    from PIL import Image as PILImage

    with PILImage.open(img_path) as im:
        iw, ih = im.size
    scale = min(max_w / iw, max_h / ih)
    return Image(str(img_path), width=iw * scale, height=ih * scale)


def build_technical_report() -> Path:
    """Generate docs/technical_report.pdf from verified Phase B1-B5 outputs."""
    b2 = json.loads((TABLE_DIR / "b2_summary.json").read_text(encoding="utf-8"))
    b3_params = json.loads((TABLE_DIR / "b3_1_model_params.json").read_text(encoding="utf-8"))
    b3_val = json.loads((TABLE_DIR / "b3_3_validation_metrics.json").read_text(encoding="utf-8"))
    b4_ev = json.loads((TABLE_DIR / "b4_2_events_summary.json").read_text(encoding="utf-8"))
    b4_ml = json.loads((TABLE_DIR / "b4_4_ml_comparison_summary.json").read_text(encoding="utf-8"))
    b5 = json.loads((TABLE_DIR / "b5_summary.json").read_text(encoding="utf-8"))
    b53 = json.loads((TABLE_DIR / "b5_3_sensor_study_summary.json").read_text(encoding="utf-8"))
    annual_df = pd.read_csv(TABLE_DIR / "b5_2_losses_by_year.csv")
    sensor_df = pd.read_csv(TABLE_DIR / "b5_3_sensor_error_cases.csv").set_index("case")

    out_pdf = DOCS_DIR / "technical_report.pdf"
    doc = SimpleDocTemplate(
        str(out_pdf),
        pagesize=letter,
        leftMargin=0.55 * inch,
        rightMargin=0.55 * inch,
        topMargin=0.58 * inch,
        bottomMargin=0.60 * inch,
        title="PV Plant Performance & Fault Audit — PVDAQ System 2107",
    )

    styles = getSampleStyleSheet()
    s_title = ParagraphStyle("TitleCustom", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=16.5, leading=20, textColor=WHITE)
    s_sub = ParagraphStyle("SubCustom", parent=styles["Normal"], fontName="Helvetica", fontSize=9.2, leading=12.5, textColor=colors.HexColor("#cbd5e1"))
    s_h1 = ParagraphStyle("H1Custom", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=12.0, leading=15, textColor=NAVY, spaceBefore=6, spaceAfter=4)
    s_h2 = ParagraphStyle("H2Custom", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=9.6, leading=12.5, textColor=ACCENT_TEAL, spaceBefore=5, spaceAfter=2.5)
    s_body = ParagraphStyle("BodyCustom", parent=styles["Normal"], fontName="Helvetica", fontSize=8.7, leading=12.2, textColor=SLATE, alignment=TA_JUSTIFY, spaceAfter=4)
    s_bullet = ParagraphStyle("BulletCustom", parent=s_body, leftIndent=12, firstLineIndent=-8, spaceAfter=2.5)
    s_small = ParagraphStyle("SmallCustom", parent=styles["Normal"], fontName="Helvetica", fontSize=7.7, leading=10.2, textColor=MUTED, spaceAfter=2)
    s_tbl_hdr = ParagraphStyle("TblHdr", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=7.8, leading=9.8, textColor=WHITE)
    s_tbl_cell = ParagraphStyle("TblCell", parent=styles["Normal"], fontName="Helvetica", fontSize=7.6, leading=9.8, textColor=SLATE)
    s_kpi_val = ParagraphStyle("KpiVal", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=13.0, leading=15.5, textColor=NAVY, alignment=TA_CENTER)
    s_kpi_lbl = ParagraphStyle("KpiLbl", parent=styles["Normal"], fontName="Helvetica", fontSize=7.3, leading=9.3, textColor=MUTED, alignment=TA_CENTER)

    usable_w = letter[0] - 1.10 * inch  # 7.4 in
    story = []

    # =========================================================================
    # PAGE 1 — EXECUTIVE SUMMARY & PRIORITY O&M ACTION PLAN
    # =========================================================================
    banner = Table(
        [[Paragraph("PV Plant Performance &amp; Fault Audit Report", s_title)],
         [Paragraph("Farm Solar Array (NREL PVDAQ 2107)  |  Arbuckle, CA  |  892.8 kW DC (24 × 37.2 kW DC / 30 kW AC)  |  Jan 2018–Nov 2023", s_sub)]],
        colWidths=[usable_w],
    )
    banner.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), NAVY),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (0, 0), 10),
        ("BOTTOMPADDING", (0, 1), (0, 1), 10),
        ("TOPPADDING", (0, 1), (0, 1), 2),
    ]))
    story.append(banner)
    story.append(Spacer(1, 8))

    tot_loss = b5["total_recoverable_fault_loss_mwh"]
    tot_unc = b5["total_recoverable_fault_unc_mwh"]
    ann_loss = b5["avg_annual_fault_loss_mwh_per_yr"]
    clip_mwh = b5["total_non_fault_clipping_mwh"]
    act_mwh = b5["total_actual_valid_mwh"]
    pct_loss = b5["fault_loss_pct_of_actual"]
    top5_share = b5["top_5_inverters_share_pct"]

    story.append(Paragraph("1. Executive Summary", s_h1))
    story.append(Paragraph(
        f"Across 5.85 years of operational telemetry (January 2018 – November 2023; <b>{act_mwh:,.1f} MWh</b> valid gross AC output), "
        f"the 892.8 kW DC Farm Solar Array lost an estimated <b>{tot_loss:.1f} ± {tot_unc:.1f} MWh</b> (<b>{pct_loss:.2f}%</b> of actual output, "
        f"averaging <b>{ann_loss:.1f} MWh/year</b>) to avoidable equipment and site-level faults, compared with design-expected AC clipping of "
        f"<b>{clip_mwh:.1f} MWh</b> (0.79%). Just two fault classes account for <b>86.0%</b> of recoverable losses: inverter shutdowns/trips "
        f"(<b>315.0 ± 8.3 MWh</b>, 57.6%) and silent multi-month string losses (<b>155.1 ± 24.4 MWh</b>, 28.4%) that never raised an inverter-off alarm. "
        f"Losses are concentrated: the top five worst inverters (<b>inv_06, inv_02, inv_07, inv_04, inv_24</b>) drove <b>{top5_share:.1f}%</b> "
        f"of all inverter-level losses. Two silent single-string faults on <b>inv_21</b> and <b>inv_05</b> remained active through the end "
        f"of the dataset and are the first recovery targets. Adding the quantified losses back brings annual weather-corrected "
        f"Performance Ratio (PR') to <b>0.84–0.86</b> every year, close to the healthiest inverters (a consistency check, partly by construction).",
        s_body,
    ))
    story.append(Spacer(1, 4))

    # 4 KPI Cards
    kpi_data = [[
        Paragraph(f"{tot_loss:.0f} ± {tot_unc:.0f} MWh", s_kpi_val),
        Paragraph("86.0%", s_kpi_val),
        Paragraph(f"{top5_share:.1f}%", s_kpi_val),
        Paragraph("0.807 → 0.846", s_kpi_val),
    ], [
        Paragraph(f"Recoverable Fault Loss<br/>({ann_loss:.1f} MWh/yr | {pct_loss:.1f}% gen)", s_kpi_lbl),
        Paragraph("Share from Two Causes<br/>(57.6% Trips + 28.4% Strings)", s_kpi_lbl),
        Paragraph("Share in Top 5 Inverters<br/>(inv_06, 02, 07, 04, 24)", s_kpi_lbl),
        Paragraph("Median Annual PR'<br/>(Actual vs. Fault-Recovered)", s_kpi_lbl),
    ]]
    kpi_tbl = Table(kpi_data, colWidths=[usable_w / 4] * 4)
    kpi_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), LIGHT_BG),
        ("BOX", (0, 0), (0, -1), 0.7, BORDER),
        ("BOX", (1, 0), (1, -1), 0.7, BORDER),
        ("BOX", (2, 0), (2, -1), 0.7, BORDER),
        ("BOX", (3, 0), (3, -1), 0.7, BORDER),
        ("TOPPADDING", (0, 0), (-1, 0), 7),
        ("BOTTOMPADDING", (0, 1), (-1, 1), 7),
        ("TOPPADDING", (0, 1), (-1, 1), 2),
    ]))
    story.append(kpi_tbl)
    story.append(Spacer(1, 8))

    # Priority action plan table (page 1)
    story.append(Paragraph("2. Priority O&amp;M Recommendations", s_h1))
    act_rows = [
        [
            Paragraph("Priority", s_tbl_hdr),
            Paragraph("Target Asset", s_tbl_hdr),
            Paragraph("Observed Fault Signature &amp; Impact", s_tbl_hdr),
            Paragraph("Recommended Inspection / Action", s_tbl_hdr),
            Paragraph("Confidence", s_tbl_hdr),
        ],
        [
            Paragraph("<b>P1</b><br/>Immediate", s_tbl_cell),
            Paragraph("<b>inv_21</b> &amp;<br/><b>inv_05</b>", s_tbl_cell),
            Paragraph("Active unresolved ~1/6 string losses running through Nov 2023 (-16.5% to -17%, I_dc/peer = 0.83). Losing ~10 MWh/yr per unit without an alarm.", s_tbl_cell),
            Paragraph("Measure string currents inside ABB -S1B combiner boxes with clamp ammeter; check string fuses and inspect MC4 terminations.", s_tbl_cell),
            Paragraph("<b>High</b> (inv_21)<br/>Med-High (inv_05*)", s_tbl_cell),
        ],
        [
            Paragraph("<b>P2</b><br/>High", s_tbl_cell),
            Paragraph("<b>inv_06, inv_02,<br/>inv_07, inv_04</b>", s_tbl_cell),
            Paragraph("Top 4 chronic losers: <b>182.3 ± 5.2 MWh</b> combined (35.9% of inverter losses). Consistent with recurring trips, thermal derating, and DC voltage collapse (V_dc/peer = 0.33).", s_tbl_cell),
            Paragraph("Pull inverter fault logs; IR-scan AC disconnects, fuses &amp; heatsinks; clean intake filters/verify cooling fans pre-summer; megger-test DC R_iso.", s_tbl_cell),
            Paragraph("<b>High</b>", s_tbl_cell),
        ],
        [
            Paragraph("<b>P3</b><br/>Operational", s_tbl_cell),
            Paragraph("<b>inv_13 – inv_18</b><br/>&amp; Site Array", s_tbl_cell),
            Paragraph("Simultaneous 6-inverter outage drove July 2023 PR crash (0.70); 2018 wildfire smoke/ash drove <b>~23.5 MWh</b> fleet-wide loss across 39 days.", s_tbl_cell),
            Paragraph("Inspect AC sub-panel/breaker coordination on inv_13–18 feeder; adopt post-wildfire wash trigger when midday fleet PR' drops &gt;8% for ≥5 dry days.", s_tbl_cell),
            Paragraph("<b>Med-High</b>", s_tbl_cell),
        ],
        [
            Paragraph("<b>P4</b><br/>Monitoring", s_tbl_cell),
            Paragraph("SCADA &amp;<br/>POA Sensor", s_tbl_cell),
            Paragraph("1,011 h of inverter SCADA comms dropouts; field POA sensor is misaligned ~9.3° west (104.5 W/m² 15-min error); net meter consistent with an on-site farm load.", s_tbl_cell),
            Paragraph("Deploy peer-current string-loss alert (I_dc/peer &lt; 0.88 for ≥2 h, caught all simulated faults ≥15% with no false alarms); realign POA sensor within ±0.5°–1.0° (IEC Class A).", s_tbl_cell),
            Paragraph("<b>High</b>", s_tbl_cell),
        ],
    ]
    act_tbl = Table(act_rows, colWidths=[0.78 * inch, 0.96 * inch, 2.22 * inch, 2.56 * inch, 0.88 * inch])
    act_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, LIGHT_BG]),
        ("GRID", (0, 0), (-1, -1), 0.45, BORDER),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
    ]))
    story.append(act_tbl)
    story.append(Spacer(1, 5))
    story.append(Paragraph(
        "*Note: inv_05 lacks a DC voltage channel in the raw PVDAQ CSV; its string-loss diagnosis rests on AC power and DC current ratios. "
        "All root-cause interpretations reflect electrical signatures ('consistent with') because no site maintenance logs are published in this open dataset.",
        s_small,
    ))

    # Key Monitoring Caveat Box on Page 1
    callout = Table(
        [[Paragraph(
            "<b>Critical Data Audit Finding for Asset Owners:</b> The site revenue meter reads <b>50–130 kW below the inverter sum</b>, consistent with a behind-the-meter farm irrigation load, "
            "during May–July (28%–38% of daytime intervals) and cannot be used as gross PV output. Furthermore, operational data indicates all 24 inverters have identical "
            "installed capacity (<b>20 modules/string × 6 strings = 120 modules = 37.2 kW DC</b>, clipping at <b>30.0 kW AC</b>)—correcting unlinked 80/120/160/200 module counts in PVDAQ metadata.",
            s_tbl_cell,
        )]],
        colWidths=[usable_w],
    )
    callout.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fffbeb")),
        ("BOX", (0, 0), (-1, -1), 0.7, ACCENT_AMBER),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(Spacer(1, 5))
    story.append(callout)

    # =========================================================================
    # PAGE 2 — SIX-YEAR PERFORMANCE EVOLUTION & TEMPERATURE CORRECTION
    # =========================================================================
    story.append(PageBreak())
    story.append(Paragraph("3. Six-Year Plant Performance Evolution (IEC 61724-1)", s_h1))
    story.append(Paragraph(
        "Gross PV performance was evaluated over 60 valid temperature-corrected months (≥80% synchronized daytime validity, excluding 1,010.5 hours of full and "
        "partial inverter SCADA communications dropouts verified via revenue-meter reconciliation). Because the site operates in California's hot-summer "
        "Sacramento Valley (POA-weighted mean cell temperature <b>41.97 °C</b>, ranging from ~27 °C in winter to ~54 °C in July), standard Performance Ratio (PR) "
        "dips naturally every summer due to Hyundai HiS-M310TI's thermal coefficient (-0.41%/°C). Applying IEC 61724-1 weather-corrected PR' (SAPM open-rack "
        "glass/polymer cell temperature) cuts the Winter−Summer seasonal PR swing by <b>63.2%</b>, clearly exposing four operational regimes: "
        "(1) severe early underperformance in <b>2018</b> (PR' = 0.745), (2) a healthy plateau in <b>2020–2021</b> (PR' = 0.806–0.808), "
        "(3) a mid-year <b>2022</b> slump (PR' = 0.795), and (4) peak fleet performance in <b>2023</b> (PR' = 0.820) interrupted by a sharp isolated crash in July 2023.",
        s_body,
    ))
    story.append(_scaled_image(FIG_DIR / "b2_2_pr_temperature_correction.png", usable_w, 4.15 * inch))
    story.append(Paragraph(
        "Figure 1. Monthly gross inverter Performance Ratio (standard PR vs. weather-corrected PR' at 42.0 °C and STC PR'_25) with monthly POA irradiation and SAPM cell temperature. Gray bands denote months below the 80% valid synchronized data threshold.",
        s_small,
    ))
    story.append(Spacer(1, 6))

    story.append(Paragraph("Annual Generation, Recoverable Fault Losses &amp; PR Reconciliation (2018–2023)", s_h2))
    ann_tbl_rows = [[
        Paragraph("Year", s_tbl_hdr),
        Paragraph("Valid AC (MWh)", s_tbl_hdr),
        Paragraph("Fault Loss (MWh)", s_tbl_hdr),
        Paragraph("Off / String / Derate / Site", s_tbl_hdr),
        Paragraph("Clipping (Non-Fault)", s_tbl_hdr),
        Paragraph("Actual PR'", s_tbl_hdr),
        Paragraph("Recovered PR'", s_tbl_hdr),
        Paragraph("PR Gain", s_tbl_hdr),
    ]]
    for _, r in annual_df.iterrows():
        yr_lbl = f"{int(r['year'])}*" if int(r["year"]) == 2023 else str(int(r["year"]))
        ann_tbl_rows.append([
            Paragraph(f"<b>{yr_lbl}</b>", s_tbl_cell),
            Paragraph(f"{r['actual_valid_mwh']:,.1f}", s_tbl_cell),
            Paragraph(f"<b>{r['fault_loss_mwh']:.1f} ± {r['fault_loss_unc_mwh']:.1f}</b>", s_tbl_cell),
            Paragraph(f"{r['off_loss_mwh']:.1f} / {r['string_loss_mwh']:.1f} / {r['derate_loss_mwh']:.1f} / {r['plant_wide_loss_mwh']:.1f}", s_tbl_cell),
            Paragraph(f"{r['non_fault_clipping_mwh']:.1f} MWh", s_tbl_cell),
            Paragraph(f"{r['actual_pr_corr']:.3f}", s_tbl_cell),
            Paragraph(f"<b>{r['recovered_pr_corr']:.3f}</b>", s_tbl_cell),
            Paragraph(f"+{r['pr_gain_pp']:.1f} pp", s_tbl_cell),
        ])
    ann_tbl_rows.append([
        Paragraph("<b>Total</b>", s_tbl_cell),
        Paragraph(f"<b>{act_mwh:,.1f}</b>", s_tbl_cell),
        Paragraph(f"<b>{tot_loss:.1f} ± {tot_unc:.1f}</b>", s_tbl_cell),
        Paragraph("<b>315.0 / 155.1 / 37.6 / 39.3</b>", s_tbl_cell),
        Paragraph(f"<b>{clip_mwh:.1f} MWh</b>", s_tbl_cell),
        Paragraph("—", s_tbl_cell),
        Paragraph("<b>~0.846</b>", s_tbl_cell),
        Paragraph("—", s_tbl_cell),
    ])
    ann_tbl = Table(ann_tbl_rows, colWidths=[0.52 * inch, 0.85 * inch, 1.08 * inch, 1.85 * inch, 0.92 * inch, 0.72 * inch, 0.82 * inch, 0.64 * inch])
    ann_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("ROWBACKGROUNDS", (0, 1), (-1, -2), [WHITE, LIGHT_BG]),
        ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#e2e8f0")),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
    ]))
    story.append(ann_tbl)
    story.append(Paragraph(
        "*2023 covers January 1 – November 7 (10 complete calendar months). Adding quantified fault losses back to actual generation brings every year's "
        "weather-corrected PR' to 0.839–0.858, near the healthiest inverters (inv_20 = 0.849, inv_11 = 0.842). Because losses are measured against peer inverters, this is a consistency check, not an independent validation.",
        s_small,
    ))

    # =========================================================================
    # PAGE 3 — CAUSE PARETO & INVERTER LOSS RANKING
    # =========================================================================
    story.append(PageBreak())
    story.append(Paragraph("4. Quantified Energy Losses: Cause Ranking &amp; Inverter Pareto", s_h1))
    story.append(Paragraph(
        "To prioritize O&amp;M effort by MWh impact rather than alarm count, each of the <b>2,967</b> non-overlapping fault events (2018–2023) was translated "
        "into lost AC energy with GUM-propagated 95% uncertainty (JCGM 100:2008). Inverter-level faults use the healthy fleet peer median as reference "
        "(immune to POA sensor misalignment), while plant-wide events use the additive pvlib model residual—guaranteeing <b>zero double-counting</b> "
        "when local and site-wide events coincide. Non-fault design AC clipping (62.6 MWh, 0.79%) is isolated separately so expected inverter saturation "
        "at 30.0 kW is never confused with avoidable equipment failure.",
        s_body,
    ))
    story.append(_scaled_image(FIG_DIR / "b5_2_loss_pareto_and_reconciliation.png", usable_w, 4.75 * inch))
    story.append(Paragraph(
        "Figure 2. Top left: cumulative recoverable fault losses with 95% GUM uncertainty vs. non-fault AC clipping. Top right: annual PR' consistency check. Bottom: 24-inverter Pareto ranking showing 42.3% of inverter losses concentrated in the top 5 units and 80% in the top 12.",
        s_small,
    ))
    story.append(Spacer(1, 5))

    # Compact Cause Summary Table
    cause_rows = [[
        Paragraph("Rank &amp; Cause Class", s_tbl_hdr),
        Paragraph("Events", s_tbl_hdr),
        Paragraph("Lost Energy (MWh)", s_tbl_hdr),
        Paragraph("Share (%)", s_tbl_hdr),
        Paragraph("Operational Meaning for O&amp;M", s_tbl_hdr),
    ]]
    cause_notes = {
        "inverter_off": "Complete shutdowns (-100%) from 1-h nuisance trips to 43-day outages (e.g., inv_24, inv_07).",
        "string_loss": "Silent -17% (1/6) or -34% (2/6) DC current drops at normal V_dc; persists for months undetected.",
        "plant_wide_underperformance": "April 2018 site shutdown (13.0 MWh) + Aug–Sep 2018 Mendocino Complex wildfire smoke/ash (~23.5 MWh).",
        "partial_derating": "Voltage-abnormal / MPPT derating (e.g., inv_06/07 DC voltage collapse at V_dc/peer = 0.33).",
    }
    for idx_r, r in enumerate(b5["losses_by_type"], 1):
        cause_rows.append([
            Paragraph(f"<b>#{idx_r} {r['fault_type']}</b>", s_tbl_cell),
            Paragraph(f"{r['n_events']:,}", s_tbl_cell),
            Paragraph(f"<b>{r['lost_mwh']:.1f} ± {r['uncertainty_mwh']:.1f}</b>", s_tbl_cell),
            Paragraph(f"{r['share_pct']:.1f}%", s_tbl_cell),
            Paragraph(cause_notes.get(r["fault_type"], ""), s_tbl_cell),
        ])
    cause_tbl = Table(cause_rows, colWidths=[1.95 * inch, 0.52 * inch, 1.02 * inch, 0.61 * inch, 3.30 * inch])
    cause_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, LIGHT_BG]),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 4.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4.5),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
    ]))
    story.append(cause_tbl)

    # =========================================================================
    # PAGE 4 — FLEET HEATMAP & THREE O&M CASE STUDIES
    # =========================================================================
    story.append(PageBreak())
    story.append(Paragraph("5. Fleet Peer Heatmap &amp; Priority O&amp;M Case Studies", s_h1))
    story.append(Paragraph(
        "Comparing each inverter's daily energy against the fleet median strictly during unclipped daytime intervals (3–29 kW) eliminates POA sensor error "
        "and prevents midday 30 kW saturation from masking missing strings. Six years of inverter health emerge visually below:",
        s_body,
    ))
    story.append(_scaled_image(FIG_DIR / "b3_2_peer_deviation_heatmap.png", usable_w, 3.65 * inch))
    story.append(Paragraph(
        "Figure 3. Daily unclipped deviation from fleet median across all 24 inverters (2018–2023). Solid yellow/orange bands denote persistent 1/6 (-17%) or 2/6 (-34%) string losses; dark red blocks indicate full inverter outages; gray bands indicate SCADA dropouts.",
        s_small,
    ))
    story.append(Spacer(1, 4))

    story.append(Paragraph("Case Study A — Chronic Multi-Mode Trips &amp; Voltage Collapse (inv_06, inv_02, inv_07, inv_04)", s_h2))
    story.append(Paragraph(
        "<b>Impact: 182.3 ± 5.2 MWh combined</b> (35.9% of all inverter losses: inv_06 = 50.5, inv_02 = 49.4, inv_07 = 47.6, inv_04 = 34.8 MWh; <b>Confidence: High</b>). "
        "These four units suffered recurring full-day trips across 2018–2019 and summer 2022, layered over persistent -17% string deficits and acute DC bus voltage "
        "collapses (inv_06 &amp; inv_07 in June 2018 at V_dc/peer = 0.33, -60% power). All four recovered above PR' = 0.78 in 2023. Electrical traces are "
        "<b>consistent with</b> chronic thermal/protection trips, degraded cooling fans or power stages, and intermittent DC ground-fault alarms. "
        "<i>Action:</i> audit inverter fault-code history, IR-inspect heatsinks/disconnects pre-summer, clean fans, and megger-test DC string insulation resistance.",
        s_body,
    ))

    story.append(Paragraph("Case Study B — Silent Multi-Month String Losses (inv_19 Historical; inv_21 &amp; inv_05 Active)", s_h2))
    story.append(Paragraph(
        "<b>Impact: inv_19 lost 24.8 MWh to string losses alone</b> (93% of its losses), exemplified by a 219-day continuous -33.9% deficit in Nov 2018–Jun 2019 "
        "(I_dc/peer = 0.66, V_dc/peer = 1.00, 0.5% zero power—<b>consistent with</b> 2 of 6 strings open-circuited without triggering any inverter-off alarm). "
        "Identical -17% (~1/6 string) bands were <b>still active at the end of the dataset (Nov 2023)</b> on <b>inv_21</b> (running since Feb 2023) "
        "and <b>inv_05</b> (running since Jul 2023, I_dc/peer = 0.83; <b>Confidence: High on inv_19/inv_21, Med-High on inv_05</b>). "
        "<i>Action:</i> clamp-test strings inside the inv_21 and inv_05 combiner boxes, check string fuses, and enable automated peer-current alerts.",
        s_body,
    ))

    story.append(Paragraph("Case Study C — Site-Wide Events: Apr 2018 Shutdown, 2018 Wildfire Soiling &amp; Jul 2023 Feeder Trip", s_h2))
    story.append(Paragraph(
        "<b>Impact: 39.3 ± 7.7 MWh</b> in plant-wide model residuals plus concurrent multi-inverter shutdowns (<b>Confidence: Med-High</b>). "
        "(1) On Apr 8–9, 2018, all 24 inverters and the revenue meter dropped simultaneously to 0 kW under 1,011 W/m² sun (<b>13.0 ± 0.8 MWh</b>, consistent with a grid/site disconnect). "
        "(2) From Jul 26 to Oct 1, 2018, midday fleet output ran -12.6% to -16.6% below pvlib across 18–24 online inverters (<b>~23.5 MWh</b>), matching the exact dates of the "
        "459,123-acre Mendocino Complex Fire in Colusa County (Jul 27 – Sep 18, 2018; CAL FIRE, 2018)—consistent with dense wildfire smoke and ash soiling until autumn rain. "
        "(3) In July 2023, six adjacent units (inv_13–inv_18) tripped together, consistent with an AC sub-panel/feeder trip. "
        "<i>Action:</i> inspect breaker coordination on inv_13–18 and establish a post-wildfire wash trigger.",
        s_body,
    ))

    # =========================================================================
    # PAGE 5 — THESIS SENSOR ERROR STUDY (EKO MS-80 & +/-0.5 DEG)
    # =========================================================================
    story.append(PageBreak())
    story.append(Paragraph("6. Irradiance Sensor Error Study (Link to Thesis: EKO MS-80 &amp; ±0.5° Alignment)", s_h1))
    story.append(Paragraph(
        "Because Performance Ratio scales inversely with measured POA irradiation (PR ∝ 1/H_POA), irradiance measurement error directly distorts plant KPIs. "
        "Using System 2107's 100%-complete 2020 dataset (1,480.2 MWh), measured POA was inverted from the field sensor's empirically verified 187.5° W orientation "
        "into physical direct (DNI) and diffuse (DHI) sky components via iterative Erbs (1982) + Hay–Davies (1980) transposition (closure RMSE = <b>1.7 W/m²</b>, "
        "DHI/GHI = 0.336), then re-transposed across controlled tilt, azimuth, and calibration errors. This directly benchmarks the thesis alignment mechanism "
        "(<b>±0.5°</b> tilt tolerance, 2× stricter than IEC 61724-1:2021 Class A's ±1° tilt / ±2° azimuth) paired with an <b>EKO MS-80</b> ISO 9060:2018 Class A "
        "pyranometer (WRR calibration uncertainty &lt;0.7% at k=1.96, tilt response &lt;±0.2%, 5-year drift &lt;±0.5%) against real System 2107 fault magnitudes.",
        s_body,
    ))
    story.append(_scaled_image(FIG_DIR / "b5_3_sensor_error_study.png", usable_w, 3.25 * inch))
    story.append(Paragraph(
        "Figure 4. Left: monthly PR' distortion across 2020 showing the winter–summer tilt seesaw vs. flat calibration shift. Right: annual and worst-month PR' error compared directly against losing 1 full inverter (3.4 pp ≈ 59 MWh/yr) and the plant's average annual fault loss (5.1 pp ≈ 93.5 MWh/yr).",
        s_small,
    ))
    story.append(Spacer(1, 5))

    # Sensor Error Summary Table
    s_keys = [
        ("Thesis Tilt Tolerance (+0.5°)", "Thesis Tilt (±0.5°)"),
        ("EKO MS-80 Cal Uncertainty (+0.7%, k=1.96)", "EKO MS-80 Cal (±0.7%)"),
        ("EKO MS-80 + Thesis Combined (+0.5°, +0.7% cal)", "Thesis + MS-80 Combined"),
        ("IEC 61724-1 Class A Tilt (+1.0°)", "IEC Class A Tilt (±1.0°)"),
        ("Field Tilt Error (+5.0°)", "Field Tilt (+5.0° steeper)"),
        ("Field Tilt Error (-5.0°)", "Field Tilt (-5.0° flatter)"),
        ("System 2107 Observed Azimuth (+9.3° W)", "Sys 2107 Azimuth (+9.3° W)"),
        ("Bad Calibration / Soiled Sensor (+5.0%)", "Bad Cal / Soiled (+5.0%)"),
        ("Severe Calibration Drift (+10.0%)", "Severe Cal Drift (+10.0%)"),
    ]
    s_rows = [[
        Paragraph("Sensor Scenario", s_tbl_hdr),
        Paragraph("Annual PR' Bias", s_tbl_hdr),
        Paragraph("Worst-Month |Bias|", s_tbl_hdr),
        Paragraph("15-min POA RMSE (p95)", s_tbl_hdr),
        Paragraph("Equiv. MWh/yr", s_tbl_hdr),
        Paragraph("Can It Hide a Real Fault?", s_tbl_hdr),
    ]]
    verdicts = {
        "Thesis Tilt (±0.5°)": "No — negligible (0.03 inv)",
        "EKO MS-80 Cal (±0.7%)": "No — 6× below 1 offline inv",
        "Thesis + MS-80 Combined": "No — 3.5× below 1 offline inv",
        "IEC Class A Tilt (±1.0°)": "No — 2× wider seesaw than ±0.5°",
        "Field Tilt (+5.0° steeper)": "Yes (monthly) — false winter alarms",
        "Field Tilt (-5.0° flatter)": "Yes — hides &gt;1 full inverter in winter!",
        "Sys 2107 Azimuth (+9.3° W)": "Wrecks 15-min model (104.5 W/m²!)",
        "Bad Cal / Soiled (+5.0%)": "Yes — hides 1.14 inverters all year!",
        "Severe Cal Drift (+10.0%)": "Yes — exceeds entire plant fault loss!",
    }
    for key, short_lbl in s_keys:
        r = sensor_df.loc[key]
        is_hl = "Thesis" in short_lbl
        fmt = (lambda x: f"<b>{x}</b>") if is_hl else (lambda x: x)
        s_rows.append([
            Paragraph(fmt(short_lbl), s_tbl_cell),
            Paragraph(fmt(f"{r['annual_pr_bias_pp']:+.2f} pp"), s_tbl_cell),
            Paragraph(fmt(f"{r['max_monthly_abs_bias_pp']:.2f} pp"), s_tbl_cell),
            Paragraph(fmt(f"{r['subdaily_poa_rmse_wm2']:.1f} W/m² ({r['subdaily_poa_p95_err_pct']:.1f}%)"), s_tbl_cell),
            Paragraph(fmt(f"{r['equiv_annual_mwh_masked']:.1f}"), s_tbl_cell),
            Paragraph(fmt(verdicts[short_lbl]), s_tbl_cell),
        ])
    s_tbl = Table(s_rows, colWidths=[1.52 * inch, 0.84 * inch, 0.96 * inch, 1.32 * inch, 0.78 * inch, 1.98 * inch])
    s_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [WHITE, LIGHT_BG]),
        ("BACKGROUND", (0, 1), (-1, 3), colors.HexColor("#ecfdf5")),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3.0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.0),
    ]))
    story.append(s_tbl)
    story.append(Spacer(1, 5))
    story.append(Paragraph(
        "<b>Conclusion for Thesis Defense:</b> Sensor errors degrade PV monitoring via three distinct failure modes: <b>tilt error (±5°)</b> creates a 4.2–5.3 pp "
        "winter–summer seesaw that hides &gt;1 offline inverter in winter; <b>azimuth error (+9.3° W)</b> cancels annually (+0.18 pp) yet wrecks 15-min modeling "
        "(104.5 W/m² RMSE); and <b>calibration drift (+5–10%)</b> permanently masks 68–130 MWh/yr (exceeding the entire plant's annual fault loss). "
        "Maintaining <b>±0.5° alignment with an EKO MS-80</b> suppresses all three modes simultaneously (&lt;1.0 pp monthly PR, 10.8 W/m² sub-daily).",
        s_body,
    ))

    # =========================================================================
    # PAGE 6 — METHODOLOGY, VALIDATION, LIMITATIONS & REFERENCES
    # =========================================================================
    story.append(PageBreak())
    story.append(Paragraph("7. Methodology, Validation &amp; Limitations", s_h1))

    story.append(Paragraph("7.1 Data Audit, Alignment &amp; Expected Power Model Validation", s_h2))
    mp = b3_val["val_combined_physics"]
    ml_lin = b3_val["val_combined_simple_linear"]
    mm = b3_val["val_core_midday_11_15_physics"]
    story.append(Paragraph(
        f"Four base NREL PVDAQ CSVs (466.6 MB, using corrected 2107_electrical_data_v1.csv) were converted to ZSTD Parquet (0 duplicates, 100% row match), "
        f"converted to SI (°F→°C, mph→m/s), and aligned onto a continuous 15-min UTC grid from left-labeled US/Pacific timestamps (verified at lag = 0 min, "
        f"cloud-transient r = 0.912; solar position evaluated at midpoint T + 7.5 min). Quality flags preserve raw measurements non-destructively and isolate "
        f"4,042 full + partial SCADA dropout intervals. The physics expected-power model (pvlib SAPM open-rack cell temp + PVWatts DC with calibrated "
        f"<b>L_sys = {b3_params['calibrated_system_loss_pct']:.2f}%</b> + ABB 30.0 kW AC clipping at η = 98.0%) was calibrated strictly on <b>2020 healthy fleet-median</b> "
        f"data and validated untouched on <b>2021 + healthy 2023</b> (n = {mp['n']:,}): <b>RMSE = {mp['rmse_kw']:.2f} kW ({mp['nrmse_pct_rated']:.1f}% rated)</b>, "
        f"<b>MAE = {mp['mae_kw']:.2f} kW</b>, <b>R² = {mp['r2']:.4f}</b> (midday MAE = {mm['mae_kw']:.2f} kW / {mm['mae_pct_rated']:.1f}% rated), "
        f"beating the simple linear baseline (RMSE = {ml_lin['rmse_kw']:.2f} kW) by 27% at POA ≥ 800 W/m² and 40% at T_cell &gt; 55 °C. Hourly MBE exhibits an "
        f"antisymmetric S-curve (-1.8 kW morning / +1.2 kW afternoon) caused by the field POA sensor's ~9.3° W azimuth offset.",
        s_body,
    ))

    story.append(Paragraph("7.2 Fault Detector Evaluation — SIMULATED Benchmark (Rules vs. Isolation Forest ML)", s_h2))
    tc = b4_ml["target_fault_comparison"]
    story.append(Paragraph(
        "<i>Important disclaimer: Because no maintenance logs exist for System 2107, all recall, false-alarm, and delay metrics below were measured on "
        "<b>SIMULATED</b> faults injected onto verified healthy 3-day windows from strictly reserved 2021 &amp; 2023 days across all 4 seasons (200 target fault cases "
        "+ 64 untouched healthy control windows).</i> Thresholds (-12% unclipped peer drop, I_dc/peer &lt; 0.88, V_dc/peer ∈ [0.92, 1.08], persistence ≥1 h off / ≥2 h partial) "
        "were pre-set from Phase B3.3 validation errors without post-hoc tuning.",
        s_body,
    ))
    det_rows = [[
        Paragraph("Method (2021/2023 Simulated Benchmark)", s_tbl_hdr),
        Paragraph("Target Recall", s_tbl_hdr),
        Paragraph("Control FPR", s_tbl_hdr),
        Paragraph("F1", s_tbl_hdr),
        Paragraph("1-Day MDFS", s_tbl_hdr),
        Paragraph("Fault-Class Diagnosis &amp; O&amp;M Role", s_tbl_hdr),
    ], [
        Paragraph("<b>Rule-Based Detector (Recommended Primary)</b>", s_tbl_cell),
        Paragraph(f"<b>{tc['rule_hit_rate_pct']:.1f}%</b>", s_tbl_cell),
        Paragraph(f"<b>{tc['rule_control_fpr_pct']:.1f}%</b>", s_tbl_cell),
        Paragraph(f"<b>{tc['rule_f1']:.3f}</b>", s_tbl_cell),
        Paragraph("~13–14%", s_tbl_cell),
        Paragraph("<b>100% class accuracy</b> (off/string/derate); zero retraining; primary O&amp;M dispatch.", s_tbl_cell),
    ], [
        Paragraph("Isolation Forest ML (p ≥ 6 / 1.5 h, 2020-trained)", s_tbl_cell),
        Paragraph(f"{tc['ml_p6_hit_rate_pct']:.1f}%", s_tbl_cell),
        Paragraph(f"{tc['ml_p6_control_fpr_pct']:.1f}%", s_tbl_cell),
        Paragraph(f"{tc['ml_p6_f1']:.3f}", s_tbl_cell),
        Paragraph("<b>~8%</b>", s_tbl_cell),
        Paragraph("Binary flag only (missed 1-h trips); opaque score; needs retraining.", s_tbl_cell),
    ], [
        Paragraph("Isolation Forest ML (p ≥ 4 / 1.0 h, 2020-trained)", s_tbl_cell),
        Paragraph(f"{tc['ml_p4_hit_rate_pct']:.1f}%", s_tbl_cell),
        Paragraph(f"{tc['ml_p4_control_fpr_pct']:.1f}%", s_tbl_cell),
        Paragraph(f"{tc['ml_p4_f1']:.3f}", s_tbl_cell),
        Paragraph("<b>~8%</b>", s_tbl_cell),
        Paragraph("Matches recall &amp; catches 8–12% subtle losses; optional weekly watcher.", s_tbl_cell),
    ]]
    det_tbl = Table(det_rows, colWidths=[2.12 * inch, 0.72 * inch, 0.72 * inch, 0.48 * inch, 0.74 * inch, 2.62 * inch])
    det_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), NAVY),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.HexColor("#ecfdf5"), WHITE, LIGHT_BG]),
        ("GRID", (0, 0), (-1, -1), 0.4, BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3.0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.0),
    ]))
    story.append(det_tbl)
    story.append(Spacer(1, 5))

    story.append(Paragraph("7.3 Key Limitations", s_h2))
    lims = [
        "<b>No maintenance, cleaning, or inverter fault-code logs:</b> Diagnoses reflect electrical traces ('consistent with') rather than field-confirmed root causes; all detector accuracy metrics come from clean simulated step faults, so real-world detection will be lower.",
        "<b>Inverter-level telemetry only:</b> Data stops at the 24 string inverters (no string-combiner or module-level MLPE channels), so individual failed modules cannot be pinpointed without field clamp-meter checks.",
        "<b>Sensor &amp; telemetry gaps:</b> inv_05 lacks V_dc; no back-of-module temperature or GHI/DNI/DHI sensors exist; 2023 base data terminates on November 7; no financial tariff or curtailment contract data is modeled.",
    ]
    for lm in lims:
        story.append(Paragraph(f"•  {lm}", s_bullet))
    story.append(Spacer(1, 4))

    story.append(Paragraph("7.4 Data Attribution &amp; Key References", s_h2))
    refs = [
        "1. Deline, C., Perry, K., Deceglie, M., Muller, M., Sekulic, W., &amp; Jordan, D. (2021). <i>Photovoltaic Data Acquisition (PVDAQ) Public Datasets.</i> Open Energy Data Initiative (OEDI), NREL, Submission 4568. https://doi.org/10.25984/1846021 (CC BY 4.0).",
        "2. IEC 61724-1:2021 — <i>Photovoltaic system performance – Part 1: Monitoring</i> (Class A POA alignment: ±1° tilt, ±2° azimuth); ISO 9060:2018 (Class A pyranometers).",
        "3. King, D. L., Boyson, W. E., &amp; Kratochvil, J. A. (2004). <i>Photovoltaic Array Performance Model.</i> Sandia Report SAND2004-3535; Faiman, D. (2008), <i>Prog. Photovolt.</i> 16(4), doi:10.1002/pip.813.",
        "4. Dobos, A. P. (2014). <i>PVWatts Version 5 Manual</i> (NREL/TP-6A20-62641); Holmgren, W. F. et al. (2018), <i>pvlib python</i>, JOSS 3(29), doi:10.21105/joss.00884.",
        "5. Erbs, D. G. et al. (1982), <i>Solar Energy</i> 28(4), doi:10.1016/0038-092X(82)90302-4; Hay &amp; Davies (1980); Ineichen &amp; Perez (2002), doi:10.1016/S0038-092X(02)00045-2.",
        "6. Liu, F. T. et al. (2008), <i>Isolation Forest</i>, IEEE ICDM, doi:10.1109/ICDM.2008.17; JCGM 100:2008 (GUM); CAL FIRE (2018) Mendocino Complex Fire Archive.",
        "7. Datasheets: Hyundai HiS-M310TI (310 W, γ = -0.41%/°C); ABB/FIMER TRIO-27.6-TL-OUTD-US-480 (30.0 kW max AC); EKO MS-80 Pyranometer (ISO 9060 Class A, &lt;0.7% cal unc., &lt;±0.2% tilt).",
    ]
    for rf in refs:
        story.append(Paragraph(rf, s_small))

    doc.build(story, onFirstPage=_add_header_footer, onLaterPages=_add_header_footer)
    print(f"Generated Technical Report PDF: {out_pdf} ({out_pdf.stat().st_size / 1e3:.1f} KB)")
    return out_pdf


if __name__ == "__main__":
    build_technical_report()
