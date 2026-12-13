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
    """Export a concise, readable HTML audit report."""
    if not isinstance(report, dict):
        raise ValueError("Report payload must be a dictionary.")

    safe = sanitize_report_data(report)
    meta = safe.get("metadata") or {}
    summary = safe.get("executive_summary") or {}
    findings = safe.get("detailed_findings") or []
    ai = safe.get("ai_analysis") or {}
    risk_dist = summary.get("risk_distribution") or {}

    def esc(value: Any) -> str:
        return html.escape(str(value if value is not None else ""))

    def money(value: Any) -> str:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return f"INR {value:,.2f}"
        return "Not available"

    priority = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
    ordered = sorted(
        findings,
        key=lambda item: priority.get(item.get("risk_severity", "Low"), 4),
    )

    risk_cards = "".join(
        f"<div class='risk-card risk-{level.lower()}'>"
        f"<span>{level}</span><strong>{esc(risk_dist.get(level, 0))}</strong>"
        f"<small>findings</small></div>"
        for level in ("Critical", "High", "Medium", "Low")
    )

    observations = "".join(
        f"<li>{esc(item)}</li>"
        for item in (summary.get("important_observations") or [])
    ) or "<li>No additional observations recorded.</li>"

    overview_rows = ""
    evidence_cards = ""
    action_items = []

    for finding in ordered:
        severity = finding.get("risk_severity", "Low")
        finding_id = finding.get("finding_id", "N/A")
        title = finding.get("title", "Untitled finding")
        exposure = money(finding.get("financial_exposure"))
        evidence = finding.get("evidence") or {}
        count = evidence.get("flagged_count", 0)
        determination = finding.get("determination", "Review required")
        actions = finding.get("recommended_investigation_action") or []
        ids = finding.get("affected_transaction_ids") or []
        ids_text = ", ".join(str(item) for item in ids) or "No sample IDs supplied"

        if finding.get("transaction_ids_truncated"):
            ids_text += " (list truncated)"

        overview_rows += (
            f"<tr><td><code>{esc(finding_id)}</code></td>"
            f"<td>{esc(title)}</td>"
            f"<td><span class='badge {_badge_class(severity)}'>{esc(severity)}</span></td>"
            f"<td>{esc(count)}</td><td>{esc(exposure)}</td></tr>"
        )

        if severity in ("Critical", "High"):
            for action in actions:
                action_items.append(
                    f"<li><strong>{esc(title)}:</strong> {esc(action)}</li>"
                )

        action_html = "".join(f"<li>{esc(a)}</li>" for a in actions)
        evidence_cards += f"""
        <article class="finding-card">
          <div class="finding-title">
            <span class="badge {_badge_class(severity)}">{esc(severity)}</span>
            <strong>{esc(finding_id)} — {esc(title)}</strong>
          </div>
          <div class="finding-meta">
            <span><b>Exposure</b>{esc(exposure)}</span>
            <span><b>Flagged records</b>{esc(count)}</span>
            <span><b>Determination</b>{esc(determination)}</span>
          </div>
          <p>{esc(finding.get('description', ''))}</p>
          <h4>Why this matters</h4>
          <p>{esc(finding.get('evidence_summary', 'Evidence details not supplied.'))}</p>
          <h4>Policy reference</h4>
          <p>{esc(finding.get('applicable_policy_reference', 'Not specified'))}</p>
          <h4>Sample affected transaction IDs</h4>
          <p><code>{esc(ids_text)}</code></p>
          <h4>Recommended investigation</h4>
          <ul>{action_html or '<li>Review supporting records and approvals.</li>'}</ul>
        </article>
        """

    if not overview_rows:
        overview_rows = "<tr><td colspan='5'>No findings recorded.</td></tr>"

    if not evidence_cards:
        evidence_cards = "<p>No detailed findings are available.</p>"

    actions_section = "".join(action_items) or (
        "<li>No critical or high-priority actions were recorded.</li>"
    )

    ai_notice = ""
    if not ai.get("available", False):
        ai_notice = (
            "<div class='notice'>AI commentary is unavailable. "
            "The deterministic audit results remain available.</div>"
        )

    hypotheses = "".join(
        f"<li>{esc(item)}</li>"
        for item in (ai.get("root_cause_hypotheses") or [])
    ) or "<li>No hypotheses supplied.</li>"

    recommendations = "".join(
        f"<li>{esc(item)}</li>"
        for item in (ai.get("actionable_recommendations") or [])
    ) or "<li>No AI recommendations supplied.</li>"

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AuditPilot Audit Report</title>
<style>
* {{ box-sizing: border-box; }}
body {{
  margin: 0; padding: 28px 16px; background: #f1f5f9;
  color: #243247; font-family: Arial, Helvetica, sans-serif;
  line-height: 1.65;
}}
.container {{
  max-width: 1080px; margin: auto; background: #fff;
  border-radius: 12px; overflow: hidden;
  box-shadow: 0 5px 25px rgba(15,23,42,.08);
}}
header {{ background: #142b47; color: white; padding: 34px; }}
header h1 {{ margin: 0 0 8px; font-size: 27px; }}
header p {{ margin: 4px 0; color: #dbeafe; font-size: 13px; }}
section {{ padding: 26px 34px; border-bottom: 1px solid #e2e8f0; }}
h2 {{ color: #17365d; font-size: 20px; margin: 0 0 17px; }}
h3 {{ color: #334e68; font-size: 15px; margin: 23px 0 10px; }}
h4 {{ color: #334e68; font-size: 13px; margin: 14px 0 3px; }}
p {{ margin: 7px 0 12px; }}
.kpis, .risk-grid {{
  display: grid; grid-template-columns: repeat(auto-fit,minmax(150px,1fr));
  gap: 12px; margin: 16px 0;
}}
.kpi, .risk-card {{
  padding: 16px; border: 1px solid #e2e8f0;
  border-radius: 9px; background: #f8fafc;
}}
.kpi span, .risk-card span, .risk-card small {{
  display: block; color: #64748b; font-size: 12px;
}}
.kpi strong, .risk-card strong {{
  display: block; font-size: 22px; margin-top: 5px; color: #142b47;
}}
.risk-card {{ border-left: 5px solid #94a3b8; }}
.risk-critical {{ border-left-color: #dc2626; }}
.risk-high {{ border-left-color: #ea580c; }}
.risk-medium {{ border-left-color: #d97706; }}
.risk-low {{ border-left-color: #16a34a; }}
table {{ width: 100%; border-collapse: collapse; margin: 14px 0; font-size: 13px; }}
th, td {{ padding: 11px; text-align: left; border: 1px solid #e2e8f0; vertical-align: top; }}
th {{ background: #17365d; color: white; }}
tr:nth-child(even) td {{ background: #f8fafc; }}
.badge {{ display: inline-block; padding: 3px 9px; border-radius: 20px; color: white; font-size: 11px; font-weight: bold; }}
.badge-critical {{ background: #b91c1c; }}
.badge-high {{ background: #c2410c; }}
.badge-medium {{ background: #a16207; }}
.badge-low {{ background: #475569; }}
.finding-card {{
  border: 1px solid #dbe3ec; border-radius: 10px;
  padding: 19px; margin: 16px 0; background: #fff;
  page-break-inside: avoid;
}}
.finding-title {{ display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }}
.finding-meta {{
  display: grid; grid-template-columns: repeat(auto-fit,minmax(130px,1fr));
  gap: 10px; background: #f8fafc; padding: 12px;
  border-radius: 7px; margin: 14px 0;
}}
.finding-meta span {{ font-size: 13px; }}
.finding-meta b {{ display: block; color: #64748b; font-size: 11px; }}
.notice {{ background: #fff7ed; border: 1px solid #fdba74; padding: 13px; border-radius: 8px; }}
code {{ overflow-wrap: anywhere; background: #f1f5f9; padding: 3px 5px; border-radius: 4px; }}
footer {{ padding: 20px 34px; background: #f8fafc; color: #64748b; font-size: 12px; }}
@media(max-width:650px) {{
  section {{ padding: 20px 16px; }}
  header {{ padding: 25px 18px; }}
  table {{ font-size: 11px; }}
  th, td {{ padding: 7px; }}
}}
@media print {{
  body {{ background: white; padding: 0; }}
  .container {{ box-shadow: none; }}
  section {{ break-inside: auto; }}
  .finding-card {{ break-inside: avoid; }}
}}
</style>
</head>
<body>
<div class="container">
<header>
  <h1>AuditPilot</h1>
  <p>Financial Audit &amp; Risk Report</p>
  <p>Report ID: {esc(meta.get('report_id'))}</p>
  <p>Generated (UTC): {esc(meta.get('generated_at'))}</p>
  <p>Overall status: <strong>{esc(summary.get('overall_audit_status'))}</strong></p>
</header>

<section>
  <h2>1. Executive Summary</h2>
  <div class="kpis">
    <div class="kpi"><span>Transactions analyzed</span><strong>{esc(summary.get('total_transactions_analyzed', 0))}</strong></div>
    <div class="kpi"><span>Audit checks performed</span><strong>{esc(summary.get('audit_checks_performed', 0))}</strong></div>
    <div class="kpi"><span>Findings reported</span><strong>{esc(summary.get('total_findings_reported', len(findings)))}</strong></div>
    <div class="kpi"><span>Confirmed violations</span><strong>{esc(summary.get('confirmed_violation_count', 0))}</strong></div>
    <div class="kpi"><span>Potential risks</span><strong>{esc(summary.get('potential_risk_count', 0))}</strong></div>
  </div>
  <h3>Risk overview</h3>
  <div class="risk-grid">{risk_cards}</div>
  <h3>Important observations</h3>
  <ul>{observations}</ul>
</section>

<section>
  <h2>2. Key Findings</h2>
  <p>Findings are ordered by severity. Financial exposure is the amount associated with the finding, not necessarily a confirmed loss.</p>
  <table>
    <thead><tr><th>ID</th><th>Finding</th><th>Severity</th><th>Records</th><th>Exposure</th></tr></thead>
    <tbody>{overview_rows}</tbody>
  </table>
</section>

<section>
  <h2>3. Recommended Priority Actions</h2>
  <ol>{actions_section}</ol>
</section>

<section>
  <h2>4. Detailed Evidence Appendix</h2>
  {evidence_cards}
</section>

<section>
  <h2>5. AI Analysis</h2>
  {ai_notice}
  <h3>Executive explanation</h3>
  <p>{esc(ai.get('executive_explanation', 'Not available.'))}</p>
  <h3>Risk interpretations</h3>
  <p>{esc(ai.get('risk_interpretations', 'Not available.'))}</p>
  <h3>Root-cause hypotheses</h3>
  <ul>{hypotheses}</ul>
  <h3>Additional recommendations</h3>
  <ul>{recommendations}</ul>
  <h3>Conclusion</h3>
  <p>{esc(ai.get('final_audit_conclusion', ''))}</p>
</section>

<footer>
  AuditPilot | Audit flags require appropriate review and supporting evidence.
  A flagged transaction or statistical screening result is not, by itself, proof of fraud.
  Deterministic audit outputs remain the source of truth.
</footer>
</div>
</body>
</html>
"""

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(html_doc, encoding="utf-8")
    return output_path





def export_report_pdf(report: dict[str, Any], output_path: Path) -> Path:
    """Export a structured PDF with an executive summary and evidence appendix."""
    if not isinstance(report, dict):
        raise ValueError("Report payload must be a dictionary.")

    safe = sanitize_report_data(report)
    meta = safe.get("metadata") or {}
    summary = safe.get("executive_summary") or {}
    findings = safe.get("detailed_findings") or []
    ai = safe.get("ai_analysis") or {}
    risk_dist = summary.get("risk_distribution") or {}

    doc = AuditPdfDocument()
    status = str(summary.get("overall_audit_status", "INCOMPLETE"))

    # Page 1: Cover
    cover = doc.new_page()
    cover.rect(0, PAGE_HEIGHT - 220, PAGE_WIDTH, 220, fill_rgb=(0.08, 0.19, 0.34))
    cover.text(
        MARGIN_LEFT, PAGE_HEIGHT - 85, "AUDITPILOT",
        font=FONT_BOLD, size=28, rgb=(1, 1, 1),
    )
    cover.text(
        MARGIN_LEFT, PAGE_HEIGHT - 120, "Financial Audit & Risk Report",
        font=FONT_REGULAR, size=16, rgb=(0.85, 0.90, 0.97),
    )

    status_rgb = (
        (0.75, 0.14, 0.14) if status == "ATTENTION_REQUIRED"
        else (0.65, 0.40, 0.05) if status == "REVIEW_RECOMMENDED"
        else (0.14, 0.45, 0.24)
    )
    cover.rect(MARGIN_LEFT, PAGE_HEIGHT - 275, 230, 30, fill_rgb=status_rgb)
    cover.text(
        MARGIN_LEFT + 12, PAGE_HEIGHT - 265, f"STATUS: {status}",
        font=FONT_BOLD, size=11, rgb=(1, 1, 1),
    )

    cover_rows = [
        ("Report ID", str(meta.get("report_id", "N/A"))),
        ("Generated (UTC)", str(meta.get("generated_at", "N/A"))),
        ("Transactions", f"{summary.get('total_transactions_analyzed', 0):,}"),
        ("Audit checks", str(summary.get("audit_checks_performed", 0))),
        ("Findings", str(summary.get("total_findings_reported", len(findings)))),
        ("AI commentary", str(ai.get("status", "UNAVAILABLE"))),
    ]
    y = PAGE_HEIGHT - 345
    for label, value in cover_rows:
        cover.text(
            MARGIN_LEFT, y, label, font=FONT_BOLD, size=10,
            rgb=(0.14, 0.24, 0.38),
        )
        cover.text(
            MARGIN_LEFT + 150, y, value[:65], font=FONT_REGULAR,
            size=10, rgb=(0.18, 0.20, 0.26),
        )
        y -= 25

    # Page 2: Keep the established TOC heading for report compatibility.
    toc_page = doc.new_page()
    toc_page.text(
        MARGIN_LEFT, PAGE_HEIGHT - 72, "Table of Contents",
        font=FONT_BOLD, size=16, rgb=(0.08, 0.19, 0.34),
    )
    toc_page.line(
        MARGIN_LEFT, PAGE_HEIGHT - 80,
        PAGE_WIDTH - MARGIN_RIGHT, PAGE_HEIGHT - 80,
        rgb=(0.18, 0.38, 0.62), width=1,
    )

    # Page 3+: Executive summary
    doc.new_page()
    doc.draw_heading("1. Audit at a Glance", level=1)
    doc.draw_table(
        ["Measure", "Result"],
        [
            ["Transactions analyzed", f"{summary.get('total_transactions_analyzed', 0):,}"],
            ["Audit checks performed", str(summary.get("audit_checks_performed", 0))],
            ["Total findings", str(summary.get("total_findings_reported", len(findings)))],
            ["Confirmed violations", str(summary.get("confirmed_violation_count", 0))],
            ["Potential risks", str(summary.get("potential_risk_count", 0))],
            ["Overall status", status],
        ],
        [240.0, CONTENT_WIDTH - 240.0],
    )

    doc.draw_heading("2. Risk Overview", level=1)
    doc.draw_table(
        ["Severity", "Finding Count"],
        [
            [level, str(risk_dist.get(level, 0))]
            for level in ("Critical", "High", "Medium", "Low")
        ],
        [240.0, CONTENT_WIDTH - 240.0],
    )

    doc.draw_heading("Important Observations", level=2)
    for observation in summary.get("important_observations") or []:
        doc.draw_paragraph(f"* {observation}", size=9.5, indent=6)

    # Findings overview
    doc.draw_heading("3. Key Findings", level=1)
    if findings:
        rows = []
        for finding in findings:
            exposure = finding.get("financial_exposure")
            exposure_text = (
                f"INR {exposure:,.2f}"
                if isinstance(exposure, (int, float)) and not isinstance(exposure, bool)
                else "N/A"
            )
            rows.append([
                str(finding.get("finding_id", "")),
                str(finding.get("risk_severity", "")),
                str((finding.get("evidence") or {}).get("flagged_count", 0)),
                exposure_text,
            ])
        doc.draw_table(
            ["Finding ID", "Severity", "Records", "Exposure"],
            rows,
            [135.0, 90.0, 65.0, CONTENT_WIDTH - 290.0],
            font_size=8.5,
        )
    else:
        doc.draw_paragraph("No audit findings were recorded.")

    # Priority actions
    doc.draw_heading("4. Recommended Priority Actions", level=1)
    priority = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
    ordered = sorted(
        findings,
        key=lambda item: priority.get(item.get("risk_severity", "Low"), 4),
    )
    action_count = 0
    for finding in ordered:
        if finding.get("risk_severity") not in ("Critical", "High"):
            continue
        actions = finding.get("recommended_investigation_action") or []
        if actions:
            doc.draw_paragraph(
                f"{finding.get('title', 'Finding')}:",
                size=9.5, bold=True,
            )
            for action in actions:
                doc.draw_paragraph(f"* {action}", size=9.0, indent=8)
                action_count += 1

    if action_count == 0:
        doc.draw_paragraph("No critical or high-priority actions were recorded.")

    # Detailed evidence appendix
    doc.draw_heading("5. Detailed Evidence Appendix", level=1)
    doc.draw_paragraph(
        "The following sections contain finding descriptions, evidence, "
        "affected records, policy references and investigation actions.",
        size=9.5,
    )
    for finding in ordered:
        doc.draw_finding_block(finding)

    # AI analysis
    doc.draw_heading("6. AI Analysis", level=1)
    if not ai.get("available", False):
        doc.draw_paragraph(
            f"[AI COMMENTARY UNAVAILABLE] {ai.get('unavailable_reason', '')}",
            size=9.5, bold=True, rgb=(0.68, 0.32, 0.04),
        )

    doc.draw_heading("Executive Explanation", level=2)
    doc.draw_paragraph(ai.get("executive_explanation", ""))

    doc.draw_heading("Risk Interpretations", level=2)
    doc.draw_paragraph(ai.get("risk_interpretations", ""))

    doc.draw_heading("Root-Cause Hypotheses", level=2)
    for hypothesis in ai.get("root_cause_hypotheses") or []:
        doc.draw_paragraph(f"* {hypothesis}", size=9.5, indent=6)

    doc.draw_heading("Additional Recommendations", level=2)
    for recommendation in ai.get("actionable_recommendations") or []:
        doc.draw_paragraph(f"* {recommendation}", size=9.5, indent=6)

    doc.draw_heading("Conclusion", level=2)
    doc.draw_paragraph(ai.get("final_audit_conclusion", ""), bold=True)

    # Fill TOC after all sections have registered their page numbers.
    y = PAGE_HEIGHT - 112
    for title, page_number in doc.toc_entries:
        if y < 70:
            break
        toc_page.text(
            MARGIN_LEFT, y, title[:70],
            font=FONT_REGULAR, size=10.5, rgb=(0.14, 0.18, 0.24),
        )
        toc_page.text(
            PAGE_WIDTH - MARGIN_RIGHT - 48, y, f"Page {page_number}",
            font=FONT_BOLD, size=10, rgb=(0.18, 0.38, 0.62),
        )
        y -= 25

    doc.add_running_headers_and_footers(
        f"AuditPilot Report ({meta.get('report_id', '')})"
    )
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
