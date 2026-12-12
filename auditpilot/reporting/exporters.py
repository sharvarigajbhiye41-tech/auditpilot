from datetime import datetime, timezone
import html
import json
from pathlib import Path
from typing import Any

from google.adk.models import BaseLlm

from auditpilot.reporting.builder import build_audit_report, sanitize_report_data
from auditpilot.reporting.pdf_writer import (
    CONTENT_WIDTH,
    FONT_BOLD,
    FONT_REGULAR,
    MARGIN_LEFT,
    MARGIN_RIGHT,
    PAGE_HEIGHT,
    PAGE_WIDTH,
    AuditPdfDocument,
)


PROJECT_ROOT = Path(__file__).resolve().parents[2]
REPORTS_DIR = PROJECT_ROOT / "reports"


def _unique_report_stem(output_dir: Path, prefix: str = "audit_report") -> str:
    """Create a timestamped filename stem that avoids overwriting existing reports."""
    output_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    stem = f"{prefix}_{ts}"
    counter = 1
    while any(
        (output_dir / f"{stem}.{ext}").exists() for ext in ("pdf", "html", "json")
    ):
        stem = f"{prefix}_{ts}_{counter:02d}"
        counter += 1
    return stem


def export_report_json(report: dict[str, Any], output_path: Path) -> Path:
    """Export the audit report dictionary as formatted JSON."""
    if not isinstance(report, dict):
        raise ValueError("Report payload must be a dictionary.")
    safe_report = sanitize_report_data(report)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(safe_report, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return output_path


def _badge_class(severity: str) -> str:
    return {
        "Critical": "badge-critical",
        "High": "badge-high",
        "Medium": "badge-medium",
        "Low": "badge-low",
    }.get(severity, "badge-low")


def export_report_html(report: dict[str, Any], output_path: Path) -> Path:
    """Export a clean, browser-ready HTML audit report."""
    if not isinstance(report, dict):
        raise ValueError("Report payload must be a dictionary.")
    safe = sanitize_report_data(report)
    meta = safe.get("metadata") or {}
    summary = safe.get("executive_summary") or {}
    findings = safe.get("detailed_findings") or []
    ai = safe.get("ai_analysis") or {}
    risk_dist = summary.get("risk_distribution") or {}

    def esc(val: Any) -> str:
        return html.escape(str(val if val is not None else ""))

    observations_html = "".join(
        f"<li>{esc(obs)}</li>" for obs in (summary.get("important_observations") or [])
    )

    risk_rows_html = "".join(
        f"<tr><td><span class='badge {_badge_class(level)}'>{esc(level)}</span></td>"
        f"<td>{esc(risk_dist.get(level, 0))}</td></tr>"
        for level in ("Critical", "High", "Medium", "Low")
    )

    overview_rows_html = ""
    findings_cards_html = ""
    for f in findings:
        sev = f.get("risk_severity", "Low")
        exposure = f.get("financial_exposure")
        exp_str = f"INR {exposure:,.2f}" if isinstance(exposure, (int, float)) else "N/A"
        sample_ids = f.get("affected_transaction_ids") or []
        ids_str = ", ".join(sample_ids) if sample_ids else "None"
        if f.get("transaction_ids_truncated"):
            ids_str += " (truncated)"

        overview_rows_html += (
            f"<tr>"
            f"<td><code>{esc(f.get('finding_id'))}</code></td>"
            f"<td>{esc(f.get('title'))}</td>"
            f"<td><span class='badge {_badge_class(sev)}'>{esc(sev)}</span></td>"
            f"<td>{esc(f.get('determination'))}</td>"
            f"<td>{esc((f.get('evidence') or {}).get('flagged_count', 0))}</td>"
            f"<td>{esc(exp_str)}</td>"
            f"</tr>"
        )

        actions_html = "".join(
            f"<li>{esc(act)}</li>" for act in (f.get("recommended_investigation_action") or [])
        )
        findings_cards_html += (
            f"<div class='finding-card'>"
            f"<div class='finding-head'>"
            f"<span class='badge {_badge_class(sev)}'>{esc(sev)}</span> "
            f"<strong>{esc(f.get('finding_id'))}</strong>: {esc(f.get('title'))}"
            f"</div>"
            f"<p><strong>Determination:</strong> {esc(f.get('determination'))} | "
            f"<strong>Financial Exposure:</strong> {esc(exp_str)}</p>"
            f"<p><strong>Policy Reference:</strong> {esc(f.get('applicable_policy_reference'))}</p>"
            f"<p><strong>Description:</strong> {esc(f.get('description'))}</p>"
            f"<p><strong>Evidence:</strong> {esc(f.get('evidence_summary'))}</p>"
            f"<p><strong>Affected IDs:</strong> <code>{esc(ids_str)}</code></p>"
            f"<p><strong>Recommended Investigation Actions:</strong></p><ul>{actions_html}</ul>"
            f"</div>"
        )

    if not findings:
        overview_rows_html = "<tr><td colspan='6'>No audit findings recorded.</td></tr>"
        findings_cards_html = "<p>No detailed audit findings were available.</p>"

    ai_banner = ""
    if not ai.get("available", False):
        ai_banner = (
            f"<div class='notice-warn'><strong>AI Commentary Unavailable:</strong> "
            f"{esc(ai.get('unavailable_reason') or 'Deterministic fallback active.')}</div>"
        )
    hyps_html = "".join(f"<li>{esc(h)}</li>" for h in (ai.get("root_cause_hypotheses") or []))
    recs_html = "".join(f"<li>{esc(r)}</li>" for r in (ai.get("actionable_recommendations") or []))

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>AuditPilot Report - {esc(meta.get('report_id'))}</title>
  <style>
    body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #f4f6f9; color: #1f2937; margin: 0; padding: 24px; line-height: 1.5; }}
    .container {{ max-width: 1080px; margin: 0 auto; background: #ffffff; border-radius: 10px; box-shadow: 0 2px 12px rgba(15,23,42,0.08); overflow: hidden; }}
    header {{ background: #142b47; color: #ffffff; padding: 28px 32px; }}
    header h1 {{ margin: 0 0 6px; font-size: 26px; }}
    header .meta {{ font-size: 13px; color: #cbd5e1; }}
    section {{ padding: 24px 32px; border-bottom: 1px solid #e5e7eb; }}
    h2 {{ color: #142b47; margin-top: 0; font-size: 19px; border-bottom: 2px solid #2d5f9a; padding-bottom: 6px; }}
    .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 14px; margin: 16px 0; }}
    .kpi {{ background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 14px; }}
    .kpi .label {{ font-size: 12px; color: #64748b; text-transform: uppercase; }}
    .kpi .val {{ font-size: 20px; font-weight: 700; color: #0f172a; margin-top: 4px; }}
    table {{ width: 100%; border-collapse: collapse; margin-top: 12px; font-size: 14px; }}
    th, td {{ border: 1px solid #e2e8f0; padding: 9px 10px; text-align: left; vertical-align: top; }}
    th {{ background: #1e3a5f; color: #ffffff; }}
    tr:nth-child(even) td {{ background: #f8fafc; }}
    .badge {{ display: inline-block; padding: 2px 8px; border-radius: 4px; font-size: 12px; font-weight: 700; color: #ffffff; }}
    .badge-critical {{ background: #b91c1c; }}
    .badge-high {{ background: #c2410c; }}
    .badge-medium {{ background: #b45309; }}
    .badge-low {{ background: #475569; }}
    .finding-card {{ border: 1px solid #cbd5e1; border-radius: 8px; padding: 16px; margin-bottom: 14px; background: #fcfdff; }}
    .finding-head {{ font-size: 15px; margin-bottom: 8px; }}
    .notice-warn {{ background: #fffbeb; border: 1px solid #f59e0b; color: #92400e; padding: 12px 14px; border-radius: 6px; margin-bottom: 14px; }}
    code {{ background: #f1f5f9; padding: 2px 5px; border-radius: 4px; font-size: 12.5px; }}
    footer {{ padding: 16px 32px; font-size: 12px; color: #64748b; background: #f8fafc; }}
  </style>
</head>
<body>
  <div class="container">
    <header>
      <h1>AuditPilot &mdash; Automated Financial Audit &amp; Risk Report</h1>
      <div class="meta">
        Report ID: {esc(meta.get('report_id'))} |
        Generated (UTC): {esc(meta.get('generated_at'))} |
        Status: <strong>{esc(summary.get('overall_audit_status'))}</strong> |
        AI Analysis: {esc(ai.get('status', 'UNAVAILABLE'))}
      </div>
    </header>

    <section>
      <h2>Executive Summary</h2>
      <div class="kpi-grid">
        <div class="kpi"><div class="label">Transactions Analyzed</div><div class="val">{esc(summary.get('total_transactions_analyzed', 0))}</div></div>
        <div class="kpi"><div class="label">Audit Checks Run</div><div class="val">{esc(summary.get('audit_checks_performed', 0))}</div></div>
        <div class="kpi"><div class="label">Flagged Findings</div><div class="val">{esc(summary.get('flagged_findings_count', 0))}</div></div>
        <div class="kpi"><div class="label">Confirmed Violations</div><div class="val">{esc(summary.get('confirmed_violation_count', 0))}</div></div>
        <div class="kpi"><div class="label">Overall Status</div><div class="val">{esc(summary.get('overall_audit_status'))}</div></div>
      </div>
      <h3>Risk Distribution</h3>
      <table>
        <thead><tr><th>Risk Severity</th><th>Finding Count</th></tr></thead>
        <tbody>{risk_rows_html}</tbody>
      </table>
      <h3>Important Observations</h3>
      <ul>{observations_html}</ul>
    </section>

    <section>
      <h2>Findings Overview</h2>
      <table>
        <thead>
          <tr><th>Finding ID</th><th>Title</th><th>Severity</th><th>Determination</th><th>Flagged Records</th><th>Financial Exposure</th></tr>
        </thead>
        <tbody>{overview_rows_html}</tbody>
      </table>
    </section>

    <section>
      <h2>Detailed Audit Findings</h2>
      {findings_cards_html}
    </section>

    <section>
      <h2>AI-Generated Analysis &amp; Recommendations</h2>
      {ai_banner}
      <p><strong>Executive Explanation:</strong> {esc(ai.get('executive_explanation'))}</p>
      <p><strong>Risk Interpretations:</strong> {esc(ai.get('risk_interpretations'))}</p>
      <p><strong>Root-Cause Hypotheses (Clearly Labeled):</strong></p>
      <ul>{hyps_html}</ul>
      <p><strong>Actionable Recommendations:</strong></p>
      <ul>{recs_html}</ul>
      <p><strong>Final Audit Conclusion:</strong> {esc(ai.get('final_audit_conclusion'))}</p>
    </section>

    <footer>
      AuditPilot Read-Only Audit Report | Deterministic audit check outputs remain the authoritative source of truth.
    </footer>
  </div>
</body>
</html>
"""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html_doc, encoding="utf-8")
    return output_path


def export_report_pdf(report: dict[str, Any], output_path: Path) -> Path:
    """Export a formatted multi-page PDF report with cover page, TOC, tables, and page numbers."""
    if not isinstance(report, dict):
        raise ValueError("Report payload must be a dictionary.")
    safe = sanitize_report_data(report)
    meta = safe.get("metadata") or {}
    summary = safe.get("executive_summary") or {}
    findings = safe.get("detailed_findings") or []
    ai = safe.get("ai_analysis") or {}
    risk_dist = summary.get("risk_distribution") or {}

    doc = AuditPdfDocument()

    # --- Page 1: Cover Page ---
    cover = doc.new_page()
    cover.rect(0, PAGE_HEIGHT - 230.0, PAGE_WIDTH, 230.0, fill_rgb=(0.08, 0.19, 0.34))
    cover.text(MARGIN_LEFT, PAGE_HEIGHT - 95.0, "AUDITPILOT", font=FONT_BOLD, size=28.0, rgb=(1.0, 1.0, 1.0))
    cover.text(
        MARGIN_LEFT,
        PAGE_HEIGHT - 128.0,
        "AI-Powered Financial Audit & Risk Copilot",
        font=FONT_REGULAR,
        size=14.0,
        rgb=(0.82, 0.88, 0.96),
    )
    cover.text(
        MARGIN_LEFT,
        PAGE_HEIGHT - 164.0,
        "Automated Financial Audit Report",
        font=FONT_BOLD,
        size=18.0,
        rgb=(0.95, 0.97, 1.0),
    )

    status_label = str(summary.get("overall_audit_status", "INCOMPLETE"))
    status_rgb = (0.75, 0.14, 0.14) if status_label == "ATTENTION_REQUIRED" else (0.14, 0.45, 0.24)
    cover.rect(MARGIN_LEFT, PAGE_HEIGHT - 280.0, 210.0, 28.0, fill_rgb=status_rgb)
    cover.text(
        MARGIN_LEFT + 12.0,
        PAGE_HEIGHT - 270.0,
        f"STATUS: {status_label}",
        font=FONT_BOLD,
        size=11.0,
        rgb=(1.0, 1.0, 1.0),
    )

    # Metadata box on Cover
    cover.rect(
        MARGIN_LEFT,
        320.0,
        CONTENT_WIDTH,
        190.0,
        fill_rgb=(0.96, 0.97, 0.99),
        stroke_rgb=(0.78, 0.83, 0.89),
        line_width=0.8,
    )
    cover_rows = [
        ("Report ID", str(meta.get("report_id", "N/A"))),
        ("Generated At (UTC)", str(meta.get("generated_at", "N/A"))),
        (
            "Audit Period",
            f"{(meta.get('audit_period') or {}).get('start', 'N/A')} to "
            f"{(meta.get('audit_period') or {}).get('end', 'N/A')}",
        ),
        ("Transactions Analyzed", f"{summary.get('total_transactions_analyzed', 0):,}"),
        ("Audit Checks Performed", str(summary.get("audit_checks_performed", 0))),
        ("Flagged Findings", str(summary.get("flagged_findings_count", 0))),
        ("AI Commentary", str(ai.get("status", "UNAVAILABLE"))),
    ]
    cy = 482.0
    for label, val in cover_rows:
        cover.text(MARGIN_LEFT + 16.0, cy, f"{label}:", font=FONT_BOLD, size=10.0, rgb=(0.14, 0.24, 0.38))
        cover.text(MARGIN_LEFT + 175.0, cy, val[:58], font=FONT_REGULAR, size=10.0, rgb=(0.18, 0.20, 0.26))
        cy -= 22.0

    # --- Page 2: Table of Contents placeholder ---
    toc_page = doc.new_page()

    # --- Page 3+: Body Sections ---
    doc.new_page()
    doc.draw_heading("1. Executive Summary & Risk Distribution", level=1)
    doc.draw_table(
        ["Metric", "Value"],
        [
            ["Total Transactions Analyzed", f"{summary.get('total_transactions_analyzed', 0):,}"],
            ["Audit Checks Performed", str(summary.get("audit_checks_performed", 0))],
            ["Flagged Findings", str(summary.get("flagged_findings_count", 0))],
            ["Confirmed Violations", str(summary.get("confirmed_violation_count", 0))],
            ["Potential Risks / Exceptions", str(summary.get("potential_risk_count", 0))],
            ["Overall Audit Status", status_label],
        ],
        [240.0, CONTENT_WIDTH - 240.0],
    )

    doc.draw_heading("Risk Distribution", level=2)
    doc.draw_table(
        ["Severity Level", "Number of Findings"],
        [[level, str(risk_dist.get(level, 0))] for level in ("Critical", "High", "Medium", "Low")],
        [240.0, CONTENT_WIDTH - 240.0],
    )

    doc.draw_heading("Important Observations", level=2)
    for obs in summary.get("important_observations") or []:
        doc.draw_paragraph(f"* {obs}", size=9.5, indent=6.0)

    doc.draw_heading("2. Findings Summary Table", level=1)
    if findings:
        summary_rows = []
        for f in findings:
            exp = f.get("financial_exposure")
            exp_str = f"INR {exp:,.2f}" if isinstance(exp, (int, float)) else "N/A"
            summary_rows.append([
                f.get("finding_id", ""),
                f.get("risk_severity", ""),
                f.get("determination", ""),
                str((f.get("evidence") or {}).get("flagged_count", 0)),
                exp_str,
            ])
        doc.draw_table(
            ["Finding ID", "Severity", "Determination", "Count", "Exposure"],
            summary_rows,
            [155.0, 62.0, 125.0, 48.0, CONTENT_WIDTH - 390.0],
            font_size=8.0,
        )
    else:
        doc.draw_paragraph("No audit findings were recorded.")

    doc.draw_heading("3. Detailed Audit Findings", level=1)
    for f in findings:
        doc.draw_finding_block(f)

    doc.draw_heading("4. AI-Generated Analysis & Recommendations", level=1)
    if not ai.get("available", False):
        doc.draw_paragraph(
            f"[AI COMMENTARY UNAVAILABLE] {ai.get('unavailable_reason', '')}",
            size=9.5,
            bold=True,
            rgb=(0.68, 0.32, 0.04),
        )
    doc.draw_heading("Executive Explanation", level=2)
    doc.draw_paragraph(ai.get("executive_explanation", ""))

    doc.draw_heading("Risk Interpretations", level=2)
    doc.draw_paragraph(ai.get("risk_interpretations", ""))

    doc.draw_heading("Root-Cause Hypotheses (Clearly Labeled)", level=2)
    for hyp in ai.get("root_cause_hypotheses") or []:
        doc.draw_paragraph(f"* {hyp}", size=9.5, indent=6.0)

    doc.draw_heading("Actionable Recommendations", level=2)
    for rec in ai.get("actionable_recommendations") or []:
        doc.draw_paragraph(f"* {rec}", size=9.5, indent=6.0)

    doc.draw_heading("Final Audit Conclusion", level=2)
    doc.draw_paragraph(ai.get("final_audit_conclusion", ""), bold=True)

    # Populate Table of Contents on Page 2 using exact recorded page numbers
    toc_page.text(
        MARGIN_LEFT,
        PAGE_HEIGHT - 72.0,
        "Table of Contents",
        font=FONT_BOLD,
        size=16.0,
        rgb=(0.08, 0.19, 0.34),
    )
    toc_page.line(
        MARGIN_LEFT,
        PAGE_HEIGHT - 80.0,
        PAGE_WIDTH - MARGIN_RIGHT,
        PAGE_HEIGHT - 80.0,
        rgb=(0.18, 0.38, 0.62),
        width=1.0,
    )
    ty = PAGE_HEIGHT - 110.0
    for title, page_num in doc.toc_entries:
        toc_page.text(MARGIN_LEFT, ty, title, font=FONT_REGULAR, size=11.0, rgb=(0.14, 0.18, 0.24))
        toc_page.text(
            PAGE_WIDTH - MARGIN_RIGHT - 45.0,
            ty,
            f"Page {page_num}",
            font=FONT_BOLD,
            size=10.5,
            rgb=(0.18, 0.38, 0.62),
        )
        toc_page.line(
            MARGIN_LEFT,
            ty - 6.0,
            PAGE_WIDTH - MARGIN_RIGHT,
            ty - 6.0,
            rgb=(0.90, 0.92, 0.95),
            width=0.4,
        )
        ty -= 26.0

    doc.add_running_headers_and_footers(f"AuditPilot Report ({meta.get('report_id', '')})")
    return doc.write(output_path)


def generate_and_save_reports(
    output_dir: Path | None = None,
    *,
    include_ai_analysis: bool = True,
    assistant_model: BaseLlm | str | None = None,
    audit_data: dict[str, Any] | None = None,
    formats: tuple[str, ...] = ("pdf", "html", "json"),
    prefix: str = "audit_report",
) -> dict[str, Any]:
    """Build an audit report once and export it to timestamped files in reports/."""
    target_dir = Path(output_dir) if output_dir is not None else REPORTS_DIR
    report = build_audit_report(
        include_ai_analysis=include_ai_analysis,
        assistant_model=assistant_model,
        audit_data=audit_data,
    )
    stem = _unique_report_stem(target_dir, prefix=prefix)
    exporters = {
        "pdf": export_report_pdf,
        "html": export_report_html,
        "json": export_report_json,
    }

    written: dict[str, Path] = {}
    for fmt in formats:
        fmt_lower = fmt.lower()
        if fmt_lower not in exporters:
            raise ValueError(f"Unsupported report format: {fmt}")
        out_path = target_dir / f"{stem}.{fmt_lower}"
        exporters[fmt_lower](report, out_path)
        written[fmt_lower] = out_path

    return {
        "report": report,
        "files": written,
    }
