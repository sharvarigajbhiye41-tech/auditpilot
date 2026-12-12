from datetime import datetime, timezone
import json
from typing import Any

from google.adk.models import BaseLlm

from auditpilot.agents.callbacks import _scrub_output_text
from auditpilot.assistant import AuditPilotAssistant
from auditpilot.config import MissingCredentialsError
from auditpilot.tools.audit_checks import (
    benford_test,
    check_trial_balance,
    load_ledger,
    load_policy,
    ratio_table,
)
from auditpilot.tools.risk_engine import build_risk_classification


AUDIT_CHECKS_PERFORMED = 12


def sanitize_report_data(value: Any) -> Any:
    """Recursively scrub sensitive credentials or tokens from report structures."""
    if isinstance(value, str):
        return _scrub_output_text(value)
    if isinstance(value, list):
        return [sanitize_report_data(item) for item in value]
    if isinstance(value, dict):
        return {k: sanitize_report_data(v) for k, v in value.items()}
    return value


def _normalize_finding(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize a raw finding dict so missing optional fields never break exporters."""
    evidence = raw.get("supporting_evidence") or {}
    sample_ids = list(evidence.get("sample_ids") or raw.get("affected_transaction_ids") or [])
    next_steps = list(raw.get("next_investigation_steps") or [])
    rec_actions = list(raw.get("recommended_actions") or [])
    combined_actions = next_steps + [a for a in rec_actions if a not in next_steps]

    what = str(raw.get("what_happened") or "").strip()
    why = str(raw.get("why_flagged") or "").strip()
    description = " ".join(part for part in (what, f"Flagged because: {why}" if why else "") if part)

    flagged_count = int(evidence.get("flagged_count", raw.get("flagged_count", 0)) or 0)
    exposure = evidence.get("financial_exposure", raw.get("financial_exposure"))
    if isinstance(exposure, (int, float)):
        exposure = float(exposure)
    else:
        exposure = None

    exposure_text = f"INR {exposure:,.2f}" if exposure is not None else "N/A"
    evidence_summary = (
        f"Flagged records: {flagged_count}; Financial exposure: {exposure_text}. "
        f"{raw.get('classification_reason', '')}".strip()
    )

    return {
        "finding_id": str(raw.get("finding_id") or "UNSPECIFIED_FINDING"),
        "title": str(raw.get("title") or "Untitled Audit Finding"),
        "description": description or "No additional description provided.",
        "risk_severity": str(raw.get("risk_level") or raw.get("risk_severity") or "Low"),
        "determination": str(raw.get("determination") or "POTENTIAL_RISK"),
        "classification_reason": str(raw.get("classification_reason") or ""),
        "evidence": {
            "flagged_count": flagged_count,
            "financial_exposure": exposure,
            "sample_ids": sample_ids,
            "sample_ids_truncated": bool(evidence.get("sample_ids_truncated", False)),
        },
        "evidence_summary": evidence_summary,
        "affected_transaction_ids": sample_ids,
        "transaction_ids_truncated": bool(evidence.get("sample_ids_truncated", False)),
        "financial_exposure": exposure,
        "applicable_policy_reference": str(
            raw.get("applicable_policy_rule")
            or raw.get("applicable_policy_reference")
            or "General Audit Control"
        ),
        "recommended_investigation_action": combined_actions or [
            "Review supporting source documents and confirm authorization."
        ],
        "recommended_action_summary": " ".join(combined_actions)
        if combined_actions
        else "Review supporting source documents and confirm authorization.",
    }


def _build_deterministic_fallback_ai_section(
    summary: dict[str, Any],
    findings: list[dict[str, Any]],
    reason: str,
) -> dict[str, Any]:
    """Provide a transparent deterministic fallback when Gemini commentary is unavailable."""
    critical_titles = [f["title"] for f in findings if f["risk_severity"] == "Critical"]
    high_titles = [f["title"] for f in findings if f["risk_severity"] == "High"]

    recommendations = []
    for f in findings:
        if f["risk_severity"] in {"Critical", "High"} and f["recommended_investigation_action"]:
            recommendations.append(
                f"[{f['finding_id']}] {f['recommended_investigation_action'][0]}"
            )

    return {
        "available": False,
        "status": "UNAVAILABLE",
        "model": None,
        "unavailable_reason": reason,
        "executive_explanation": (
            "AI commentary is unavailable for this run. Deterministic audit checks analyzed "
            f"{summary['total_transactions_analyzed']} transactions across "
            f"{summary['audit_checks_performed']} checks and identified "
            f"{summary['risk_distribution']['Critical']} Critical and "
            f"{summary['risk_distribution']['High']} High findings."
        ),
        "risk_interpretations": (
            f"Critical findings: {critical_titles or ['None']}. "
            f"High findings: {high_titles or ['None']}."
        ),
        "root_cause_hypotheses": [
            "[HYPOTHESIS - Deterministic Note] AI-generated root-cause hypotheses were not "
            "produced because Gemini commentary was unavailable; investigate vendor onboarding, "
            "segregation-of-duties enforcement, and journal posting controls based on tool evidence."
        ],
        "actionable_recommendations": recommendations
        or ["Review all Critical and High deterministic findings with supporting vouchers."],
        "final_audit_conclusion": (
            f"Overall audit status: {summary['overall_audit_status']}. "
            "Deterministic findings remain the authoritative source of truth."
        ),
    }


def _parse_ai_analysis_text(
    raw_text: str,
    model_name: str | None,
    summary: dict[str, Any],
    findings: list[dict[str, Any]],
) -> dict[str, Any]:
    """Parse AI-generated analysis JSON or text, falling back safely on failure."""
    cleaned = (raw_text or "").strip()
    if not cleaned or any(
        marker in cleaned for marker in ("[PARTIAL_FAILURE]", "[INVALID_MODEL_RESPONSE]")
    ):
        return _build_deterministic_fallback_ai_section(
            summary,
            findings,
            cleaned or "Model returned an empty response.",
        )

    # Strip optional markdown code fences
    candidate = cleaned
    if candidate.startswith("```"):
        lines = candidate.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        candidate = "\n".join(lines).strip()

    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError:
        parsed = None

    if isinstance(parsed, dict) and any(
        k in parsed
        for k in (
            "executive_explanation",
            "risk_interpretations",
            "root_cause_hypotheses",
            "actionable_recommendations",
            "final_audit_conclusion",
        )
    ):
        raw_hyps = parsed.get("root_cause_hypotheses") or []
        if isinstance(raw_hyps, str):
            raw_hyps = [raw_hyps]
        labeled_hyps = [
            h if "[HYPOTHESIS]" in h.upper() else f"[HYPOTHESIS] {h}"
            for h in raw_hyps
            if str(h).strip()
        ]
        recs = parsed.get("actionable_recommendations") or []
        if isinstance(recs, str):
            recs = [recs]
        return {
            "available": True,
            "status": "AVAILABLE",
            "model": model_name,
            "unavailable_reason": None,
            "executive_explanation": str(parsed.get("executive_explanation") or ""),
            "risk_interpretations": str(parsed.get("risk_interpretations") or ""),
            "root_cause_hypotheses": labeled_hyps,
            "actionable_recommendations": [str(r) for r in recs if str(r).strip()],
            "final_audit_conclusion": str(parsed.get("final_audit_conclusion") or ""),
        }

    # Plain-text AI narrative fallback (never discarded if coherent)
    return {
        "available": True,
        "status": "AVAILABLE",
        "model": model_name,
        "unavailable_reason": None,
        "executive_explanation": cleaned,
        "risk_interpretations": "See executive AI explanation above.",
        "root_cause_hypotheses": [
            "[HYPOTHESIS] Interpretive commentary reflects AI synthesis of deterministic tool outputs."
        ],
        "actionable_recommendations": [
            f"[{f['finding_id']}] {f['recommended_investigation_action'][0]}"
            for f in findings
            if f["risk_severity"] in {"Critical", "High"}
        ],
        "final_audit_conclusion": (
            f"Overall audit status: {summary['overall_audit_status']}."
        ),
    }


def _generate_ai_analysis(
    summary: dict[str, Any],
    findings: list[dict[str, Any]],
    assistant_model: BaseLlm | str | None,
) -> dict[str, Any]:
    """Invoke the Gemini-integrated Audit Lead Agent for narrative audit analysis."""
    prompt = (
        "Generate an evidence-grounded audit analysis JSON object based strictly on "
        "specialist tool outputs. Do NOT invent transaction IDs, amounts, or policy rules. "
        "Return ONLY valid JSON with keys: "
        '"executive_explanation" (string), '
        '"risk_interpretations" (string), '
        '"root_cause_hypotheses" (array of strings each prefixed with "[HYPOTHESIS]"), '
        '"actionable_recommendations" (array of strings), '
        '"final_audit_conclusion" (string).'
    )
    assistant = AuditPilotAssistant(model=assistant_model)
    try:
        response = assistant.ask(prompt)
    except MissingCredentialsError as exc:
        return _build_deterministic_fallback_ai_section(summary, findings, str(exc))
    except Exception as exc:
        return _build_deterministic_fallback_ai_section(
            summary,
            findings,
            f"{type(exc).__name__}: {exc}",
        )

    return _parse_ai_analysis_text(
        response.get("answer", ""),
        response.get("model"),
        summary,
        findings,
    )


def build_audit_report(
    *,
    include_ai_analysis: bool = True,
    assistant_model: BaseLlm | str | None = None,
    audit_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a complete, evidence-grounded audit report dictionary."""
    now = datetime.now(timezone.utc)
    if audit_data is None:
        classification = build_risk_classification()
        ledger_profile = load_ledger()["stats"]
        tb_stats = check_trial_balance()["stats"]
        benford_stats = benford_test()["stats"]
        ratio_stats = ratio_table()["stats"]
        policy_stats = load_policy()["stats"]
    else:
        if not isinstance(audit_data, dict):
            raise ValueError("audit_data must be a dictionary.")
        classification = audit_data
        ledger_profile = audit_data.get("ledger_profile", {})
        tb_stats = audit_data.get("trial_balance", {})
        benford_stats = audit_data.get("benford", {})
        ratio_stats = audit_data.get("ratios", {})
        policy_stats = audit_data.get("policy", {})

    raw_findings = list(classification.get("findings") or [])
    detailed_findings = [_normalize_finding(item) for item in raw_findings]

    risk_distribution = {"Critical": 0, "High": 0, "Medium": 0, "Low": 0}
    for f in detailed_findings:
        sev = f["risk_severity"]
        risk_distribution[sev] = risk_distribution.get(sev, 0) + 1

    flagged_findings_count = sum(
        1
        for f in detailed_findings
        if f["determination"] in {"CONFIRMED_VIOLATION", "POTENTIAL_RISK"}
        or f["evidence"]["flagged_count"] > 0
    )

    total_transactions = int(
        classification.get("ledger_row_count")
        or ledger_profile.get("row_count")
        or 0
    )

    if total_transactions == 0:
        overall_status = "INCOMPLETE"
    elif risk_distribution["Critical"] > 0 or risk_distribution["High"] > 0:
        overall_status = "ATTENTION_REQUIRED"
    elif risk_distribution["Medium"] > 0:
        overall_status = "REVIEW_RECOMMENDED"
    else:
        overall_status = "PASS"

    observations: list[str] = []
    if total_transactions == 0:
        observations.append("No ledger transactions were available for analysis.")
    else:
        observations.append(
            f"Analyzed {total_transactions:,} ledger transactions spanning "
            f"{ledger_profile.get('date_min', 'N/A')} to {ledger_profile.get('date_max', 'N/A')}."
        )
    if tb_stats.get("status") == "FAIL":
        observations.append(
            f"Trial balance imbalance detected: debits exceed credits by INR "
            f"{tb_stats.get('difference', 0.0):,.2f}."
        )
    if benford_stats.get("sample_size"):
        observations.append(
            f"Benford screening across {benford_stats['sample_size']} amounts showed "
            f"{benford_stats.get('conformity')} (MAD={benford_stats.get('mad', 0):.4f}); "
            "statistical deviation alone is not proof of fraud."
        )
    if ratio_stats.get("limitations"):
        observations.append(ratio_stats["limitations"])

    executive_summary = {
        "total_transactions_analyzed": total_transactions,
        "audit_checks_performed": AUDIT_CHECKS_PERFORMED if total_transactions > 0 else 0,
        "flagged_findings_count": flagged_findings_count,
        "total_findings_reported": len(detailed_findings),
        "risk_distribution": risk_distribution,
        "confirmed_violation_count": sum(
            1 for f in detailed_findings if f["determination"] == "CONFIRMED_VIOLATION"
        ),
        "potential_risk_count": sum(
            1 for f in detailed_findings if f["determination"] == "POTENTIAL_RISK"
        ),
        "overall_audit_status": overall_status,
        "important_observations": observations,
    }

    if include_ai_analysis:
        ai_analysis = _generate_ai_analysis(executive_summary, detailed_findings, assistant_model)
    else:
        ai_analysis = _build_deterministic_fallback_ai_section(
            executive_summary,
            detailed_findings,
            "AI commentary disabled for deterministic-only report run.",
        )

    report = {
        "metadata": {
            "report_id": f"AP-{now.strftime('%Y%m%d-%H%M%S')}",
            "generated_at": now.isoformat(),
            "audit_period": {
                "start": ledger_profile.get("date_min"),
                "end": ledger_profile.get("date_max"),
            },
            "policy_rule_count": int(
                classification.get("policy_rule_count")
                or policy_stats.get("rule_count")
                or 0
            ),
            "ai_analysis_available": ai_analysis["available"],
            "ai_model": ai_analysis.get("model"),
            "source_of_truth": "deterministic_audit_engine",
        },
        "executive_summary": executive_summary,
        "detailed_findings": detailed_findings,
        "ai_analysis": ai_analysis,
        "policy_rules": policy_stats.get("rules", []),
    }
    return sanitize_report_data(report)
