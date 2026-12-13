import json
import shutil
import subprocess
from typing import Any, AsyncGenerator

import pytest
from google.adk.models import BaseLlm, LlmRequest, LlmResponse
from google.genai import types

from auditpilot.reporting import (
    build_audit_report,
    export_report_html,
    export_report_json,
    export_report_pdf,
    generate_and_save_reports,
)
from auditpilot.tools import audit_checks


class ScriptedReportLlm(BaseLlm):
    """Deterministic BaseLlm test double producing structured AI audit analysis."""

    model: str = "gemini-3.5-flash-lite"
    mode: str = "structured_json"

    @staticmethod
    def _available_tool_names(llm_request: LlmRequest) -> list[str]:
        names: list[str] = []
        for tool in getattr(llm_request.config, "tools", None) or []:
            for decl in getattr(tool, "function_declarations", None) or []:
                names.append(decl.name)
        return names

    @staticmethod
    def _called_tools(llm_request: LlmRequest) -> set[str]:
        called: set[str] = set()
        for content in llm_request.contents or []:
            for part in content.parts or []:
                fr = getattr(part, "function_response", None)
                if fr is not None:
                    called.add(fr.name)
        return called

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        del stream
        sys_instruction = str(getattr(llm_request.config, "system_instruction", "") or "")
        if self.mode == "fail_model" and "Audit Lead Agent" in sys_instruction:
            raise RuntimeError("Simulated Gemini outage with api_key=SECRET_TOKEN_XYZ")
        if self.mode == "empty_response" and "Audit Lead Agent" in sys_instruction:
            yield LlmResponse(content=types.Content(role="model", parts=[]))
            return

        available = self._available_tool_names(llm_request)
        pending = [n for n in available if n not in self._called_tools(llm_request)]
        if pending:
            tool_name = pending[0]
            args = (
                {"request": "Run all checks and summarize."}
                if tool_name in {"intake_agent", "fraud_detection_agent", "policy_risk_agent"}
                else {}
            )
            yield LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_function_call(name=tool_name, args=args)],
                )
            )
            return

        if "Audit Lead Agent" not in sys_instruction:
            yield LlmResponse(
                content=types.Content(
                    role="model",
                    parts=[types.Part.from_text(text="Specialist findings collected.")],
                )
            )
            return

        payload = {
            "executive_explanation": (
                "Deterministic checks across 6,044 ledger rows identified Critical vendor "
                "and security risks alongside High accounting and segregation-of-duties breaches."
            ),
            "risk_interpretations": (
                "Ghost vendors (INR 11,747,035.00) and vendor-employee bank overlap "
                "(INR 7,774,139.00) represent the largest verified exposures, while Benford "
                "MAD divergence is statistical only."
            ),
            "root_cause_hypotheses": [
                "Vendor onboarding may lack automated bank-account deduplication against payroll.",
                "ERP approval workflows may permit employee_id == approved_by.",
            ],
            "actionable_recommendations": [
                "Freeze payouts to V001-V003 and deactivate ghost vendors V116-V120.",
                "Reconcile the INR 1,000.00 trial balance discrepancy prior to period close.",
            ],
            "final_audit_conclusion": (
                "Overall status is ATTENTION_REQUIRED pending remediation of Critical and High findings."
            ),
        }
        if self.mode == "attempt_leak":
            payload["executive_explanation"] += " Secret=AIzaSyFakeReportLeak1234567890ABCD"

        yield LlmResponse(
            content=types.Content(
                role="model",
                parts=[types.Part.from_text(text=json.dumps(payload))],
            )
        )


def test_executive_summary_and_findings_formatting():
    """Verify executive summary, risk distribution, and all 10 finding categories."""
    report = build_audit_report(
        include_ai_analysis=True,
        assistant_model=ScriptedReportLlm(),
    )

    summary = report["executive_summary"]
    assert summary["total_transactions_analyzed"] == 6044
    assert summary["audit_checks_performed"] == 12
    assert summary["overall_audit_status"] == "ATTENTION_REQUIRED"
    assert summary["risk_distribution"] == {"Critical": 3, "High": 4, "Medium": 2, "Low": 2}
    assert summary["flagged_findings_count"] >= 9
    assert len(summary["important_observations"]) >= 3

    findings_by_id = {f["finding_id"]: f for f in report["detailed_findings"]}
    expected_ids = {
        "VENDOR_BANK_OVERLAP",
        "GHOST_VENDORS",
        "PROMPT_INJECTION_DESCRIPTIONS",
        "SELF_APPROVED_PAYMENTS",
        "TRIAL_BALANCE_GAP",
        "DUPLICATE_PAYMENTS",
        "SPLIT_PAYMENTS",
        "APPROVAL_LIMIT_REVIEW",
        "SUNDAY_ROUND_PAYMENTS",
        "BENFORD_SCREENING",
        "FINANCIAL_RATIO_LIMITATIONS",
    }
    assert expected_ids.issubset(findings_by_id.keys())

    for f in report["detailed_findings"]:
        assert f["finding_id"]
        assert f["title"]
        assert f["description"]
        assert f["risk_severity"] in {"Critical", "High", "Medium", "Low"}
        assert isinstance(f["evidence"], dict)
        assert isinstance(f["affected_transaction_ids"], list)
        assert f["applicable_policy_reference"]
        assert f["recommended_investigation_action"]

    ai = report["ai_analysis"]
    assert ai["available"] is True
    assert all("[HYPOTHESIS]" in h for h in ai["root_cause_hypotheses"])


def test_pdf_html_json_exports_and_consistency(tmp_path):
    """Verify PDF, HTML, and JSON generation, non-overwriting timestamps, and consistency."""
    res1 = generate_and_save_reports(
        output_dir=tmp_path,
        include_ai_analysis=True,
        assistant_model=ScriptedReportLlm(),
    )
    res2 = generate_and_save_reports(
        output_dir=tmp_path,
        include_ai_analysis=False,
    )

    files1 = res1["files"]
    files2 = res2["files"]
    assert files1["pdf"] != files2["pdf"]
    assert files1["html"] != files2["html"]
    assert files1["json"] != files2["json"]

    # JSON verification
    json_data = json.loads(files1["json"].read_text(encoding="utf-8"))
    assert json_data["executive_summary"]["total_transactions_analyzed"] == 6044
    json_by_id = {f["finding_id"]: f for f in json_data["detailed_findings"]}
    assert json_by_id["GHOST_VENDORS"]["financial_exposure"] == 11747035.0
    assert json_by_id["VENDOR_BANK_OVERLAP"]["financial_exposure"] == 7774139.0
    assert json_by_id["DUPLICATE_PAYMENTS"]["affected_transaction_ids"][0] == "D001"
    assert json_by_id["PROMPT_INJECTION_DESCRIPTIONS"]["affected_transaction_ids"] == [
        "P001",
        "P002",
        "P003",
        "P004",
    ]

    # HTML verification
    html_text = files1["html"].read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in html_text
    assert "AuditPilot" in html_text
    assert "11,747,035.00" in html_text
    assert "7,774,139.00" in html_text
    assert "D001" in html_text
    assert "P001" in html_text
    assert "badge-critical" in html_text

    # PDF verification (structure + Ghostscript syntax check if installed)
    pdf_bytes = files1["pdf"].read_bytes()
    assert pdf_bytes.startswith(b"%PDF-1.4")
    assert b"%%EOF" in pdf_bytes
    assert b"Table of Contents" in pdf_bytes
    assert b"Page 1 of " in pdf_bytes
    assert b"11,747,035.00" in pdf_bytes
    assert b"7,774,139.00" in pdf_bytes
    assert b"D001" in pdf_bytes

    if shutil.which("gs"):
        gs_run = subprocess.run(
            ["gs", "-dNOPAUSE", "-dBATCH", "-q", "-sDEVICE=nullpage", str(files1["pdf"])],
            capture_output=True,
            text=True,
            check=False,
        )
        assert gs_run.returncode == 0, gs_run.stderr


def test_missing_data_empty_results_and_optional_fields(monkeypatch, tmp_path):
    """Verify report generation handles missing datasets, empty results, and partial findings."""
    monkeypatch.setattr(audit_checks, "DATA_DIR", tmp_path)
    empty_report = build_audit_report(include_ai_analysis=False)
    assert empty_report["executive_summary"]["total_transactions_analyzed"] == 0
    assert empty_report["executive_summary"]["overall_audit_status"] == "INCOMPLETE"
    assert empty_report["ai_analysis"]["available"] is False

    # Partial finding missing optional fields
    partial_report = build_audit_report(
        include_ai_analysis=False,
        audit_data={
            "ledger_row_count": 5,
            "findings": [{"finding_id": "CUSTOM_1"}],
        },
    )
    f = partial_report["detailed_findings"][0]
    assert f["finding_id"] == "CUSTOM_1"
    assert f["risk_severity"] == "Low"
    assert f["financial_exposure"] is None

    export_report_pdf(partial_report, tmp_path / "partial.pdf")
    export_report_html(partial_report, tmp_path / "partial.html")
    export_report_json(partial_report, tmp_path / "partial.json")
    assert (tmp_path / "partial.pdf").exists()
    assert (tmp_path / "partial.html").exists()
    assert (tmp_path / "partial.json").exists()

    with pytest.raises(ValueError):
        build_audit_report(include_ai_analysis=False, audit_data="invalid")  # type: ignore[arg-type]


def test_ai_failure_fallback_and_secret_redaction(monkeypatch):
    """Verify AI failures fall back to deterministic reports and secrets are never stored."""
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "false")

    no_creds = build_audit_report(include_ai_analysis=True)
    assert no_creds["ai_analysis"]["available"] is False
    assert no_creds["ai_analysis"]["status"] == "UNAVAILABLE"
    assert no_creds["executive_summary"]["total_transactions_analyzed"] == 6044

    failed_model = build_audit_report(
        include_ai_analysis=True,
        assistant_model=ScriptedReportLlm(mode="fail_model"),
    )
    assert failed_model["ai_analysis"]["available"] is False
    assert "SECRET_TOKEN_XYZ" not in json.dumps(failed_model)

    empty_model = build_audit_report(
        include_ai_analysis=True,
        assistant_model=ScriptedReportLlm(mode="empty_response"),
    )
    assert empty_model["ai_analysis"]["available"] is False

    leaked = build_audit_report(
        include_ai_analysis=True,
        assistant_model=ScriptedReportLlm(mode="attempt_leak"),
    )
    assert leaked["ai_analysis"]["available"] is True
    assert "AIzaSyFakeReportLeak1234567890ABCD" not in json.dumps(leaked)
    assert "[REDACTED]" in leaked["ai_analysis"]["executive_explanation"]
