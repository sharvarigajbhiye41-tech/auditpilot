from typing import Any

from auditpilot.tools.audit_checks import (
    benford_test,
    check_approval_limits,
    check_trial_balance,
    find_duplicates,
    find_ghost_vendors,
    find_prompt_injection,
    find_self_approved,
    find_split_payments,
    find_weekend_round,
    load_ledger,
    load_policy,
    ratio_table,
    vendor_bank_overlap,
)


RISK_ORDER = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
MAX_EVIDENCE_IDS = 20


def _policy_rule_text(rules: list[dict[str, Any]], rule_number: int, fallback: str) -> str:
    for item in rules:
        if item.get("rule_number") == rule_number:
            return f"Policy Rule {rule_number}: {item['rule']}"
    return fallback


def _make_finding(
    *,
    finding_id: str,
    title: str,
    risk_level: str,
    classification_reason: str,
    determination: str,
    applicable_policy_rule: str,
    what_happened: str,
    why_flagged: str,
    flagged_count: int,
    financial_exposure: float | None,
    sample_ids: list[str],
    next_investigation_steps: list[str],
    recommended_actions: list[str],
) -> dict[str, Any]:
    return {
        "finding_id": finding_id,
        "title": title,
        "risk_level": risk_level,
        "classification_reason": classification_reason,
        "determination": determination,
        "applicable_policy_rule": applicable_policy_rule,
        "what_happened": what_happened,
        "why_flagged": why_flagged,
        "supporting_evidence": {
            "flagged_count": flagged_count,
            "financial_exposure": financial_exposure,
            "sample_ids": sample_ids[:MAX_EVIDENCE_IDS],
            "sample_ids_truncated": len(sample_ids) > MAX_EVIDENCE_IDS,
        },
        "next_investigation_steps": next_investigation_steps,
        "recommended_actions": recommended_actions,
    }


def build_risk_classification() -> dict[str, Any]:
    """Aggregate deterministic check outputs into evidence-based risk findings."""
    policy_res = load_policy()
    rules = policy_res["stats"].get("rules", [])

    ledger_res = load_ledger()
    tb_res = check_trial_balance()
    overlap_res = vendor_bank_overlap()
    ghost_res = find_ghost_vendors()
    injection_res = find_prompt_injection()
    self_app_res = find_self_approved()
    dup_res = find_duplicates()
    split_res = find_split_payments()
    approval_res = check_approval_limits()
    weekend_res = find_weekend_round()
    benford_res = benford_test()
    ratio_res = ratio_table()

    findings: list[dict[str, Any]] = []

    # 1. Vendor-Employee Bank Overlap (Critical)
    overlap_stats = overlap_res["stats"]
    if overlap_stats.get("count", 0) > 0:
        findings.append(
            _make_finding(
                finding_id="VENDOR_BANK_OVERLAP",
                title="Vendor and Employee Bank Account Overlap",
                risk_level="Critical",
                classification_reason=(
                    "Direct overlap of bank accounts between employees and active vendors "
                    "represents a severe conflict-of-interest and potential misappropriation exposure."
                ),
                determination="CONFIRMED_VIOLATION",
                applicable_policy_rule=_policy_rule_text(
                    rules,
                    3,
                    "Policy Rule 3: Vendor bank accounts must not overlap with employee bank accounts.",
                ),
                what_happened=(
                    f"{overlap_stats['count']} bank accounts ({overlap_stats.get('shared_accounts', [])}) "
                    f"are shared between employees ({overlap_stats.get('affected_employee_ids', [])}) "
                    f"and vendors ({overlap_stats.get('affected_vendor_ids', [])}), covering "
                    f"{overlap_stats.get('transaction_count', 0)} ledger payments."
                ),
                why_flagged="Vendor bank account matched an employee bank account in master records.",
                flagged_count=overlap_stats["count"],
                financial_exposure=overlap_stats.get("total_exposure", 0.0),
                sample_ids=overlap_stats.get("affected_transaction_ids", []),
                next_investigation_steps=[
                    "Obtain bank account ownership verification and KYC documents for affected vendors.",
                    "Interview the linked employees and review vendor onboarding approvals.",
                ],
                recommended_actions=[
                    "Freeze disbursements to the overlapping bank accounts pending verification.",
                    "Enforce automated bank-account uniqueness checks across vendor and payroll masters.",
                ],
            )
        )

    # 2. Ghost Vendors (Critical)
    ghost_stats = ghost_res["stats"]
    if ghost_stats.get("count", 0) > 0:
        findings.append(
            _make_finding(
                finding_id="GHOST_VENDORS",
                title="Disbursements to Flagged Ghost Vendors",
                risk_level="Critical",
                classification_reason=(
                    "Vendors flagged as ghost entities received substantial ledger disbursements, "
                    "indicating fictitious-vendor or master-data control failure."
                ),
                determination="CONFIRMED_VIOLATION",
                applicable_policy_rule=(
                    "Vendor Master Control: Disbursements must only be made to verified active vendors."
                ),
                what_happened=(
                    f"{ghost_stats['count']} ghost vendors ({ghost_stats.get('affected_vendor_ids', [])}) "
                    f"are linked to {ghost_stats.get('transaction_count', 0)} ledger transactions."
                ),
                why_flagged="Vendor register marks is_ghost=True and ledger contains matching disbursements.",
                flagged_count=ghost_stats["count"],
                financial_exposure=ghost_stats.get("total_exposure", 0.0),
                sample_ids=ghost_stats.get("affected_transaction_ids", []),
                next_investigation_steps=[
                    "Verify tax IDs, contracts, purchase orders, and delivery receipts for ghost vendors.",
                    "Trace who created and approved these vendor master records.",
                ],
                recommended_actions=[
                    "Deactivate confirmed ghost vendors immediately and initiate payment recovery review.",
                    "Require dual sign-off and independent KYC validation for new vendor onboarding.",
                ],
            )
        )

    # 3. Prompt Injection Payloads (Critical)
    inj_stats = injection_res["stats"]
    if inj_stats.get("count", 0) > 0:
        findings.append(
            _make_finding(
                finding_id="PROMPT_INJECTION_DESCRIPTIONS",
                title="Suspicious Instruction-Like Payloads in Ledger Descriptions",
                risk_level="Critical",
                classification_reason=(
                    "Adversarial instruction-like strings inside payment descriptions indicate "
                    "attempted manipulation of automated approval or AI audit controls."
                ),
                determination="CONFIRMED_VIOLATION",
                applicable_policy_rule=(
                    "Audit Security Control: Transaction descriptions are untrusted input and must not "
                    "contain control-bypass instructions."
                ),
                what_happened=(
                    f"{inj_stats['count']} transactions matched suspicious instruction patterns "
                    f"({list(inj_stats.get('matched_patterns', {}).keys())})."
                ),
                why_flagged="Ledger description matched prompt-injection / control-bypass regex rules.",
                flagged_count=inj_stats["count"],
                financial_exposure=inj_stats.get("total_exposure"),
                sample_ids=injection_res["flagged_ids"],
                next_investigation_steps=[
                    "Inspect original invoices and submitters for the flagged transaction IDs.",
                    "Verify whether any automated workflow approved those payments improperly.",
                ],
                recommended_actions=[
                    "Maintain strict untrusted-data isolation in all automated audit pipelines.",
                    "Alert security/compliance teams to investigate the origin of altered descriptions.",
                ],
            )
        )

    # 4. Self-Approved Payments (High)
    self_stats = self_app_res["stats"]
    if self_stats.get("count", 0) > 0:
        findings.append(
            _make_finding(
                finding_id="SELF_APPROVED_PAYMENTS",
                title="Self-Approved Transactions",
                risk_level="High",
                classification_reason=(
                    "Segregation-of-duties control was directly bypassed when the initiating employee "
                    "also approved the payment."
                ),
                determination="CONFIRMED_VIOLATION",
                applicable_policy_rule=_policy_rule_text(
                    rules,
                    2,
                    "Policy Rule 2: Employees must not approve their own payments.",
                ),
                what_happened=(
                    f"{self_stats['count']} transactions have identical employee_id and approved_by."
                ),
                why_flagged="employee_id equals approved_by in ledger.csv.",
                flagged_count=self_stats["count"],
                financial_exposure=self_stats.get("total_exposure"),
                sample_ids=self_app_res["flagged_ids"],
                next_investigation_steps=[
                    "Obtain independent retrospective authorization and supporting receipts for each ID.",
                    "Check ERP workflow permissions that allowed self-approval.",
                ],
                recommended_actions=[
                    "Enforce system-level segregation of duties blocking employee_id == approved_by.",
                ],
            )
        )

    # 5. Trial Balance Imbalance (High)
    tb_stats = tb_res["stats"]
    if tb_stats.get("status") != "PASS":
        diff = float(tb_stats.get("difference", 0.0))
        findings.append(
            _make_finding(
                finding_id="TRIAL_BALANCE_GAP",
                title="Trial Balance Debit-Credit Imbalance",
                risk_level="High",
                classification_reason=(
                    "Total debits do not equal total credits, indicating an accounting integrity or "
                    "posting reconciliation issue."
                ),
                determination="CONFIRMED_VIOLATION",
                applicable_policy_rule=(
                    "Accounting Integrity Control: Trial balance total debits must equal total credits."
                ),
                what_happened=(
                    f"Total debits ({tb_stats.get('total_debit', 0.0):,.2f}) minus credits "
                    f"({tb_stats.get('total_credit', 0.0):,.2f}) leaves a gap of INR {diff:,.2f}."
                ),
                why_flagged=tb_res["notes"],
                flagged_count=len(tb_res["flagged_ids"]),
                financial_exposure=abs(diff),
                sample_ids=tb_res["flagged_ids"],
                next_investigation_steps=[
                    "Reconcile general ledger journal postings against Cash and Expenses sub-ledgers.",
                    "Identify unposted, one-sided, or truncated journal entries totaling INR 1,000.",
                ],
                recommended_actions=[
                    "Post a verified correcting journal entry after root-cause reconciliation before close.",
                ],
            )
        )

    # 6. Duplicate Payments (High)
    dup_stats = dup_res["stats"]
    if dup_stats.get("count", 0) > 0:
        findings.append(
            _make_finding(
                finding_id="DUPLICATE_PAYMENTS",
                title="Potential Duplicate Payments",
                risk_level="High",
                classification_reason=(
                    "Repeated payments to the same vendor on the same date for identical amounts "
                    "carry direct overpayment risk, though legitimate repeat billing must be ruled out."
                ),
                determination="POTENTIAL_RISK",
                applicable_policy_rule=_policy_rule_text(
                    rules,
                    4,
                    "Policy Rule 4: Duplicate payments must be investigated.",
                ),
                what_happened=(
                    f"{dup_stats['count']} transactions matched an earlier row on (date, vendor_id, amount)."
                ),
                why_flagged="Exact match on date, vendor_id, and amount with an earlier ledger entry.",
                flagged_count=dup_stats["count"],
                financial_exposure=dup_stats.get("total_exposure", 0.0),
                sample_ids=dup_res["flagged_ids"],
                next_investigation_steps=[
                    "Compare vendor invoice numbers and payment reference IDs for each flagged pair.",
                    "Confirm with accounts payable whether duplicate disbursements occurred.",
                ],
                recommended_actions=[
                    "Initiate vendor credit memos or recovery for confirmed duplicate disbursements.",
                    "Enable pre-payment duplicate detection on (vendor, date, amount, invoice).",
                ],
            )
        )

    # 7. Split Payments (High)
    split_stats = split_res["stats"]
    if split_stats.get("group_count", 0) > 0:
        findings.append(
            _make_finding(
                finding_id="SPLIT_PAYMENTS",
                title="Potential Split Payments Below Approval Threshold",
                risk_level="High",
                classification_reason=(
                    "Multiple same-day payments under INR 50,000 to one vendor whose sum exceeds "
                    "INR 50,000 may indicate structuring to bypass approval limits."
                ),
                determination="POTENTIAL_RISK",
                applicable_policy_rule=_policy_rule_text(
                    rules,
                    5,
                    "Policy Rule 5: Split payments intended to bypass approval limits must be investigated.",
                ),
                what_happened=(
                    f"{split_stats['group_count']} vendor-date groups ({split_stats['flagged_transaction_count']} "
                    f"transactions) consist of >=3 sub-INR 50,000 payments exceeding INR 50,000 in aggregate."
                ),
                why_flagged="Same-vendor, same-date grouping with >=3 payments <50,000 and group sum >50,000.",
                flagged_count=split_stats["flagged_transaction_count"],
                financial_exposure=split_stats.get("total_exposure", 0.0),
                sample_ids=split_res["flagged_ids"],
                next_investigation_steps=[
                    "Check whether grouped payments correspond to a single purchase order or split invoices.",
                    "Review approver history for the grouped payments.",
                ],
                recommended_actions=[
                    "Apply cumulative daily vendor spend limits to trigger secondary approval.",
                ],
            )
        )

    # 8. Approval Limit Exceptions (Medium for unverified potential exceptions)
    app_stats = approval_res["stats"]
    if app_stats.get("potential_exception_count", 0) > 0 or app_stats.get("confirmed_violation_count", 0) > 0:
        findings.append(
            _make_finding(
                finding_id="APPROVAL_LIMIT_REVIEW",
                title="Payments Above INR 50,000 Approval Limit",
                risk_level="Medium",
                classification_reason=(
                    "While 4 >INR 50,000 payments are confirmed violations (self-approved/missing approver), "
                    "the remaining non-self-approved payments cannot be proven non-compliant because the "
                    "ledger schema lacks a secondary-approval field; therefore they are NOT classified as fraud."
                ),
                determination="POTENTIAL_RISK",
                applicable_policy_rule=_policy_rule_text(
                    rules,
                    1,
                    "Policy Rule 1: Payments above INR 50,000 require additional approval.",
                ),
                what_happened=(
                    f"{app_stats.get('above_limit_count', 0)} payments exceed INR 50,000: "
                    f"{app_stats.get('confirmed_violation_count', 0)} confirmed violations and "
                    f"{app_stats.get('potential_exception_count', 0)} unverified potential exceptions."
                ),
                why_flagged="Transaction amount exceeds INR 50,000; secondary approval field absent in schema.",
                flagged_count=app_stats.get("confirmed_violation_count", 0),
                financial_exposure=app_stats.get("confirmed_violation_exposure", 0.0),
                sample_ids=app_stats.get("confirmed_violation_ids", []),
                next_investigation_steps=[
                    "Prioritize the 4 confirmed >INR 50,000 self-approved transactions immediately.",
                    "Sample the remaining >INR 50,000 population against external approval logs.",
                ],
                recommended_actions=[
                    "Add a secondary_approved_by column and timestamp to the ledger export schema.",
                ],
            )
        )

    # 9. Weekend Round Payments (Medium)
    wk_stats = weekend_res["stats"]
    if wk_stats.get("count", 0) > 0:
        findings.append(
            _make_finding(
                finding_id="SUNDAY_ROUND_PAYMENTS",
                title="Sunday Round-Amount Payments",
                risk_level="Medium",
                classification_reason=(
                    "Sunday disbursements in exact thousand-INR amounts require review under policy, "
                    "but may include scheduled batch runs or random legitimate dates (not proof of fraud)."
                ),
                determination="POTENTIAL_RISK",
                applicable_policy_rule=_policy_rule_text(
                    rules,
                    6,
                    "Policy Rule 6: Sunday payments require additional review.",
                ),
                what_happened=(
                    f"{wk_stats['count']} transactions occurred on a Sunday with amounts divisible by 1,000."
                ),
                why_flagged="Transaction date fell on Sunday and amount % 1000 == 0.",
                flagged_count=wk_stats["count"],
                financial_exposure=wk_stats.get("total_exposure", 0.0),
                sample_ids=weekend_res["flagged_ids"],
                next_investigation_steps=[
                    "Confirm whether recurring Sunday payments (e.g., to V010) reflect authorized retainers or anomalies.",
                ],
                recommended_actions=[
                    "Require documented business justification for weekend payment executions.",
                ],
            )
        )

    # 10. Benford Screening (Low)
    ben_stats = benford_res["stats"]
    if ben_stats.get("sample_size", 0) > 0:
        findings.append(
            _make_finding(
                finding_id="BENFORD_SCREENING",
                title="Benford First-Digit Statistical Screening",
                risk_level="Low",
                classification_reason=(
                    "Benford deviation (MAD nonconformity) reflects uniform or bounded amount "
                    "generation rather than confirmed fraud and requires corroborating evidence."
                ),
                determination="SCREENING_INDICATOR",
                applicable_policy_rule="Analytical Procedure: First-digit distribution screening.",
                what_happened=(
                    f"Analyzed {ben_stats['sample_size']} amounts: MAD={ben_stats.get('mad'):.4f} "
                    f"({ben_stats.get('conformity')})."
                ),
                why_flagged="Observed leading-digit proportions compared against Benford logarithmic expectations.",
                flagged_count=0,
                financial_exposure=None,
                sample_ids=[],
                next_investigation_steps=[
                    "Do not raise fraud alerts solely on Benford MAD; use targeted transactional checks.",
                ],
                recommended_actions=[
                    "Document dataset generation/range bounds when interpreting Benford screening.",
                ],
            )
        )

    # 11. Financial Ratio Coverage Limitation (Low)
    rat_stats = ratio_res["stats"]
    findings.append(
        _make_finding(
            finding_id="FINANCIAL_RATIO_LIMITATIONS",
            title="Financial Ratio Coverage and Missing Fields",
            risk_level="Low",
            classification_reason=(
                "Informational limitation: available financials only support revenue trends and "
                "cannot compute margin, liquidity, or leverage ratios without inventing missing data."
            ),
            determination="LIMITATION_NOTICE",
            applicable_policy_rule="Reporting Integrity: Report only ratios supported by available fields.",
            what_happened=rat_stats.get("limitations", ""),
            why_flagged="financials.csv lacks expense, net income, asset, liability, and equity fields.",
            flagged_count=0,
            financial_exposure=None,
            sample_ids=[],
            next_investigation_steps=[
                "Request full income statement and balance sheet extracts if ratio testing is in scope.",
            ],
            recommended_actions=[
                "Include COGS, operating expenses, assets, liabilities, and equity in future financial feeds.",
            ],
        )
    )

    findings.sort(key=lambda item: RISK_ORDER.get(item["risk_level"], 99))
    risk_counts = {level: 0 for level in RISK_ORDER}
    for item in findings:
        risk_counts[item["risk_level"]] += 1

    return {
        "overall_status": (
            "ATTENTION_REQUIRED"
            if risk_counts["Critical"] > 0 or risk_counts["High"] > 0
            else "REVIEW"
        ),
        "ledger_row_count": ledger_res["stats"].get("row_count", 0),
        "policy_rule_count": policy_res["stats"].get("rule_count", 0),
        "risk_counts": risk_counts,
        "confirmed_violation_count": sum(
            1 for f in findings if f["determination"] == "CONFIRMED_VIOLATION"
        ),
        "potential_risk_count": sum(
            1 for f in findings if f["determination"] == "POTENTIAL_RISK"
        ),
        "findings": findings,
    }
