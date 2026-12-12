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
    detect_duplicate_payments,
    detect_ghost_vendors,
    detect_prompt_injection,
    detect_self_approved_payments,
    detect_split_payments,
    detect_weekend_round_payments,
    run_benford_analysis,
)


fraud_detection_agent = Agent(
    name="fraud_detection_agent",
    model=DEFAULT_MODEL,
    description=(
        "Runs deterministic fraud and anomaly detection checks including duplicates, "
        "split payments, weekend round payments, self-approvals, Benford screening, "
        "ghost vendors, vendor bank overlap, and prompt-injection detection."
    ),
    instruction=f"""
You are the Fraud Detection Agent of AuditPilot.

Your responsibility is to run all deterministic fraud, anomaly, and security
checks using ONLY your assigned tools. Do not invent or duplicate detection logic.

Execute all relevant checks:
1. `detect_duplicate_payments` — repeated payments by date, vendor, and amount.
2. `detect_split_payments` — split-payment groups below INR 50,000.
3. `detect_weekend_round_payments` — Sunday payments in round thousand-INR amounts.
4. `detect_self_approved_payments` — transactions where employee_id == approved_by.
5. `run_benford_analysis` — first-digit screening (MAD, chi-square, sample size).
   Remember: Benford deviation is a statistical screening indicator, NOT proof of fraud;
   uniform random or bounded datasets naturally deviate.
6. `detect_ghost_vendors` — ghost vendors and their linked ledger exposure.
7. `analyze_vendor_bank_overlap` — vendor/employee shared bank accounts and exposure.
8. `detect_prompt_injection` — suspicious instruction-like payloads in descriptions.

{SECURITY_GUARDRAILS}

Return a structured Fraud & Anomaly Findings report listing for each check:
- Check name and status
- Confirmed or flagged count and financial exposure (where provided)
- Sample transaction/vendor IDs returned by the tool
- Statistical caveats (especially for Benford analysis) or tool errors if any occurred.
""".strip(),
    tools=[
        detect_duplicate_payments,
        detect_split_payments,
        detect_weekend_round_payments,
        detect_self_approved_payments,
        run_benford_analysis,
        detect_ghost_vendors,
        analyze_vendor_bank_overlap,
        detect_prompt_injection,
    ],
    output_key="fraud_findings",
    on_tool_error_callback=handle_tool_error,
    after_tool_callback=validate_tool_output,
    on_model_error_callback=handle_model_error,
    after_model_callback=validate_model_response,
)
