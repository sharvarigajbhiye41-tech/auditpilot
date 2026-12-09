import numpy as np
import pandas as pd
from pathlib import Path

SEED = 42
rng = np.random.default_rng(SEED)

DATA_DIR = Path("data")
DATA_DIR.mkdir(exist_ok=True)

# Generate fictional vendors
vendors = pd.DataFrame({
    "vendor_id": [f"V{i:03}" for i in range(1, 121)],
    "vendor_name": [f"Vendor {i}" for i in range(1, 121)],
    "bank_account": [f"ACC{i:06}" for i in range(1, 121)],
})

# Generate fictional employees
employees = pd.DataFrame({
    "employee_id": [f"E{i:03}" for i in range(1, 41)],
    "employee_name": [f"Employee {i}" for i in range(1, 41)],
})

# Generate ledger
dates = pd.date_range("2025-04-01", "2026-03-31")

ledger = pd.DataFrame({
    "transaction_id": [f"T{i:05}" for i in range(1, 6001)],
    "date": rng.choice(dates, 6000),
    "vendor_id": rng.choice(vendors["vendor_id"], 6000),
    "amount": rng.integers(1000, 100000, 6000),
    "description": "Payment for services",
    "approved_by": rng.choice(employees["employee_id"], 6000),
})

ledger["date"] = pd.to_datetime(ledger["date"])

# Add seeded anomalies
duplicates = ledger.iloc[:10].copy()
duplicates["transaction_id"] = [
    f"D{i:05}" for i in range(1, 11)
]
ledger = pd.concat([ledger, duplicates], ignore_index=True)

# Financial summaries
monthly = ledger.groupby(
    ledger["date"].dt.to_period("M")
)["amount"].sum().reset_index()

monthly["date"] = monthly["date"].astype(str)
monthly.rename(columns={"amount": "revenue"}, inplace=True)

# Trial balance
total = ledger["amount"].sum()

trial_balance = pd.DataFrame({
    "account": ["Cash", "Expenses"],
    "debit": [total, 0],
    "credit": [0, total],
})

vendors.to_csv(DATA_DIR / "vendors.csv", index=False)
employees.to_csv(DATA_DIR / "employees.csv", index=False)
ledger.to_csv(DATA_DIR / "ledger.csv", index=False)
monthly.to_csv(DATA_DIR / "financials.csv", index=False)
trial_balance.to_csv(DATA_DIR / "trial_balance.csv", index=False)

print("Synthetic data generated successfully!")
print("Ledger rows:", len(ledger))
print("Vendors:", len(vendors))
print("Employees:", len(employees))
print("Trial balance:", total)
