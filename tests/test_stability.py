import pytest

from auditpilot.tools import audit_checks


ALL_CHECKS = [
    audit_checks.load_ledger,
    audit_checks.check_trial_balance,
    audit_checks.benford_test,
    audit_checks.find_duplicates,
    audit_checks.find_split_payments,
    audit_checks.find_weekend_round,
    audit_checks.check_approval_limits,
    audit_checks.find_self_approved,
    audit_checks.vendor_bank_overlap,
    audit_checks.find_ghost_vendors,
    audit_checks.find_prompt_injection,
    audit_checks.ratio_table,
]

CSV_HEADERS = {
    "ledger.csv": "transaction_id,date,vendor_id,amount,description,approved_by,employee_id\n",
    "trial_balance.csv": "account,debit,credit\n",
    "vendors.csv": "vendor_id,vendor_name,bank_account,is_ghost\n",
    "employees.csv": "employee_id,employee_name,bank_account\n",
    "financials.csv": "date,revenue\n",
}


def test_data_dir_works_outside_project_root(monkeypatch, tmp_path):
    """Ensure DATA_DIR resolves datasets regardless of current working directory."""
    monkeypatch.chdir(tmp_path)
    assert audit_checks.DATA_DIR.is_absolute()
    result = audit_checks.load_ledger()
    assert result["stats"]["row_count"] == 6044
    assert result["stats"]["missing_columns"] == []


@pytest.mark.parametrize("check_fn", ALL_CHECKS)
def test_missing_files_handled_gracefully(monkeypatch, tmp_path, check_fn):
    """Ensure every audit check returns a structured result when CSVs are missing."""
    monkeypatch.setattr(audit_checks, "DATA_DIR", tmp_path)
    result = check_fn()
    assert result["test"] == check_fn.__name__
    assert isinstance(result["flagged_ids"], list)
    assert isinstance(result["stats"], dict)
    assert result["notes"]


@pytest.mark.parametrize("check_fn", ALL_CHECKS)
def test_zero_byte_files_handled_gracefully(monkeypatch, tmp_path, check_fn):
    """Ensure every audit check handles 0-byte CSV files without EmptyDataError."""
    for filename in CSV_HEADERS:
        (tmp_path / filename).write_text("", encoding="utf-8")

    monkeypatch.setattr(audit_checks, "DATA_DIR", tmp_path)
    result = check_fn()
    assert result["test"] == check_fn.__name__
    assert isinstance(result["flagged_ids"], list)
    assert isinstance(result["stats"], dict)
    assert result["notes"]


@pytest.mark.parametrize("check_fn", ALL_CHECKS)
def test_header_only_csvs_handled_gracefully(monkeypatch, tmp_path, check_fn):
    """Ensure every audit check handles header-only CSV files with zero rows."""
    for filename, header in CSV_HEADERS.items():
        (tmp_path / filename).write_text(header, encoding="utf-8")

    monkeypatch.setattr(audit_checks, "DATA_DIR", tmp_path)
    result = check_fn()
    assert result["test"] == check_fn.__name__
    assert isinstance(result["flagged_ids"], list)
    assert isinstance(result["stats"], dict)
    assert result["notes"]


def test_load_ledger_reports_missing_date_column(monkeypatch, tmp_path):
    """Ensure load_ledger reports missing columns even if 'date' is absent."""
    (tmp_path / "ledger.csv").write_text(
        "transaction_id,vendor_id,amount\nT1,V1,100\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(audit_checks, "DATA_DIR", tmp_path)
    result = audit_checks.load_ledger()
    assert "date" in result["stats"]["missing_columns"]
    assert result["stats"]["row_count"] == 1
    assert result["stats"]["date_min"] is None
