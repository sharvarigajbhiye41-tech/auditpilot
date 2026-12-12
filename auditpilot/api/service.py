from datetime import datetime, timezone
import io
from pathlib import Path
import re
import shutil
from typing import Any

import pandas as pd
from google.adk.models import BaseLlm

from auditpilot.assistant import AuditPilotAssistant
from auditpilot.config import MissingCredentialsError, load_gemini_config
from auditpilot.reporting import REPORTS_DIR, generate_and_save_reports
from auditpilot.tools import audit_checks
from auditpilot.tools.agent_tools import (
    analyze_vendor_bank_overlap,
    check_payment_approval_limits,
    detect_duplicate_payments,
    detect_ghost_vendors,
    detect_prompt_injection,
    detect_self_approved_payments,
    detect_split_payments,
    detect_weekend_round_payments,
    get_financial_ratio_analysis,
    read_audit_policy,
    run_benford_analysis,
    validate_ledger,
    validate_trial_balance,
)
from auditpilot.tools.risk_engine import build_risk_classification


PROJECT_ROOT = Path(__file__).resolve().parents[2]
STAGED_DIR = PROJECT_ROOT / "uploads" / "staged"
BACKUP_DIR = PROJECT_ROOT / "uploads" / "backups"
MAX_UPLOAD_BYTES = 20 * 1024 * 1024  # 20 MB

ALLOWED_DATASET_SCHEMAS: dict[str, list[str]] = {
    "ledger.csv": [
        "transaction_id",
        "date",
        "vendor_id",
        "amount",
        "description",
        "approved_by",
        "employee_id",
    ],
    "vendors.csv": ["vendor_id", "vendor_name", "bank_account", "is_ghost"],
    "employees.csv": ["employee_id", "employee_name", "bank_account"],
    "trial_balance.csv": ["account", "debit", "credit"],
    "financials.csv": ["date", "revenue"],
}

_ACTIVITY_LOG: list[dict[str, Any]] = []
_SAFE_REPORT_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def record_activity(action: str, detail: str, status: str = "OK") -> None:
    """Append an entry to the in-memory recent audit activity log."""
    _ACTIVITY_LOG.insert(
        0,
        {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "action": action,
            "detail": detail,
            "status": status,
        },
    )
    del _ACTIVITY_LOG[25:]


def get_recent_activity() -> list[dict[str, Any]]:
    """Return recent audit activity entries (newest first)."""
    if _ACTIVITY_LOG:
        return list(_ACTIVITY_LOG)
    # Seed non-fabricated initial activity from existing artifacts on disk
    seeded: list[dict[str, Any]] = []
    if REPORTS_DIR.exists():
        for path in sorted(REPORTS_DIR.glob("audit_report_*.json"), reverse=True)[:5]:
            seeded.append({
                "timestamp": datetime.fromtimestamp(
                    path.stat().st_mtime, tz=timezone.utc
                ).isoformat(),
                "action": "Report Available",
                "detail": f"Generated report bundle {path.stem}",
                "status": "OK",
            })
    return seeded


def get_dashboard_data() -> dict[str, Any]:
    """Compute live dashboard overview metrics from the deterministic audit engine."""
    ledger_info = validate_ledger()
    tb_info = validate_trial_balance()
    benford_info = run_benford_analysis()
    ratio_info = get_financial_ratio_analysis()
    classification = build_risk_classification()

    dup = audit_checks.find_duplicates()
    split = audit_checks.find_split_payments()
    weekend = audit_checks.find_weekend_round()
    self_app = audit_checks.find_self_approved()
    ghost = audit_checks.find_ghost_vendors()
    overlap = audit_checks.vendor_bank_overlap()
    injection = audit_checks.find_prompt_injection()

    fraud_tx_ids = (
        set(dup["flagged_ids"])
        | set(split["flagged_ids"])
        | set(weekend["flagged_ids"])
        | set(self_app["flagged_ids"])
        | set(injection["flagged_ids"])
        | set(ghost["stats"].get("affected_transaction_ids", []))
        | set(overlap["stats"].get("affected_transaction_ids", []))
    )

    verified_exposures = {
        "ghost_vendors": float(ghost["stats"].get("total_exposure", 0.0)),
        "vendor_bank_overlap": float(overlap["stats"].get("total_exposure", 0.0)),
        "duplicate_payments": float(dup["stats"].get("total_exposure", 0.0)),
        "split_payments": float(split["stats"].get("total_exposure", 0.0)),
        "self_approved_payments": float(self_app["stats"].get("total_exposure") or 0.0),
        "weekend_round_payments": float(weekend["stats"].get("total_exposure", 0.0)),
        "prompt_injection": float(injection["stats"].get("total_exposure") or 0.0),
        "trial_balance_gap": float(tb_info["financial_exposure"] or 0.0),
    }

    # Calculate deduplicated transaction exposure across flagged ledger rows
    dedup_exposure = 0.0
    ledger_path = audit_checks.DATA_DIR / "ledger.csv"
    if ledger_path.exists() and fraud_tx_ids:
        try:
            df = pd.read_csv(ledger_path, usecols=["transaction_id", "amount"])
            matched = df[df["transaction_id"].astype(str).isin(fraud_tx_ids)]
            dedup_exposure = float(
                pd.to_numeric(matched["amount"], errors="coerce").fillna(0).sum()
            )
        except Exception:
            dedup_exposure = 0.0

    vendor_risk_ids = set(ghost["stats"].get("affected_vendor_ids", [])) | set(
        overlap["stats"].get("affected_vendor_ids", [])
    )

    benford_stats = benford_info["details"]
    benford_chart = [
        {
            "digit": str(d),
            "observed": round(
                float(benford_stats.get("observed_distribution", {}).get(str(d), 0.0)) * 100,
                2,
            ),
            "expected": round(
                float(benford_stats.get("expected_distribution", {}).get(str(d), 0.0)) * 100,
                2,
            ),
        }
        for d in range(1, 10)
    ]

    monthly_revenue = ratio_info["details"].get("supported_ratios", {}).get(
        "monthly_revenue_growth", []
    )

    return {
        "kpis": {
            "total_transactions_analyzed": int(
                ledger_info["details"].get("row_count", 0)
            ),
            "total_audit_checks": 12,
            "fraud_findings_count": len(fraud_tx_ids),
            "vendor_risk_count": len(vendor_risk_ids),
            "total_verified_exposure": dedup_exposure,
            "trial_balance_gap": verified_exposures["trial_balance_gap"],
            "overall_status": classification["overall_status"],
            "confirmed_violations": classification["confirmed_violation_count"],
            "potential_risks": classification["potential_risk_count"],
        },
        "risk_distribution": [
            {"name": level, "value": classification["risk_counts"].get(level, 0)}
            for level in ("Critical", "High", "Medium", "Low")
        ],
        "exposure_breakdown": [
            {"category": k.replace("_", " ").title(), "amount": v}
            for k, v in verified_exposures.items()
            if v > 0
        ],
        "monthly_revenue": monthly_revenue,
        "benford_chart": benford_chart,
        "recent_activity": get_recent_activity(),
    }


def get_fraud_findings_data(
    *,
    category: str | None = None,
    severity: str | None = None,
    search: str | None = None,
    limit: int = 200,
) -> dict[str, Any]:
    """Return category summaries and searchable/filterable flagged transactions."""
    dup = audit_checks.find_duplicates()
    split = audit_checks.find_split_payments()
    weekend = audit_checks.find_weekend_round()
    self_app = audit_checks.find_self_approved()
    ghost = audit_checks.find_ghost_vendors()
    overlap = audit_checks.vendor_bank_overlap()
    injection = audit_checks.find_prompt_injection()

    categories = [
        {
            "id": "duplicate_payments",
            "label": "Duplicate Payments",
            "severity": "High",
            "count": dup["stats"].get("count", 0),
            "exposure": float(dup["stats"].get("total_exposure", 0.0)),
            "tx_ids": dup["flagged_ids"],
        },
        {
            "id": "split_payments",
            "label": "Split Payments",
            "severity": "High",
            "count": split["stats"].get("flagged_transaction_count", 0),
            "group_count": split["stats"].get("group_count", 0),
            "exposure": float(split["stats"].get("total_exposure", 0.0)),
            "tx_ids": split["flagged_ids"],
        },
        {
            "id": "self_approved",
            "label": "Self-Approved Payments",
            "severity": "High",
            "count": self_app["stats"].get("count", 0),
            "exposure": float(self_app["stats"].get("total_exposure") or 0.0),
            "tx_ids": self_app["flagged_ids"],
        },
        {
            "id": "weekend_round",
            "label": "Sunday Round Payments",
            "severity": "Medium",
            "count": weekend["stats"].get("count", 0),
            "exposure": float(weekend["stats"].get("total_exposure", 0.0)),
            "tx_ids": weekend["flagged_ids"],
        },
        {
            "id": "ghost_vendors",
            "label": "Ghost Vendors",
            "severity": "Critical",
            "count": ghost["stats"].get("transaction_count", 0),
            "vendor_count": ghost["stats"].get("count", 0),
            "exposure": float(ghost["stats"].get("total_exposure", 0.0)),
            "tx_ids": ghost["stats"].get("affected_transaction_ids", []),
        },
        {
            "id": "vendor_bank_overlap",
            "label": "Vendor Bank Overlap",
            "severity": "Critical",
            "count": overlap["stats"].get("transaction_count", 0),
            "vendor_count": overlap["stats"].get("count", 0),
            "exposure": float(overlap["stats"].get("total_exposure", 0.0)),
            "tx_ids": overlap["stats"].get("affected_transaction_ids", []),
        },
        {
            "id": "prompt_injection",
            "label": "Prompt Injection",
            "severity": "Critical",
            "count": injection["stats"].get("count", 0),
            "exposure": float(injection["stats"].get("total_exposure") or 0.0),
            "tx_ids": injection["flagged_ids"],
        },
    ]

    # Build transaction-level rows by joining flagged IDs with ledger.csv
    tx_to_tags: dict[str, list[dict[str, str]]] = {}
    for cat in categories:
        for tx_id in cat["tx_ids"]:
            tx_to_tags.setdefault(str(tx_id), []).append(
                {"id": cat["id"], "label": cat["label"], "severity": cat["severity"]}
            )

    transactions: list[dict[str, Any]] = []
    ledger_path = audit_checks.DATA_DIR / "ledger.csv"
    if ledger_path.exists() and tx_to_tags:
        df = pd.read_csv(ledger_path)
        flagged_df = df[df["transaction_id"].astype(str).isin(tx_to_tags.keys())].copy()
        sev_rank = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}

        for _, row in flagged_df.iterrows():
            tx_id = str(row.get("transaction_id", ""))
            tags = tx_to_tags.get(tx_id, [])
            highest_sev = min(
                (t["severity"] for t in tags),
                key=lambda s: sev_rank.get(s, 9),
                default="Low",
            )
            cat_ids = [t["id"] for t in tags]
            cat_labels = [t["label"] for t in tags]
            record = {
                "transaction_id": tx_id,
                "date": str(row.get("date", "")),
                "vendor_id": str(row.get("vendor_id", "")),
                "amount": float(pd.to_numeric(row.get("amount"), errors="coerce") or 0.0),
                "employee_id": str(row.get("employee_id", "")),
                "approved_by": str(row.get("approved_by", "")),
                "description": str(row.get("description", "")),
                "untrusted_payload": "prompt_injection" in cat_ids,
                "categories": cat_ids,
                "category_labels": cat_labels,
                "severity": highest_sev,
            }
            if category and category != "all" and category not in cat_ids:
                continue
            if severity and severity != "all" and highest_sev.lower() != severity.lower():
                continue
            if search:
                q = search.strip().lower()
                haystack = (
                    f"{record['transaction_id']} {record['vendor_id']} "
                    f"{record['employee_id']} {record['approved_by']} "
                    f"{' '.join(cat_labels)}"
                ).lower()
                if q not in haystack:
                    continue
            transactions.append(record)

        transactions.sort(
            key=lambda item: (sev_rank.get(item["severity"], 9), -item["amount"])
        )

    total_matching = len(transactions)
    summary_categories = [
        {k: v for k, v in cat.items() if k != "tx_ids"} for cat in categories
    ]
    return {
        "categories": summary_categories,
        "total_matching": total_matching,
        "transactions": transactions[: max(1, min(limit, 500))],
    }


def get_vendor_risks_data() -> dict[str, Any]:
    """Combine vendor master records with ledger transactions and risk explanations."""
    vendors_path = audit_checks.DATA_DIR / "vendors.csv"
    employees_path = audit_checks.DATA_DIR / "employees.csv"
    ledger_path = audit_checks.DATA_DIR / "ledger.csv"

    if not vendors_path.exists():
        return {"summary": {"risky_vendor_count": 0, "total_exposure": 0.0}, "vendors": []}

    vendors_df = pd.read_csv(vendors_path)
    employees_df = pd.read_csv(employees_path) if employees_path.exists() else pd.DataFrame()
    ledger_df = pd.read_csv(ledger_path) if ledger_path.exists() else pd.DataFrame()

    emp_accounts = (
        employees_df.groupby("bank_account")["employee_id"].apply(list).to_dict()
        if not employees_df.empty and "bank_account" in employees_df.columns
        else {}
    )

    risky_vendors: list[dict[str, Any]] = []
    total_exposure = 0.0

    for _, vrow in vendors_df.iterrows():
        vid = str(vrow.get("vendor_id", ""))
        vname = str(vrow.get("vendor_name", ""))
        bank = str(vrow.get("bank_account", ""))
        is_ghost = str(vrow.get("is_ghost", "")).strip().lower() == "true"
        shared_emps = emp_accounts.get(bank, [])

        if not is_ghost and not shared_emps:
            continue

        reasons = []
        risk_categories = []
        if is_ghost:
            risk_categories.append("Ghost Vendor")
            reasons.append(
                "Vendor is flagged is_ghost=True in the vendor register while receiving payments."
            )
        if shared_emps:
            risk_categories.append("Employee Bank Overlap")
            reasons.append(
                f"Vendor bank account {bank} matches employee(s) {', '.join(shared_emps)} "
                "(violates Policy Rule 3)."
            )

        related_tx: list[dict[str, Any]] = []
        tx_count = 0
        exposure = 0.0
        if not ledger_df.empty:
            vtx = ledger_df[ledger_df["vendor_id"].astype(str) == vid]
            tx_count = len(vtx)
            exposure = float(pd.to_numeric(vtx["amount"], errors="coerce").fillna(0).sum())
            for _, trow in vtx.head(15).iterrows():
                related_tx.append({
                    "transaction_id": str(trow.get("transaction_id", "")),
                    "date": str(trow.get("date", "")),
                    "amount": float(pd.to_numeric(trow.get("amount"), errors="coerce") or 0.0),
                    "approved_by": str(trow.get("approved_by", "")),
                    "employee_id": str(trow.get("employee_id", "")),
                })

        total_exposure += exposure
        risky_vendors.append({
            "vendor_id": vid,
            "vendor_name": vname,
            "bank_account": bank,
            "risk_category": " & ".join(risk_categories),
            "risk_severity": "Critical",
            "shared_employee_ids": shared_emps,
            "transaction_count": tx_count,
            "total_exposure": exposure,
            "risk_explanation": " ".join(reasons),
            "related_transactions": related_tx,
        })

    risky_vendors.sort(key=lambda item: -item["total_exposure"])
    return {
        "summary": {
            "risky_vendor_count": len(risky_vendors),
            "total_exposure": total_exposure,
        },
        "vendors": risky_vendors,
    }


def validate_and_save_csv_upload(
    dataset_name: str,
    raw_bytes: bytes,
    *,
    confirm_overwrite: bool = False,
) -> dict[str, Any]:
    """Validate an uploaded CSV file and protect original datasets unless explicitly confirmed."""
    safe_name = Path(dataset_name).name
    if safe_name not in ALLOWED_DATASET_SCHEMAS:
        raise ValueError(
            f"Unsupported dataset '{dataset_name}'. Allowed: {sorted(ALLOWED_DATASET_SCHEMAS)}."
        )
    if len(raw_bytes) == 0:
        raise ValueError(f"Uploaded file '{safe_name}' is empty.")
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise ValueError(f"Uploaded file '{safe_name}' exceeds 20 MB size limit.")

    try:
        text = raw_bytes.decode("utf-8")
        df = pd.read_csv(io.StringIO(text))
    except UnicodeDecodeError as exc:
        raise ValueError(f"Uploaded file '{safe_name}' must be UTF-8 encoded CSV.") from exc
    except Exception as exc:
        raise ValueError(f"Invalid CSV syntax in '{safe_name}': {exc}") from exc

    required = ALLOWED_DATASET_SCHEMAS[safe_name]
    missing = [col for col in required if col not in df.columns]
    if missing:
        raise ValueError(f"Missing required columns for '{safe_name}': {missing}")
    if df.empty:
        raise ValueError(f"Uploaded CSV '{safe_name}' contains headers but zero data rows.")

    target_path = audit_checks.DATA_DIR / safe_name
    if target_path.exists() and not confirm_overwrite:
        STAGED_DIR.mkdir(parents=True, exist_ok=True)
        staged_path = STAGED_DIR / safe_name
        staged_path.write_bytes(raw_bytes)
        record_activity(
            "CSV Staged",
            f"{safe_name} validated ({len(df)} rows) — awaiting overwrite confirmation.",
            "WARNING",
        )
        return {
            "status": "staged",
            "dataset": safe_name,
            "row_count": len(df),
            "columns": list(df.columns),
            "overwritten": False,
            "requires_confirmation": True,
            "message": (
                f"Validated {safe_name} ({len(df)} rows). Original dataset was preserved; "
                "explicitly confirm overwrite to replace the active dataset."
            ),
        }

    audit_checks.DATA_DIR.mkdir(parents=True, exist_ok=True)
    if target_path.exists():
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        shutil.copy2(target_path, BACKUP_DIR / f"{target_path.stem}_{ts}.csv")

    target_path.write_bytes(raw_bytes)
    record_activity(
        "CSV Uploaded",
        f"Activated {safe_name} ({len(df)} rows).",
        "OK",
    )
    return {
        "status": "activated",
        "dataset": safe_name,
        "row_count": len(df),
        "columns": list(df.columns),
        "overwritten": True,
        "requires_confirmation": False,
        "message": f"Validated and saved {safe_name} ({len(df)} rows).",
    }


def run_full_audit_pipeline(
    *,
    invoke_agents: bool = True,
    generate_reports: bool = False,
    assistant_model: BaseLlm | str | None = None,
) -> dict[str, Any]:
    """Execute all deterministic audit checks, risk classification, and optional agent workflow."""
    steps = [
        {"name": "Dataset & Trial Balance Validation", "status": "DONE"},
        {"name": "12 Deterministic Audit Checks", "status": "DONE"},
        {"name": "Evidence-Based Risk Classification", "status": "DONE"},
    ]

    check_results = {
        "validate_ledger": validate_ledger(),
        "validate_trial_balance": validate_trial_balance(),
        "run_benford_analysis": run_benford_analysis(),
        "detect_duplicate_payments": detect_duplicate_payments(),
        "detect_split_payments": detect_split_payments(),
        "detect_weekend_round_payments": detect_weekend_round_payments(),
        "check_payment_approval_limits": check_payment_approval_limits(),
        "detect_self_approved_payments": detect_self_approved_payments(),
        "analyze_vendor_bank_overlap": analyze_vendor_bank_overlap(),
        "detect_ghost_vendors": detect_ghost_vendors(),
        "detect_prompt_injection": detect_prompt_injection(),
        "get_financial_ratio_analysis": get_financial_ratio_analysis(),
    }
    classification = build_risk_classification()

    agent_summary: dict[str, Any] = {
        "invoked": False,
        "status": "SKIPPED",
        "narrative": "Agent workflow skipped; deterministic checks completed.",
    }
    if invoke_agents:
        agent_res = answer_audit_question(
            "Summarize the audit results and prioritize Critical and High risks.",
            include_ai=True,
            assistant_model=assistant_model,
        )
        agent_summary = {
            "invoked": True,
            "status": agent_res["status"],
            "ai_available": agent_res["ai_available"],
            "narrative": agent_res["answer"],
        }
        steps.append({
            "name": "ADK Multi-Agent Coordination",
            "status": "DONE" if agent_res["ai_available"] else "FALLBACK",
        })

    generated_files: dict[str, str] = {}
    if generate_reports:
        rep = generate_and_save_reports(
            include_ai_analysis=invoke_agents,
            assistant_model=assistant_model,
        )
        generated_files = {fmt: path.name for fmt, path in rep["files"].items()}
        steps.append({"name": "PDF/HTML/JSON Report Export", "status": "DONE"})

    record_activity(
        "Audit Executed",
        (
            f"Status: {classification['overall_status']} | "
            f"Critical={classification['risk_counts']['Critical']}, "
            f"High={classification['risk_counts']['High']}"
        ),
        "OK",
    )

    return {
        "status": "COMPLETED",
        "steps": steps,
        "classification": classification,
        "checks": check_results,
        "agent_workflow": agent_summary,
        "generated_reports": generated_files,
    }


def _deterministic_qa_fallback(question: str, evidence: dict[str, Any], reason: str) -> str:
    """Build an accurate, evidence-grounded answer when live Gemini is unavailable."""
    q = question.lower()
    by_id = {f["finding_id"]: f for f in evidence.get("findings", [])}

    if "trial balance" in q:
        tb = check_trial_balance()
        d = tb["details"]
        return (
            f"Trial Balance Status: {tb['status']}. Total debits are INR {d.get('total_debit', 0):,.2f} "
            f"and total credits are INR {d.get('total_credit', 0):,.2f}, creating a gap of "
            f"INR {d.get('difference', 0):,.2f}. Recommended action: reconcile general ledger postings "
            f"against Cash and Expenses sub-ledgers. (Live Gemini unavailable: {reason})"
        )
    if "duplicate" in q:
        f = by_id.get("DUPLICATE_PAYMENTS", {})
        ev = f.get("supporting_evidence", {})
        return (
            f"Duplicate Payments (High - Potential Risk under Policy Rule 4): "
            f"{ev.get('flagged_count', 0)} repeated payments identified with exposure "
            f"INR {ev.get('financial_exposure', 0) or 0:,.2f}. Sample IDs: "
            f"{', '.join(ev.get('sample_ids', []))}. Next step: verify vendor invoices. "
            f"(Live Gemini unavailable: {reason})"
        )
    if "vendor" in q:
        ghost = by_id.get("GHOST_VENDORS", {}).get("supporting_evidence", {})
        overlap = by_id.get("VENDOR_BANK_OVERLAP", {}).get("supporting_evidence", {})
        return (
            f"Suspicious Vendors (Critical): {ghost.get('flagged_count', 0)} ghost vendors "
            f"(INR {ghost.get('financial_exposure', 0) or 0:,.2f} exposure) and "
            f"{overlap.get('flagged_count', 0)} vendor-employee bank overlaps "
            f"(INR {overlap.get('financial_exposure', 0) or 0:,.2f} exposure). "
            f"(Live Gemini unavailable: {reason})"
        )

    counts = evidence.get("risk_counts", {})
    top = [f"[{f['risk_level']}] {f['title']}" for f in evidence.get("findings", [])[:5]]
    return (
        f"Audit Risk Summary across {evidence.get('ledger_row_count', 0):,} transactions: "
        f"Critical={counts.get('Critical', 0)}, High={counts.get('High', 0)}, "
        f"Medium={counts.get('Medium', 0)}, Low={counts.get('Low', 0)}. "
        f"Top findings: {'; '.join(top)}. (Live Gemini unavailable: {reason})"
    )


def answer_audit_question(
    question: str,
    *,
    include_ai: bool = True,
    assistant_model: BaseLlm | str | None = None,
) -> dict[str, Any]:
    """Answer a natural-language audit question via ADK/Gemini with deterministic grounding."""
    cleaned = (question or "").strip()
    if not cleaned:
        raise ValueError("Question must not be empty.")

    evidence = build_risk_classification()
    if not include_ai:
        return {
            "question": cleaned,
            "status": "FALLBACK",
            "ai_available": False,
            "model": None,
            "answer": _deterministic_qa_fallback(cleaned, evidence, "AI mode disabled"),
            "deterministic_evidence": evidence,
        }

    assistant = AuditPilotAssistant(model=assistant_model)
    try:
        res = assistant.ask(cleaned)
        answer = res.get("answer", "")
        if not answer or "[PARTIAL_FAILURE]" in answer or "[INVALID_MODEL_RESPONSE]" in answer:
            return {
                "question": cleaned,
                "status": "FALLBACK",
                "ai_available": False,
                "model": res.get("model"),
                "answer": _deterministic_qa_fallback(
                    cleaned,
                    evidence,
                    answer or "Model returned an empty response",
                ),
                "deterministic_evidence": evidence,
            }
        return {
            "question": cleaned,
            "status": "OK",
            "ai_available": True,
            "model": res.get("model"),
            "answer": answer,
            "deterministic_evidence": evidence,
        }
    except MissingCredentialsError as exc:
        return {
            "question": cleaned,
            "status": "FALLBACK",
            "ai_available": False,
            "model": None,
            "answer": _deterministic_qa_fallback(cleaned, evidence, str(exc)),
            "deterministic_evidence": evidence,
        }
    except Exception as exc:
        return {
            "question": cleaned,
            "status": "FALLBACK",
            "ai_available": False,
            "model": None,
            "answer": _deterministic_qa_fallback(
                cleaned, evidence, f"{type(exc).__name__}"
            ),
            "deterministic_evidence": evidence,
        }


def list_generated_reports() -> list[dict[str, Any]]:
    """List available audit reports stored in reports/ grouped by report_id."""
    if not REPORTS_DIR.exists():
        return []

    grouped: dict[str, dict[str, Any]] = {}
    for path in sorted(REPORTS_DIR.iterdir(), reverse=True):
        if not path.is_file():
            continue
        ext = path.suffix.lstrip(".").lower()
        if ext not in {"pdf", "html", "json"}:
            continue
        stem = path.stem
        if not _SAFE_REPORT_ID_RE.match(stem):
            continue
        entry = grouped.setdefault(
            stem,
            {
                "report_id": stem,
                "created_at": datetime.fromtimestamp(
                    path.stat().st_mtime, tz=timezone.utc
                ).isoformat(),
                "formats": {},
                "summary": None,
            },
        )
        entry["formats"][ext] = {
            "filename": path.name,
            "size_bytes": path.stat().st_size,
            "download_url": f"/api/reports/{stem}/download?format={ext}",
        }
        if ext == "json":
            try:
                import json

                payload = json.loads(path.read_text(encoding="utf-8"))
                entry["summary"] = payload.get("executive_summary")
            except Exception:
                pass

    return list(grouped.values())


def resolve_report_download_path(report_id: str, fmt: str) -> Path:
    """Safely resolve a report file path strictly within REPORTS_DIR."""
    if not _SAFE_REPORT_ID_RE.match(report_id):
        raise ValueError("Invalid report_id format.")
    fmt_clean = fmt.lower().strip()
    if fmt_clean not in {"pdf", "html", "json"}:
        raise ValueError("Invalid report format. Allowed: pdf, html, json.")

    base = REPORTS_DIR.resolve()
    target = (base / f"{report_id}.{fmt_clean}").resolve()
    if target.parent != base:
        raise ValueError("Invalid report path.")
    if not target.exists() or not target.is_file():
        raise FileNotFoundError(f"Report {report_id}.{fmt_clean} not found.")
    return target


def get_settings_data() -> dict[str, Any]:
    """Return non-secret Gemini configuration, dataset health, and policy rules."""
    cfg = load_gemini_config()
    policy = read_audit_policy()
    datasets = []
    for name, req_cols in ALLOWED_DATASET_SCHEMAS.items():
        path = audit_checks.DATA_DIR / name
        row_count = 0
        cols: list[str] = []
        if path.exists():
            try:
                df = pd.read_csv(path)
                row_count = len(df)
                cols = list(df.columns)
            except Exception:
                pass
        datasets.append({
            "name": name,
            "exists": path.exists(),
            "row_count": row_count,
            "columns": cols,
            "required_columns": req_cols,
        })

    return {
        "gemini": cfg.model_dump(),
        "datasets": datasets,
        "policy": {
            "rule_count": policy["details"].get("rule_count", 0),
            "rules": policy["details"].get("rules", []),
        },
    }
