import hashlib
import json
from types import SimpleNamespace
from typing import Any, AsyncGenerator

import pytest
from google.adk.models import BaseLlm, Gemini, LlmRequest, LlmResponse
from google.genai import types

from auditpilot.agents import (
    audit_lead_agent,
    fraud_detection_agent,
    intake_agent,
    policy_risk_agent,
)
from auditpilot.agents.callbacks import validate_model_response
from auditpilot.assistant import AuditPilotAssistant, ask_audit_assistant
from auditpilot.config import (
    MissingCredentialsError,
    create_gemini_model,
    load_gemini_config,
    validate_gemini_credentials,
)
from auditpilot.tools import agent_tools, audit_checks
from auditpilot.tools.risk_engine import build_risk_classification


class GroundedAuditQaLlm(BaseLlm):
    """Deterministic BaseLlm test double that executes real ADK tools and answers Q&A."""

    model: str = "gemini-3.5-flash-lite"
    return_empty_on_lead: bool = False
    attempt_secret_leak: bool = False

    @staticmethod
    def _extract_tool_responses(llm_request: LlmRequest) -> list[tuple[str, dict[str, Any]]]:
        responses: list[tuple[str, dict[str, Any]]] = []
        for content in llm_request.contents or []:
            for part in content.parts or []:
                fr = getattr(part, "function_response", None)
                if fr is not None:
                    responses.append((fr.name, dict(fr.response or {})))
        return responses

    @staticmethod
    def _available_tool_names(llm_request: LlmRequest) -> list[str]:
        names: list[str] = []
        for tool in getattr(llm_request.config, "tools", None) or []:
            for decl in getattr(tool, "function_declarations", None) or []:
                names.append(decl.name)
        return names

    @staticmethod
    def _last_user_question(llm_request: LlmRequest) -> str:
        for content in reversed(llm_request.contents or []):
            if content.role == "user" and content.parts:
                texts = [p.text for p in content.parts if getattr(p, "text", None)]
                if texts:
                    return " ".join(texts)
        return ""

    async def generate_content_async(
        self, llm_request: LlmRequest, stream: bool = False
    ) -> AsyncGenerator[LlmResponse, None]:
        del stream
        sys_instruction = str(getattr(llm_request.config, "system_instruction", "") or "")
        available = self._available_tool_names(llm_request)
        responses = self._extract_tool_responses(llm_request)
        called = {name for name, _ in responses}

        if self.return_empty_on_lead and "Audit Lead Agent" in sys_instruction:
            yield LlmResponse(content=types.Content(role="model", parts=[]))
            return

        pending = [name for name in available if name not in called]
        if pending:
            tool_name = pending[0]
            args = (
                {"request": "Run your audit checks and return grounded evidence."}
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
            text = json.dumps({name: resp for name, resp in responses}, ensure_ascii=False)
            yield LlmResponse(
                content=types.Content(role="model", parts=[types.Part.from_text(text=text)])
            )
            return

        merged: dict[str, Any] = {}
        for _, resp in responses:
            raw = resp.get("result")
            if isinstance(raw, str):
                merged.update(json.loads(raw))

        question = self._last_user_question(llm_request).lower()
        answer = self._format_grounded_answer(question, merged)
        if self.attempt_secret_leak:
            answer += " Leaked=AIzaSyDummyKeyValue1234567890ABCDE"

        yield LlmResponse(
            content=types.Content(role="model", parts=[types.Part.from_text(text=answer)])
        )

    @staticmethod
    def _format_grounded_answer(question: str, merged: dict[str, Any]) -> str:
        tb = merged.get("validate_trial_balance", {})
        dup = merged.get("detect_duplicate_payments", {})
        ghost = merged.get("detect_ghost_vendors", {})
        overlap = merged.get("analyze_vendor_bank_overlap", {})
        self_app = merged.get("detect_self_approved_payments", {})
        approval = merged.get("check_payment_approval_limits", {})
        inj = merged.get("detect_prompt_injection", {})

        if "trial balance" in question:
            details = tb.get("details", {})
            return (
                f"Trial Balance Status: {tb.get('status')}. "
                f"Total debits={details.get('total_debit')}, total credits={details.get('total_credit')}, "
                f"difference={details.get('difference')} (exposure INR {tb.get('financial_exposure')}). "
                "Recommendation: Reconcile Cash and Expenses sub-ledgers before period close."
            )
        if "duplicate" in question:
            return (
                f"Duplicate Payment Findings (Policy Rule 4 - Potential Risk): "
                f"flagged_count={dup.get('flagged_count')}, exposure=INR {dup.get('financial_exposure')}, "
                f"sample_ids={dup.get('relevant_transaction_ids')}. "
                "Recommendation: Verify invoice numbers and request recovery where confirmed."
            )
        if "vendor" in question:
            return (
                f"Suspicious Vendor Findings (Critical): "
                f"Ghost vendors={ghost.get('details', {}).get('affected_vendor_ids')} "
                f"(transactions={ghost.get('details', {}).get('transaction_count')}, "
                f"exposure=INR {ghost.get('financial_exposure')}); "
                f"Vendor-employee bank overlap={overlap.get('details', {}).get('affected_vendor_ids')} "
                f"(transactions={overlap.get('details', {}).get('transaction_count')}, "
                f"exposure=INR {overlap.get('financial_exposure')}). "
                "Recommendation: Freeze overlapping accounts and verify vendor KYC."
            )
        return (
            f"Major Audit Risks Summary: "
            f"Critical vendor overlap (INR {overlap.get('financial_exposure')}), "
            f"ghost vendors (INR {ghost.get('financial_exposure')}), "
            f"prompt injections ({inj.get('flagged_count')}), "
            f"High self-approved ({self_app.get('flagged_count')}), "
            f"duplicates ({dup.get('flagged_count')}), "
            f"trial balance gap ({tb.get('financial_exposure')}); "
            f"Medium approval-limit potential exceptions ({approval.get('details', {}).get('potential_exception_count')})."
        )


def _file_sha256(path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_gemini_config_loads_without_exposing_secrets(monkeypatch):
    """Verify GeminiConfig reads env vars safely without exposing raw keys."""
    monkeypatch.setenv("GOOGLE_API_KEY", "AIzaTestFakeKey1234567890123456")
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "false")
    monkeypatch.setenv("AUDITPILOT_GEMINI_MODEL", "gemini-3.5-flash-lite")

    cfg = load_gemini_config(load_env=False)
    assert cfg.is_configured is True
    assert cfg.has_api_key is True
    assert cfg.auth_mode == "gemini_api_key"
    assert cfg.model_name == "gemini-3.5-flash-lite"
    assert "AIzaTestFakeKey" not in json.dumps(cfg.model_dump())

    model = create_gemini_model(cfg, require_credentials=True)
    assert isinstance(model, Gemini)
    assert model.model == "gemini-3.5-flash-lite"


def test_vertex_ai_config_validation(monkeypatch):
    """Verify Vertex AI config checks project and location cleanly."""
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "true")
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.delenv("GOOGLE_CLOUD_LOCATION", raising=False)

    cfg = load_gemini_config(load_env=False)
    assert cfg.is_configured is False
    with pytest.raises(MissingCredentialsError):
        validate_gemini_credentials(cfg)

    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "demo-proj")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "us-central1")
    cfg_ok = load_gemini_config(load_env=False)
    assert cfg_ok.is_configured is True
    assert cfg_ok.auth_mode == "vertex_ai"


def test_missing_credentials_handled_cleanly(monkeypatch):
    """Verify missing API credentials fail safely without exposing secrets."""
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "false")

    with pytest.raises(MissingCredentialsError):
        create_gemini_model(load_gemini_config(load_env=False), require_credentials=True)

    result = ask_audit_assistant("What are the major audit risks?")
    assert result["status"] == "ERROR"
    assert "not configured" in result["error"].lower()
    assert result["deterministic_evidence"]["risk_counts"]["Critical"] >= 3


def test_risk_classification_levels_and_non_fraud_distinction():
    """Verify evidence-based Critical/High/Medium/Low classification and recommendations."""
    report = build_risk_classification()
    counts = report["risk_counts"]

    assert counts["Critical"] >= 3
    assert counts["High"] >= 4
    assert counts["Medium"] >= 2
    assert counts["Low"] >= 2

    by_id = {f["finding_id"]: f for f in report["findings"]}
    assert by_id["VENDOR_BANK_OVERLAP"]["risk_level"] == "Critical"
    assert by_id["GHOST_VENDORS"]["risk_level"] == "Critical"
    assert by_id["PROMPT_INJECTION_DESCRIPTIONS"]["risk_level"] == "Critical"
    assert by_id["SELF_APPROVED_PAYMENTS"]["risk_level"] == "High"
    assert by_id["TRIAL_BALANCE_GAP"]["risk_level"] == "High"
    assert by_id["DUPLICATE_PAYMENTS"]["risk_level"] == "High"
    assert by_id["SPLIT_PAYMENTS"]["risk_level"] == "High"
    assert by_id["APPROVAL_LIMIT_REVIEW"]["risk_level"] == "Medium"
    assert by_id["APPROVAL_LIMIT_REVIEW"]["determination"] == "POTENTIAL_RISK"
    assert "not classified as fraud" in by_id["APPROVAL_LIMIT_REVIEW"]["classification_reason"].lower()
    assert by_id["BENFORD_SCREENING"]["risk_level"] == "Low"
    assert by_id["BENFORD_SCREENING"]["determination"] == "SCREENING_INDICATOR"

    for finding in report["findings"]:
        assert finding["classification_reason"]
        assert finding["what_happened"]
        assert finding["why_flagged"]
        assert finding["applicable_policy_rule"]
        assert finding["next_investigation_steps"]
        assert finding["recommended_actions"]

    tool_res = agent_tools.classify_audit_risks()
    assert tool_res["check_name"] == "classify_audit_risks"
    assert tool_res["status"] == "FAIL"
    assert tool_res["flagged_count"] == len(report["findings"])


def test_natural_language_audit_questions_grounded_in_evidence():
    """Test realistic natural-language audit questions via mocked Gemini + real ADK tools."""
    csv_hashes_before = {
        p.name: _file_sha256(p) for p in sorted(audit_checks.DATA_DIR.glob("*.csv"))
    }
    assistant = AuditPilotAssistant(model=GroundedAuditQaLlm())

    q1 = assistant.ask("What are the major audit risks?")
    assert q1["status"] == "OK"
    assert "7774139.0" in q1["answer"]
    assert "11747035.0" in q1["answer"]
    assert q1["deterministic_evidence"]["risk_counts"]["Critical"] == 3

    q2 = assistant.ask("Which vendors have suspicious transactions?")
    assert "V116" in q2["answer"] and "V001" in q2["answer"]
    assert "11747035.0" in q2["answer"]

    q3 = assistant.ask("Explain the trial balance difference.")
    assert "1000.0" in q3["answer"]
    assert "FAIL" in q3["answer"]

    q4 = assistant.ask("Show duplicate payment findings.")
    assert "flagged_count=10" in q4["answer"]
    assert "D001" in q4["answer"]

    csv_hashes_after = {
        p.name: _file_sha256(p) for p in sorted(audit_checks.DATA_DIR.glob("*.csv"))
    }
    assert csv_hashes_before == csv_hashes_after


def test_invalid_model_response_and_secret_scrubbing(monkeypatch):
    """Verify invalid model responses and leaked secret patterns are intercepted."""
    for agent in (audit_lead_agent, intake_agent, fraud_detection_agent, policy_risk_agent):
        assert agent.after_model_callback is validate_model_response

    ctx = SimpleNamespace(agent_name="audit_lead_agent")
    empty_res = validate_model_response(ctx, LlmResponse(content=types.Content(role="model", parts=[])))
    assert "[INVALID_MODEL_RESPONSE]" in empty_res.content.parts[0].text

    monkeypatch.setenv("GOOGLE_API_KEY", "AIzaSyDummyKeyValue1234567890ABCDE")
    res_empty_flow = AuditPilotAssistant(
        model=GroundedAuditQaLlm(return_empty_on_lead=True)
    ).ask("Summarize the audit results.")
    assert "[INVALID_MODEL_RESPONSE]" in res_empty_flow["answer"]
    assert res_empty_flow["deterministic_evidence"]["ledger_row_count"] == 6044

    res_leak = AuditPilotAssistant(
        model=GroundedAuditQaLlm(attempt_secret_leak=True)
    ).ask("What are the major audit risks?")
    assert "AIzaSyDummyKeyValue1234567890ABCDE" not in res_leak["answer"]
    assert "[REDACTED]" in res_leak["answer"]
