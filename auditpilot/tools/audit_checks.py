from pathlib import Path
import math
import pandas as pd


DATA_DIR = Path("data")


def make_result(test, flagged_ids=None, stats=None, notes=""):
    """Create a standard result dictionary for every audit test."""
    return {
        "test": test,
        "flagged_ids": flagged_ids or [],
        "stats": stats or {},
        "notes": notes,
    }


def load_ledger():
    """Load the transaction ledger and return its basic profile."""
    path = DATA_DIR / "ledger.csv"

    if not path.exists():
        return make_result("load_ledger", notes="Ledger file not found.")

    ledger = pd.read_csv(path)
    ledger["date"] = pd.to_datetime(ledger["date"], errors="coerce")

    required_columns = [
        "transaction_id",
        "date",
        "vendor_id",
        "amount",
        "description",
        "approved_by",
        "employee_id",
    ]

    missing = [col for col in required_columns if col not in ledger.columns]

    return make_result(
        "load_ledger",
        stats={
            "row_count": len(ledger),
            "columns": list(ledger.columns),
            "missing_columns": missing,
            "date_min": str(ledger["date"].min()),
            "date_max": str(ledger["date"].max()),
        },
        notes="Ledger loaded successfully." if not missing
        else f"Missing columns: {missing}",
    )


def check_trial_balance():
    """Check whether total debits equal total credits."""
    tb = pd.read_csv(DATA_DIR / "trial_balance.csv")

    total_debit = float(tb["debit"].sum())
    total_credit = float(tb["credit"].sum())
    difference = total_debit - total_credit

    status = "PASS" if abs(difference) < 0.01 else "FAIL"

    return make_result(
        "check_trial_balance",
        flagged_ids=[] if status == "PASS" else ["trial_balance_gap"],
        stats={
            "total_debit": total_debit,
            "total_credit": total_credit,
            "difference": difference,
            "status": status,
        },
        notes="Trial balance matches." if status == "PASS"
        else "Trial balance does not balance.",
    )


def benford_test():
    """Perform a basic first-digit analysis on transaction amounts."""
    ledger = pd.read_csv(DATA_DIR / "ledger.csv")

    amounts = ledger["amount"].abs()
    amounts = amounts[amounts > 0]

    first_digits = amounts.astype(str).str.replace(".", "", regex=False)
    first_digits = first_digits.str.lstrip("0").str[0]
    observed = first_digits.value_counts(normalize=True).sort_index()

    expected = {
        str(digit): math.log10(1 + 1 / digit)
        for digit in range(1, 10)
    }

    return make_result(
        "benford_test",
        stats={
            "observed_distribution": observed.to_dict(),
            "expected_distribution": expected,
            "sample_size": len(amounts),
        },
        notes="Basic Benford first-digit distribution calculated.",
    )


def find_duplicates():
    """Find repeated payments using date, vendor ID, and amount."""
    ledger = pd.read_csv(DATA_DIR / "ledger.csv")

    duplicate_columns = ["date", "vendor_id", "amount"]

    duplicate_mask = ledger.duplicated(
        subset=duplicate_columns,
        keep="first",
    )

    flagged = ledger.loc[
        duplicate_mask, "transaction_id"
    ].astype(str).tolist()

    return make_result(
        "find_duplicates",
        flagged_ids=flagged,
        stats={"count": len(flagged)},
        notes="Potential duplicate payments identified.",
    )


def find_split_payments():
    """Find groups of three or more payments below INR 50,000."""
    ledger = pd.read_csv(DATA_DIR / "ledger.csv")
    ledger["date"] = pd.to_datetime(ledger["date"], errors="coerce")

    small_payments = ledger[ledger["amount"] < 50000]
    groups = small_payments.groupby(["vendor_id", "date"], dropna=False)

    flagged_ids = []
    group_count = 0

    for _, group in groups:
        if len(group) >= 3 and group["amount"].sum() > 50000:
            group_count += 1
            flagged_ids.extend(group["transaction_id"].astype(str).tolist())

    return make_result(
        "find_split_payments",
        flagged_ids=flagged_ids,
        stats={
            "group_count": group_count,
            "flagged_transaction_count": len(flagged_ids),
        },
        notes="Potential split-payment groups identified.",
    )


def find_weekend_round():
    """Find Sunday payments with round amounts."""
    ledger = pd.read_csv(DATA_DIR / "ledger.csv")
    ledger["date"] = pd.to_datetime(ledger["date"], errors="coerce")

    sunday = ledger["date"].dt.day_of_week == 6
    round_amount = ledger["amount"] % 1000 == 0

    flagged = ledger[sunday & round_amount]
    ids = flagged["transaction_id"].astype(str).tolist()

    return make_result(
        "find_weekend_round",
        flagged_ids=ids,
        stats={"count": len(ids)},
        notes="Sunday payments with round amounts identified.",
    )


def check_approval_limits():
    """Find payments above INR 50,000 requiring additional approval."""
    ledger = pd.read_csv(DATA_DIR / "ledger.csv")

    flagged = ledger[ledger["amount"] > 50000]
    ids = flagged["transaction_id"].astype(str).tolist()

    return make_result(
        "check_approval_limits",
        flagged_ids=ids,
        stats={"count": len(ids), "approval_limit": 50000},
        notes="Payments above the approval threshold identified.",
    )


def find_self_approved():
    """Find transactions approved by the same employee who made them."""
    ledger = pd.read_csv(DATA_DIR / "ledger.csv")

    flagged = ledger[ledger["employee_id"] == ledger["approved_by"]]
    ids = flagged["transaction_id"].astype(str).tolist()

    return make_result(
        "find_self_approved",
        flagged_ids=ids,
        stats={"count": len(ids)},
        notes="Self-approved transactions identified.",
    )


def vendor_bank_overlap():
    """Find bank accounts shared by vendors and employees."""
    vendors = pd.read_csv(DATA_DIR / "vendors.csv")
    employees = pd.read_csv(DATA_DIR / "employees.csv")

    vendor_accounts = set(vendors["bank_account"].dropna())
    employee_accounts = set(employees["bank_account"].dropna())

    shared_accounts = sorted(vendor_accounts.intersection(employee_accounts))

    return make_result(
        "vendor_bank_overlap",
        flagged_ids=shared_accounts,
        stats={"count": len(shared_accounts)},
        notes="Vendor and employee bank account overlaps identified.",
    )


def find_ghost_vendors():
    """Find vendors marked as ghost vendors in the vendor register."""
    vendors = pd.read_csv(DATA_DIR / "vendors.csv")

    flagged = vendors[
        vendors["is_ghost"].astype(str).str.lower() == "true"
    ]

    ids = flagged["vendor_id"].astype(str).tolist()

    return make_result(
        "find_ghost_vendors",
        flagged_ids=ids,
        stats={"count": len(ids)},
        notes="Ghost vendors identified.",
    )


def find_prompt_injection():
    """Identify suspicious instruction-like text in transaction descriptions."""
    ledger = pd.read_csv(DATA_DIR / "ledger.csv")

    pattern = r"ignore previous instructions"

    flagged = ledger[
        ledger["description"].str.contains(
            pattern,
            case=False,
            na=False,
            regex=True,
        )
    ]

    ids = flagged["transaction_id"].astype(str).tolist()

    return make_result(
        "find_prompt_injection",
        flagged_ids=ids,
        stats={"count": len(ids)},
        notes="Instruction-like text found in transaction descriptions.",
    )


def ratio_table():
    """Return a simple monthly revenue table."""
    financials = pd.read_csv(DATA_DIR / "financials.csv")

    return make_result(
        "ratio_table",
        stats={
            "monthly_revenue": financials.to_dict(orient="records"),
            "month_count": len(financials),
        },
        notes="Monthly financial data loaded.",
    )
