"""Synthetic ERP extract, mapping, members, control totals and plan load with planted problems."""
import numpy as np
import pandas as pd

PERIODS = ["2026-04", "2026-05", "2026-06"]

PLANTED = {
    "Unmapped source account": 3,          # one account in 3 periods
    "Source mapped twice": 1,
    "Mapping to missing member": 1,
    "Mapping to inactive member": 1,
    "Missing level member": 3,             # one cost center in 3 periods
    "Inactive level member": 3,
    "Blank key fields": 1,
    "Control total break": 1,
    "Load difference": 2,
}


def synthetic_data(seed=8):
    rng = np.random.default_rng(seed)
    src_accounts = [f"{60000 + 10 * i}" for i in range(30)]
    plan_accounts = [f"Expense.{a}" for a in src_accounts]
    ccs = [f"CC{100 + i}" for i in range(12)]

    rows = []
    for p in PERIODS:
        for a in src_accounts:
            for cc in rng.choice(ccs, 4, replace=False):
                rows.append([p, a, cc, round(float(rng.lognormal(10, 1)), 2)])
    source = pd.DataFrame(rows, columns=["Period", "Source_Account", "Cost_Center", "Amount"])

    mapping = pd.DataFrame({"Source_Account": src_accounts, "Plan_Account": plan_accounts})
    members = pd.concat([
        pd.DataFrame({"Dimension": "Account", "Member": plan_accounts, "Active": "Y"}),
        pd.DataFrame({"Dimension": "Level", "Member": ccs, "Active": "Y"}),
    ], ignore_index=True)

    # planted problems
    new_acct = "69990"                                                    # new ERP account, never mapped
    source = pd.concat([source, pd.DataFrame({"Period": PERIODS, "Source_Account": new_acct,
                                              "Cost_Center": "CC101", "Amount": [250000.0, 180000.0, 210000.0]})])
    mapping = pd.concat([mapping, pd.DataFrame({"Source_Account": [src_accounts[1]],
                                                "Plan_Account": [plan_accounts[2]]})])   # mapped twice
    mapping.loc[mapping["Source_Account"] == src_accounts[3], "Plan_Account"] = "Expense.Retired"  # missing member
    members.loc[members["Member"] == plan_accounts[5], "Active"] = "N"                         # inactive account
    source.loc[source["Cost_Center"] == ccs[11], "Cost_Center"] = "CC999"                      # new cost center
    members.loc[members["Member"] == ccs[10], "Active"] = "N"                                  # inactive level
    source = pd.concat([source, pd.DataFrame({"Period": ["2026-06"], "Source_Account": [""],
                                              "Cost_Center": ["CC100"], "Amount": [5000.0]})])  # blank account
    source = source.reset_index(drop=True)

    good = source[source["Source_Account"] != ""]
    control = good.groupby("Period")["Amount"].sum().round(2).reset_index(name="Total")
    control.loc[control["Period"] == "2026-05", "Total"] += 12500.0                            # control break

    mp1 = mapping.drop_duplicates("Source_Account")
    load = (good.merge(mp1, on="Source_Account").rename(columns={"Cost_Center": "Level"})
            .groupby(["Period", "Plan_Account", "Level"], as_index=False)["Amount"].sum())
    load.loc[load.index[5], "Amount"] += 40000.0                                               # load gap
    load = load.drop(load.index[20])                                                            # row not loaded
    return source, mapping, members, control, load
