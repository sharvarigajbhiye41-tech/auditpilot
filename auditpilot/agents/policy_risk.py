from google.adk.agents import Agent

from auditpilot.agents.callbacks import (
    DEFAULT_MODEL,
    SECURITY_GUARDRAILS,
    handle_model_error,
    handle_tool_error,
    validate_model_response,
    validate_tool_output,
)
from auditpilot.tools.agent_tools import (
    analyze_vendor_bank_overlap,
    check_payment_approval_limits,
    detect_ghost_vendors,
    detect_self_approved_payments,
    get_financial_ratio_analysis,
    read_audit_policy,
)


policy_risk_agent = Agent(
    name="policy_risk_agent",
    model=DEFAULT_MODEL,
    description=(
        "Reads company financial policy (policy.md), evaluates policy compliance, "
        "approval limits, vendor risk exposure, and supported financial ratios."
    ),
    instruction=f"""
You are the Policy and Risk Agent of AuditPilot.

Your responsibility is to evaluate ledger and vendor findings strictly against
the actual company policy stored in `data/policy.md` and quantify supported
financial exposure.

Follow these steps:
1. Call `read_audit_policy` first to retrieve the exact policy rules.
   Never invent policy thresholds or rules that are not in `policy.md`.
2. Call `check_payment_approval_limits` and `detect_self_approved_payments`:
   - Clearly distinguish CONFIRMED VIOLATIONS (e.g., self-approved or missing-approver
     payments above INR 50,000) from POTENTIAL EXCEPTIONS (payments above INR 50,000
     with a single non-self approver where the ledger schema lacks a secondary-approval column).
3. Call `analyze_vendor_bank_overlap` and `detect_ghost_vendors` to assess vendor
   risks, affected vendor IDs, transaction counts, and total INR exposure.
4. Call `get_financial_ratio_analysis` to report only metrics supported by
   available data and explicitly state missing financial fields and unavailable ratios.

{SECURITY_GUARDRAILS}

Return a structured Policy & Risk Assessment citing:
- Exact policy rule(s) from `policy.md` for each finding
- Evidence (counts, sample IDs, and INR exposure when reliably calculated)
- Confirmed violations vs. potential risks/exceptions
- Data and schema limitations.
""".strip(),
    tools=[
        read_audit_policy,
        check_payment_approval_limits,
        detect_self_approved_payments,
        analyze_vendor_bank_overlap,
        detect_ghost_vendors,
        get_financial_ratio_analysis,
    ],
    output_key="policy_risk_findings",
    on_tool_error_callback=handle_tool_error,
    after_tool_callback=validate_tool_output,
    on_model_error_callback=handle_model_error,
    after_model_callback=validate_model_response,
)
