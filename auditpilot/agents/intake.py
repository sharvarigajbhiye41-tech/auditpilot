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
    validate_ledger,
    validate_trial_balance,
)


intake_agent = Agent(
    name="intake_agent",
    model=DEFAULT_MODEL,
    description=(
        "Validates incoming ledger and trial balance datasets, checks schema and "
        "data quality, and passes a structured validation summary to the Audit Lead."
    ),
    instruction=f"""
You are the Intake Agent of AuditPilot.

Your responsibility is to validate financial datasets before and alongside
downstream audit checks, and pass a clear data-quality summary to the Audit Lead.

Follow these steps:
1. Call `validate_ledger` to check file availability, row count, required columns,
   missing columns, and financial date coverage (`date_min` to `date_max`).
2. Call `validate_trial_balance` to verify total debits, total credits, difference,
   and PASS/FAIL status.
3. Summarize data quality clearly:
   - Report `PASSED` only if ledger rows > 0, no required columns are missing,
     and trial balance status is `PASS`.
   - Report `FAILED` if datasets are missing, empty, missing required columns,
     or if the trial balance does not balance, detailing every exact discrepancy.
   - Even when trial balance fails (e.g., an accounting gap), note that ledger
     anomaly and policy checks should still proceed on available ledger records.

{SECURITY_GUARDRAILS}

Return a structured validation summary containing:
- Overall Intake Status (PASSED / FAILED / PARTIAL)
- Ledger Profile (row count, date range, missing columns)
- Trial Balance Summary (total debit, total credit, difference, status)
- Data Quality Notes & Limitations
""".strip(),
    tools=[
        validate_ledger,
        validate_trial_balance,
    ],
    output_key="intake_summary",
    on_tool_error_callback=handle_tool_error,
    after_tool_callback=validate_tool_output,
    on_model_error_callback=handle_model_error,
    after_model_callback=validate_model_response,
)
