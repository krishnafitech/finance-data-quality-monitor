"""Scheduled data quality checks for finance data feeds.

Checks the ERP extract, the account mapping and the planning member lists
before (or after) a load. Each issue has a check name, a severity, the key it
is about and the amount at stake, so the team can fix the largest gaps first.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

SOURCE_COLUMNS = ["Period", "Source_Account", "Cost_Center", "Amount"]
MAPPING_COLUMNS = ["Source_Account", "Plan_Account"]
MEMBER_COLUMNS = ["Dimension", "Member", "Active"]
CONTROL_COLUMNS = ["Period", "Total"]
LOAD_COLUMNS = ["Period", "Plan_Account", "Level", "Amount"]

ISSUE_COLUMNS = ["Check", "Severity", "Period", "Key", "Detail", "Amount_At_Stake"]
SEVERITY_ORDER = {"Critical": 0, "Warning": 1, "Info": 2}


@dataclass
class Settings:
    amount_tolerance: float = 1.0          # absolute difference allowed in reconciliations
    critical_amount: float = 100_000.0     # unmapped amount above this is Critical
    account_dimension: str = "Account"
    level_dimension: str = "Level"


def _need(df, cols, label):
    if df is None:
        return
    missing = [c for c in cols if c not in df.columns]
    if missing:
        raise ValueError(f"{label} file is missing columns: {', '.join(missing)}")


def _clean(df, text_cols):
    df = df.copy()
    for c in text_cols:
        df[c] = df[c].astype("string").str.strip()
    return df


def _active(value):
    return str(value).strip().upper() in {"Y", "YES", "TRUE", "1", "ACTIVE"}


def run_checks(source, mapping, members, control=None, load=None, settings=None):
    s = settings or Settings()
    _need(source, SOURCE_COLUMNS, "Source")
    _need(mapping, MAPPING_COLUMNS, "Mapping")
    _need(members, MEMBER_COLUMNS, "Members")
    _need(control, CONTROL_COLUMNS, "Control totals")
    _need(load, LOAD_COLUMNS, "Plan load")

    src = _clean(source, ["Period", "Source_Account", "Cost_Center"])
    src["Amount"] = pd.to_numeric(src["Amount"], errors="coerce")
    mp = _clean(mapping, ["Source_Account", "Plan_Account"])
    mem = _clean(members, ["Dimension", "Member"])
    mem["Is_Active"] = mem["Active"].map(_active)
    accounts = mem[mem["Dimension"] == s.account_dimension].set_index("Member")["Is_Active"]
    levels = mem[mem["Dimension"] == s.level_dimension].set_index("Member")["Is_Active"]

    issues = []

    def add(check, sev, period, key, detail, amount=0.0):
        issues.append([check, sev, period, key, detail, round(float(amount), 2)])

    # 1. Blank keys and bad amounts
    blank = src[src[["Period", "Source_Account", "Cost_Center"]].isna().any(axis=1)
                | (src[["Period", "Source_Account", "Cost_Center"]] == "").any(axis=1)]
    for p, g in blank.groupby(blank["Period"].fillna("(blank)"), dropna=False):
        add("Blank key fields", "Critical", p, "-", f"{len(g)} rows with a blank period, account or cost center",
            g["Amount"].abs().sum())
    bad_amt = src[src["Amount"].isna()]
    if len(bad_amt):
        add("Non-numeric amount", "Critical", "-", "-", f"{len(bad_amt)} rows where Amount is not a number")
    src = src.drop(blank.index.union(bad_amt.index))

    # 2. Mapping table problems
    dup = mp.groupby("Source_Account")["Plan_Account"].nunique()
    for acct in dup[dup > 1].index:
        targets = ", ".join(sorted(mp.loc[mp["Source_Account"] == acct, "Plan_Account"].unique()))
        add("Source mapped twice", "Critical", "-", acct, f"Maps to more than one plan account: {targets}",
            src.loc[src["Source_Account"] == acct, "Amount"].abs().sum())
    mp1 = mp.drop_duplicates("Source_Account")
    for r in mp1[~mp1["Plan_Account"].isin(accounts.index)].itertuples():
        add("Mapping to missing member", "Critical", "-", r.Source_Account,
            f"Plan account {r.Plan_Account} does not exist in the model",
            src.loc[src["Source_Account"] == r.Source_Account, "Amount"].abs().sum())
    inactive_acct = set(accounts[~accounts].index)
    for r in mp1[mp1["Plan_Account"].isin(inactive_acct)].itertuples():
        add("Mapping to inactive member", "Warning", "-", r.Source_Account,
            f"Plan account {r.Plan_Account} is inactive",
            src.loc[src["Source_Account"] == r.Source_Account, "Amount"].abs().sum())

    # 3. Unmapped source rows
    unmapped = src[~src["Source_Account"].isin(mp1["Source_Account"])]
    for (p, acct), g in unmapped.groupby(["Period", "Source_Account"]):
        amt = g["Amount"].sum()
        sev = "Critical" if abs(amt) >= s.critical_amount else "Warning"
        add("Unmapped source account", sev, p, acct, f"{len(g)} rows have no mapping", amt)

    # 4. Cost centers not in the level dimension
    missing_cc = src[~src["Cost_Center"].isin(levels.index)]
    for (p, cc), g in missing_cc.groupby(["Period", "Cost_Center"]):
        add("Missing level member", "Critical", p, cc, "Cost center is not a level in the model", g["Amount"].sum())
    inactive_cc = src[src["Cost_Center"].isin(set(levels[~levels].index))]
    for (p, cc), g in inactive_cc.groupby(["Period", "Cost_Center"]):
        add("Inactive level member", "Warning", p, cc, "Cost center level is inactive", g["Amount"].sum())

    # 5. Control totals
    if control is not None:
        ctl = _clean(control, ["Period"])
        ctl["Total"] = pd.to_numeric(ctl["Total"], errors="coerce")
        tot = src.groupby("Period")["Amount"].sum()
        for r in ctl.itertuples():
            got = tot.get(r.Period, 0.0)
            if abs(got - r.Total) > s.amount_tolerance:
                add("Control total break", "Critical", r.Period, "Total",
                    f"Extract {got:,.2f} vs control {r.Total:,.2f}", got - r.Total)
        for p in sorted(set(tot.index) - set(ctl["Period"])):
            add("Period without control total", "Info", p, "Total", "No control total supplied for this period")

    # 6. Load reconciliation: mapped source vs what landed in the plan
    if load is not None:
        ld = _clean(load, ["Period", "Plan_Account", "Level"])
        ld["Amount"] = pd.to_numeric(ld["Amount"], errors="coerce").fillna(0.0)
        mapped = src.merge(mp1, on="Source_Account", how="inner").rename(columns={"Cost_Center": "Level"})
        expect = mapped.groupby(["Period", "Plan_Account", "Level"])["Amount"].sum()
        got = ld.groupby(["Period", "Plan_Account", "Level"])["Amount"].sum()
        both = pd.concat([expect.rename("Expected"), got.rename("Loaded")], axis=1).fillna(0.0)
        both["Diff"] = both["Loaded"] - both["Expected"]
        for (p, acct, lvl), r in both[both["Diff"].abs() > s.amount_tolerance].iterrows():
            add("Load difference", "Critical", p, f"{acct} / {lvl}",
                f"Expected {r.Expected:,.2f}, loaded {r.Loaded:,.2f}", r.Diff)

    out = pd.DataFrame(issues, columns=ISSUE_COLUMNS)
    if out.empty:
        return out
    out["_s"] = out["Severity"].map(SEVERITY_ORDER)
    out["_a"] = out["Amount_At_Stake"].abs()
    return out.sort_values(["_s", "_a"], ascending=[True, False]).drop(columns=["_s", "_a"]).reset_index(drop=True)


def issue_id(df):
    return df["Check"] + "|" + df["Period"].astype(str) + "|" + df["Key"].astype(str)


def compare_runs(current, previous):
    """Label each current issue New or Open, and list issues that were resolved."""
    cur = current.copy()
    if previous is None or previous.empty:
        cur["Status"] = "New"
        return cur, pd.DataFrame(columns=current.columns)
    prev_ids = set(issue_id(previous))
    cur["Status"] = np.where(issue_id(cur).isin(prev_ids), "Open", "New")
    resolved = previous[~issue_id(previous).isin(set(issue_id(cur)))]
    return cur, resolved.drop(columns=[c for c in ["Status"] if c in resolved.columns])


def summarize(issues, resolved, run_label):
    crit = int((issues["Severity"] == "Critical").sum()) if len(issues) else 0
    warn = int((issues["Severity"] == "Warning").sum()) if len(issues) else 0
    new = int((issues.get("Status", pd.Series(dtype=str)) == "New").sum())
    lines = ["# Finance data quality report", "", f"Run: {run_label}.", "",
             f"Critical: {crit}. Warning: {warn}. New since last run: {new}. Resolved since last run: {len(resolved)}.",
             ""]
    if issues.empty:
        return "\n".join(lines + ["All checks passed."]) + "\n"
    lines += ["| Check | Severity | Issues | Amount at stake |", "|---|---|---|---|"]
    g = issues.groupby(["Check", "Severity"], sort=False).agg(N=("Key", "count"), Amt=("Amount_At_Stake", lambda x: x.abs().sum()))
    for (c, sev), r in g.iterrows():
        lines.append(f"| {c} | {sev} | {int(r.N)} | {r.Amt:,.2f} |")
    return "\n".join(lines) + "\n"
