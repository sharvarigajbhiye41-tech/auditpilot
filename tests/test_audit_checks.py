from auditpilot.tools.audit_checks import (
    load_ledger,
    check_trial_balance,
    find_duplicates,
    find_split_payments,
    find_weekend_round,
    find_self_approved,
    vendor_bank_overlap,
    find_ghost_vendors,
    find_prompt_injection,
)


def test_load_ledger():
    result = load_ledger()
    assert result["stats"]["row_count"] == 6044
    assert result["stats"]["missing_columns"] == []


def test_trial_balance():
    result = check_trial_balance()
    assert result["stats"]["status"] == "FAIL"
    assert result["stats"]["difference"] == 1000


def test_duplicates():
    result = find_duplicates()
    assert result["stats"]["count"] == 10


def test_split_payments():
    result = find_split_payments()
    assert result["stats"]["group_count"] >= 6
    assert result["stats"]["flagged_transaction_count"] >= 18


def test_weekend_round():
    result = find_weekend_round()
    assert result["stats"]["count"] >= 12


def test_self_approved():
    result = find_self_approved()
    assert result["stats"]["count"] == 8


def test_vendor_overlap():
    result = vendor_bank_overlap()
    assert result["stats"]["count"] == 3


def test_ghost_vendors():
    result = find_ghost_vendors()
    assert result["stats"]["count"] == 5


def test_prompt_injection():
    result = find_prompt_injection()
    assert result["stats"]["count"] == 4
